# Baja video pipeline v2 — design

Source of truth for this repo. Consolidated from the Plane page
"01 — Video pipeline v2 — design" (LIVESTACK, 2026-10-25) plus the
implementation decisions in §13. Plane work items: **LIVESTACK-6**
(deliverable) → -24 orchestrator, -25 worker, -26 fleet view,
-27 review UI, -28 delivery, -29 tailnet, -30 Evolution migration.

## 1. Why

The current pipeline (Drive → Google Sheet/Apps Script → TrueNAS Cloud
Sync → processor on TrueNAS → Drive → streaming PC) depends on residential
internet at home and on a single GPU during a live event. v2 moves intake
to the Baja staging VPS, parallelizes editing across fast PCs, and replaces
the whole Drive/Sheet/GAS/Cloud Sync layer with one jobs DB.

## 2. Hosts and roles

| Host | Runs | Role |
| --- | --- | --- |
| Baja staging VPS (2 vCPU, 4 GB, 70 GB) | Evolution API (Baja Bot account), orchestrator, review UI, Caddy | Receives files, coordinates workers, serves proxies. **Transit only** for raws. |
| Master worker = João's desktop (RTX 5080) | worker app | Always a holder of every raw; single backup source after the event |
| Other workers (volunteers' Windows PCs) | worker app (single installer) | Hold raws, make proxies, edit, deliver |
| Streaming PC (event) | worker app in `studio` role (receiver), OBS | Receives finished clips and plays them |
| TrueNAS (home) | — | Out of the event path; post-event raw archive copied from the master |

All of the above except TrueNAS are on a **Baja tailnet** (§8).

## 3. Intake

* Volunteers send each video **as a WhatsApp document** (not as a video,
  which WhatsApp recompresses) by DM to the **Baja Bot** number. No group.
  Document limit ~2 GB.
* The Baja Bot Evolution instance migrates from TrueNAS to the VPS
  (LIVESTACK-30), Manager UI reachable behind Caddy auth or the tailnet.
  BajaBot/n8n is dormant (all workflows disabled) and is not a consumer of
  this instance; this pipeline is the only webhook consumer.
* Evolution webhook → orchestrator saves the file to the inbox, computes
  SHA-256, creates the job.
* A file that arrives as a recompressed *video* (not a document) is
  **accepted and flagged `low_res`**; the bot auto-replies asking for a
  resend as document. The reviewer sees the flag. (Decision, §13.)

## 4. Job state machine

```
received → proxy_ready → awaiting_review → ready → claimed (lease) → uploaded → delivered (box ACK) → done
                              │               │        │
                              └── discarded ◄─┘        └── failed ──► ready (retry) | discarded

also → discarded, since §51: from claimed, uploaded, delivered and done.
restore:  discarded → where it was discarded from;
          → ready when that was claimed, uploaded, delivered or done.
```

* `discarded`: a reviewer drops a junk or accidental video, from
  `awaiting_review`, `ready` or `failed`, and since §51 also after
  processing (`claimed`, `uploaded`, `delivered`, `done`); held raws may
  be deleted by workers after the grace period (§22). A clip that reached
  the studio is withdrawn from it, and restoring such a job sends it to
  `ready` to be rendered and delivered again (§51).
* `failed`: a worker reports an unrecoverable error (corrupt file, ffmpeg
  exit) from `received`, `proxy_ready` or `claimed`; the job records
  `failed_from`, the reviewer sees the message and chooses retry (back to
  `failed_from`) or discard.

* **Holders.** Two workers download each raw and verify the hash. The
  **master is always one holder** (downloads everything, even what it never
  edits). The second is chosen by the orchestrator among the fastest
  available downloaders. When both hold it, the VPS deletes its copy.
* **Master offline:** two other workers hold; the master backfills later
  from a peer over the tailnet. Workers serve held raws to each other.
* **Proxy.** The first holder renders a 480p ~1.5 Mbps proxy (NVENC if
  available, `-movflags +faststart`, constant frame rate so proxy time maps
  1:1 to the raw) and uploads it. Proxies are worker-made only (VPS never
  transcodes).
* **Review** (§6) sets cut in/out and fields → `ready`.
* **Processing.** A holder claims the job under a lease (expires on missed
  heartbeats), runs the ffmpeg pipeline (trim, overlay, loudnorm), uploads
  the clip.
* **Reprocessing** (reviewer changed a cut) is routed only to holders; if
  both are offline, any worker may fetch the raw from a holder when one
  returns; until then the job waits and the UI says so.

## 5. Scheduling and balancing

* **Pull model:** each worker holds at most one job per stage and asks for
  the next when free; 15 s heartbeats.
* No calibration phase. The orchestrator keeps rolling per-worker stats
  (download Mbps, process s/GB, upload Mbps) from the first jobs; used for
  second-holder placement and the fleet view.
* Worker drops → its leases expire and re-queue. New worker → eligible as
  soon as it registers.

## 6. Review

* Web UI on the VPS: incoming queue, thumbnail, proxy player, keyboard
  in/out marks, fields: prova, car number, passagem, show-pass flag. Team
  name resolved from the Baja app by car number.
* Proxies served **statically by Caddy** with HTTP range requests (no app
  process in the byte path); ~8 Mbps for five concurrent reviewers.
* **Retention:** proxies stay on the VPS. Evict only above a disk
  threshold, oldest completed jobs first. Any holder regenerates a proxy on
  request.

## 7. Delivery

* Worker pushes the finished clip **directly to the streaming PC** over the
  tailnet (receiver on the box = worker app in `studio` role).
* Fallback: VPS outbox; the streaming PC pulls, verifies checksum, ACKs;
  VPS deletes after ACK.
* A worker on the event LAN writes straight to the box's share.
* On the box, clips land in a folder layout OBS can play directly
  (`<prova>/<car>/<passagem>.mp4` plus a `latest.m3u` playlist), and the
  orchestrator exposes a **clip manifest endpoint**. A playout UI is a
  separate, later deliverable (LIVESTACK-8) reading that manifest.

## 8. Tailnet and enrollment

* Tags `tag:server` (VPS), `tag:worker`, `tag:studio` (streaming PC) with
  ACLs; orchestrator API and box receiver never public.
* One generic installer. The orchestrator issues a **one-time enrollment
  token** per volunteer; on first run the worker exchanges it for a
  single-use, tagged, pre-approved, **non-ephemeral** Tailscale auth key
  minted through the Tailscale API (OAuth client, auth-keys scope). Tagged
  nodes have no key expiry. A leaked installer grants nothing; every join
  is attributable.
* The same exchange also returns a **per-worker bearer token** used on
  every orchestrator call (§13).
* **Tags:** `tag:server`, `tag:worker`, `tag:studio`, plus `tag:enroller`,
  which is never applied to a device: it is the tag of the orchestrator's
  OAuth client and owns `tag:worker` and `tag:studio`, so one client can
  mint keys for either role (Tailscale requires a client-minted key to
  carry the client's tags or tags they own).
* **Exception to "never public":** `POST /enroll` must be reachable before
  the new PC is on the tailnet, so Caddy exposes that one route publicly,
  rate-limited; the token is one-time and high-entropy. Everything else is
  tailnet-only.
* **Ports (contract):** 443 Caddy public side (review UI, proxies, thumbs,
  `/enroll`, Evolution's own API/Manager UI; the Evolution→orchestrator
  webhook stays inside the compose network); 8080 Caddy tailnet side, published on the
  Tailscale IP only, plain HTTP (worker/studio API, inbox/outbox files);
  8000 orchestrator, reachable only inside the compose network; 8710 worker
  file server; 8720 studio receiver. Full table and ACL in `infra/tailnet/`.
* **Minting spec:** `infra/tailnet/mint_auth_key.md` (unused key expires
  after 1 h, fallback 86400 s if rejected). Env vars
  `TAILSCALE_OAUTH_CLIENT_ID`, `TAILSCALE_OAUTH_CLIENT_SECRET`,
  `TAILSCALE_TAILNET`, `TAILSCALE_API_BASE` (tests point it at a fake).

## 9. Worker packaging

* Python app frozen with **PyInstaller (onedir)**, wrapped in an **Inno
  Setup** installer: one UAC prompt, bundled BtbN NVENC ffmpeg, silent
  Tailscale MSI, NSSM service with auto-start, uninstall entry.
* First-run setup page on localhost: enrollment token, **working folder**,
  **storage cap**. Nothing else.
* Near the cap the worker stops volunteering as a holder but keeps
  processing what it holds (held raws are never evicted).
* Unsigned build → SmartScreen "unknown publisher"; document the
  click-through. NVIDIA GPU recommended, not required: the worker probes
  for `h264_nvenc` and falls back to `libx264 -preset fast`.

## 10. VPS sizing and caps

* Estimate: 200 passes × 500 MB = 100 GB raw/day through the VPS, pulled
  twice = 200 GB egress ≈ 4.5 h at 100 Mbps spread over the day.
* Inbox holds only files waiting for a second holder → normally
  near-empty. **Hard cap ~25 GB**; near it, the bot tells senders to hold.
  Only fills if all workers are offline.
* Proxies ≈ 6 GB per 200-pass event. Outbox used only on fallback, deleted
  on ACK.
* Evolution + Postgres + Redis are the real RAM consumers on the 4 GB box.

## 11. After the event

* ~~Raw archive = copy the master worker's folder to TrueNAS, unhurried.~~
  Superseded 2026-11-04 (LIVESTACK-38, decision by João): **processed
  clips are the archive; raws are deleted by hand after the event.**
* Workers keep every clip they render (`clips/<job>.<sha256>.mp4`) and
  evict one only after the master archived that exact clip, near the cap,
  oldest first. The master keeps a copy of **every** finished clip
  (task `archive_clip`, lowest priority), every version of a reprocessed
  pass (`<passagem>.mp4`, `<passagem>.v2.mp4`, …), in
  `clips/<prova-slug>/<car>/` like the box. Outbox copies go only after
  the studio ACK and the archive (or 72 h after the ACK).
* Post-event archive = copy the master's `clips/` folder to TrueNAS
  (`infra/vps/EVENT_DAY.md` "After the event"), then delete the raws.

## 12. Open questions (non-blocking)

1. How the number + "send as document" instruction reaches volunteers.
2. Which volunteers lend PCs, and their GPUs.

## 13. Implementation decisions (2026-10-25)

* **Monorepo** `jbresolin/baja-video-pipeline`:
  `orchestrator/`, `review_ui/`, `worker/`, `shared/` (schemas, API
  client, hashing, ffmpeg helpers), `infra/` (compose, Caddy, Tailscale
  ACLs, runbooks), `docs/`. The review UI is its own package and service
  (`review_ui/`, served under `/review` by Caddy, §16), talking to the
  orchestrator over its HTTP API. The old `baja-video-processor` repo is
  reference only; nothing is ported verbatim.
* **One worker codebase, three roles:** `master`, `worker`, `studio`.
  `studio` never volunteers as a holder and exposes the receive endpoint.
* **Stack:** Python 3.12, FastAPI, SQLite (WAL mode), `httpx`, `pydantic`,
  pytest, `uv` for dependencies, ruff for lint/format. Review UI is
  server-rendered HTML (Jinja2) + small vanilla JS modules, no build step.
* **Transfers:** plain HTTP over the tailnet with `Range` + SHA-256 resume.
  VPS→worker via Caddy static files; worker↔worker and worker→studio via a
  small HTTP file server inside the worker.
* **Auth:** per-worker bearer token issued at enrollment, checked by the
  orchestrator. The tailnet is the network boundary; the token is the
  identity. Everything is testable locally without Tailscale.
* **Testing:** pytest everywhere. Fakes for Evolution (a webhook poster),
  ffmpeg (tiny generated clips, libx264), Tailscale (token exchange
  mocked). Nothing in the test suite needs a GPU, a network or a WhatsApp
  account.
* **Workflow:** one branch per work item, PR to `main`, João reviews and
  merges. Plane statuses track PRs.

## 14. Code standards (apply everywhere)

The code is AI-assisted and reviewed by a human who mostly reads the
tests. Therefore:

* Descriptive function and variable names; a comment wherever intent is
  not obvious from the name.
* Moderate file sizes (split before ~300 lines); clear folder structure.
* Extensive tests. **Comments in test code assume a complete beginner**:
  say what the test sets up, what it does, and why the assertion proves
  the behaviour.
* No cleverness that saves lines at the cost of readability.
* **A client never breaks because the server added a field:** in
  `shared/models`, what the orchestrator receives (requests, uploads,
  heartbeats, worker reports) derives from `ReceivedByServer`
  (`extra="forbid"`), everything a worker, the studio or the review UI
  reads from it derives from `ReadByClients` (`extra="ignore"`), and each
  model's docstring says which.
* **Test credentials are obvious placeholders in one place.** Every username,
  password, token or key a test needs comes from
  `shared/testing/credentials.py`, named and valued so nobody (and no secret
  scanner) can mistake it for a real one (`PLACEHOLDER_PASSWORD =
  "placeholder-password-for-tests"`). No inline `password="..."` literals in
  tests; a test enforces it. `.gitguardian.yaml` ignores `tests/**` and that
  module for `ggshield`; the GitGuardian GitHub check is set to Neutral for
  this repo and test findings are dismissed as "test credential". CI
  scripts (`installer/ci/*.ps1`) generate any password they need at run
  time; the same test checks them for password literals.

## 15. Wave-1 reconciliation (2026-10-25, PRs #1–#3)

Decisions that resolve differences between the contract, tailnet and VPS
PRs. Where a PR disagrees with this section, this section wins.

* **Media retrieval.** No MinIO/S3 and no base64 in the webhook. The
  orchestrator streams the encrypted document from the WhatsApp CDN
  (`documentMessage.url` / `directPath`) and decrypts while streaming
  (AES-256-CBC; keys from HKDF-SHA256 over `mediaKey` with info
  `WhatsApp Document Keys`), verifying `fileEncSha256` on the ciphertext
  and `fileSha256` on the plaintext. `mediaUrl` is not used. Reference
  implementation: Baileys `downloadContentFromMessage`.
* **Evolution webhooks.** Instance webhook → orchestrator
  (`POST /intake/evolution-webhook`, header `X-Webhook-Secret`, reply 2xx
  fast, download asynchronously). No global webhook; nothing else consumes
  this instance. Bot replies via Evolution `sendText`. Image pinned `evoapicloud/evolution-api:v2.3.7`.
* **File serving.** Caddy serves `/inbox/*` and `/outbox/*` on the tailnet
  listener with `forward_auth` to `GET /auth/file` on the orchestrator
  (bearer in `Authorization`, path in `X-Forwarded-Uri`; 2xx allows).
  Task offers from `/workers/{id}/next` carry the absolute download URL;
  there is no `/jobs/{id}/raw` or `/outbox/{id}` byte endpoint on the
  orchestrator. Writers drop in-progress files as `<name>.part` (plus
  `<name>.part.json` for resume state) and rename when complete; Caddy hides
  `*.part`, `*.part.json` and dot-files.
* **Reviewer auth.** Review UI is public behind Caddy Basic auth. One file
  of named reviewers at `/srv/pipeline/reviewers.txt` (`BVP_REVIEWERS_FILE`)
  is read by both Caddy (for `/review*`, `/proxies/*`, `/thumbs/*`) and the
  orchestrator (`reviewerBasic`); Caddy forwards `Authorization` and adds
  `X-Reviewer`. **Format:** one `username bcrypt-hash` pair per line,
  separated by a space, `#` starts a comment (Caddy cannot import real
  htpasswd `user:hash` lines).
* **`/enroll`** is routed publicly on the 443 site; the orchestrator
  rate-limits it per source IP itself (Caddy has no built-in limiter).
* **Peer and studio file servers** (8710, 8720) stay unauthenticated in v1;
  the tailnet ACL is the boundary. Short-lived fetch tokens are a later
  hardening item.
* **Env and paths.** All orchestrator settings are `BVP_*`.
  `BVP_DATA_DIR=/srv/pipeline` holds `inbox/ proxies/ thumbs/ outbox/
  db/bvp.sqlite3`. Caps: `BVP_INBOX_HOLD_GB=22` (soft: bot asks senders to
  hold), `BVP_INBOX_CAP_GB=25` (hard), `BVP_PROXY_EVICT_MIN_FREE_GB=10`.
* **Contract decisions accepted as-is** from PR #3: `/next` offers,
  `/claim` reserves; 45 s lease TTL with 15 s heartbeats; chunked resumable
  uploads with `Upload-Offset/Length/SHA256`; studio ACKs direct pushes;
  `PUT /jobs/{id}/thumbnail` (worker-made) and `GET /health`; optimistic
  `expected_version` on review updates; generated OpenAPI checked in CI;
  `tests/<package>/` layout; ffmpeg settings in PR #3 §29–31.
* **HDR footage.** The worker probes `color_transfer`; for `smpte2084` or
  `arib-std-b67` it tone-maps to BT.709 (zscale + tonemap) before the
  yuv420p conversion, for proxy and final render alike.
* **Port correction.** Worker file server is **8710** (PR #3 said 8770).

## 16. Contract PR #3 final decisions (2026-10-26)

* Media keys follow Baileys: `WhatsApp Document Keys` for documents,
  `WhatsApp Video Keys` for the `low_res` video case; `fileEncSha256`
  covers ciphertext plus the 10-byte MAC. Webhook `url` is honoured only
  under `BVP_WHATSAPP_MEDIA_BASE_URL`, else rebuilt from `directPath`.
* Webhook answers 202 immediately; the job exists only after every check
  passed, otherwise the bot asks for a resend.
* `/enroll`: 10 requests per source IP per 600 s → 429 `rate_limited` with
  `Retry-After`. Source IP from the last `X-Forwarded-For` hop, trusted
  only from `BVP_TRUSTED_PROXY_CIDRS`.
* Offers: `download_raw` carries `download_url` + `fallback_download_urls`
  (peers on 8710); `deliver` carries `download_url`. `/auth/file` allows
  `/inbox/<job>.<ext>` only to a worker with a `download_raw` lease on that
  job, `/outbox/<job>.mp4` to the studio only.
* Heartbeat answers carry `deletable_job_ids` so holders purge raws of
  discarded jobs.
* `TAILSCALE_*` env names are the one exception to the `BVP_*` rule.
* Studio receiver is its own server on 8720; peer file server on 8710.
* Review UI runs as its own service (`review_ui/` package, port 8001 on the
  compose network, Caddy routes `/review*` to it) and talks to the
  orchestrator over the HTTP API as a reviewer. This keeps it independent
  of the orchestrator's internals and testable against a fake orchestrator.


## 17. Wave-2 integration decisions (2026-10-27, PRs #4–#6)

Rulings on the open questions raised by the orchestrator, worker and
review-UI PRs. Contract amendments here are implemented by the integration
pass and regenerated into `orchestrator/openapi.yaml`.

### Contract amendments
* `GET /jobs/{job_id}/events` and `GET /events?worker_id=&since=&limit=`
  (reviewer or admin): the orchestrator's event log, oldest first.
* `Job.frame_rate` (float, nullable): set by the first holder from ffprobe
  when it uploads the proxy (`PUT /jobs/{id}/proxy` gains a `frame_rate`
  field). The review UI steps frames with it; falls back to 30.
* `ProcessTask` offers carry `delivery: {mode: "direct"|"outbox",
  studio_url: str|null}`. The orchestrator decides (direct when a studio is
  online); the worker never infers it from `GET /workers`.
* `/enroll` response gains `tailnet_base_url`. The worker sends its bearer
  token to exactly two origins: `orchestrator_url` and `tailnet_base_url`.
* Master backfill needs no new query: the orchestrator keeps offering
  `download_raw` to the master for every job it does not hold — any state
  except `discarded`, including `done` and `failed` — lowest priority after
  live work. The worker's manifest-based workaround is removed.
* `POST /jobs/{id}/failed` gains `scope: "job"|"worker"`. `worker` means
  "this worker could not do it" (disk, local ffmpeg, network): the worker
  is excluded from that task on that job and the task is re-offered; the
  job itself fails only after two different workers report `worker` scope
  for the same task. `job` means the input is bad (hash mismatch at the
  source, undecodable file): the job fails at once. Default `worker`.

### Behaviour confirmed as built
* A heartbeat whose `held_job_ids` omits a raw drops that holder (and logs
  an event). Reprocessing of a job whose holders are offline waits and
  says so; a non-holder fetching from a returning holder is not built.
* In-memory `/enroll` rate limiter is fine (single process).
* Worker-detected bugs are reported as `failed` (scope `worker`).
* Worker keeps a `.part` for 24 h after a lost lease and resumes if the
  same job is offered again.
* Studio persists pending ACKs to a small JSON file and replays them.
* Bearer token in `worker.json` is plaintext; the installer restricts the
  working folder's ACL to SYSTEM + Administrators. DPAPI is a later item.
* Port 8700: worker setup/status page, localhost only (listed in the port
  table as not-on-tailnet). 2 GiB free-disk reserve under the cap.
* "Re-render proxy" button is always available.

### Team lookup
The Baja app has no documented teams API yet. `shared`/orchestrator get a
small adapter with two sources, both optional and neither required at
startup: `BVP_TEAMS_FILE` (CSV `car_number,team_name,school`, reloaded on
change) and `BVP_BAJA_APP_URL` (`GET /api/teams/{car}` as implemented,
lenient fields). File first, then API, then "unknown". The real API path is
confirmed later by João.

### Infra and naming
* Reviewers file is **`/srv/pipeline/reviewers.txt`** everywhere (it is not
  htpasswd format, so the `.htpasswd` name goes).
* Compose: `REVIEW_UI_IMAGE`, `BVP_TEAMS_FILE`, `BVP_BAJA_APP_URL`
  (optional) added; `BVP_EVOLUTION_API_KEY` is the canonical name
  (`_INSTANCE_TOKEN` accepted as alias); runbook creates
  `/srv/pipeline/{inbox,proxies,thumbs,outbox,db}` owned by uid 10001.
* CI builds and pushes `ghcr.io/jbresolin/baja-orchestrator` and
  `ghcr.io/jbresolin/baja-review-ui` on pushes to `main` (tag `main` and
  the short SHA) and on `v*` tags.
* Root README folder map and §13 updated: review UI is its own package.

## 18. Integration PR #7 amendments (2026-10-27)

* Frame rate travels as a `Frame-Rate` header on the chunked proxy upload
  (there is no JSON body on that POST).
* Unknown team → `team_name` empty and `GET /teams/{car}` → 404. The
  literal "unknown" is never stored, so it cannot reach the overlay or
  `latest.m3u`.
* Failure scope exceptions: the master's `download_raw` and the studio's
  outbox pull report nothing on a network failure and simply let the lease
  expire, because a `worker`-scope report would bar the only machine that
  can do that task. Everything else follows §17.
* Known gap: `worker/README.md` local-dev recipe points workers at a bare
  orchestrator, which does not serve raw bytes (Caddy does). Fixed in wave 3
  by a dev-only static file route behind `BVP_DEV_MODE=1`.

## 19. Wave-3 decisions (2026-10-27, PR #9)

* Intake ignores group chats entirely (no job, no reply); DMs only, per §3.
* `reviewers.txt` is reloaded on change, like `teams.csv`; no restart to
  add or remove a reviewer.
* Dev mode (`BVP_DEV_MODE=1`, localhost only) serves inbox/outbox/proxies/
  thumbs from the orchestrator with the Caddy rules, so the local recipe
  needs no Caddy.
* `GET /metrics` (admin bearer, Prometheus text) added; contract 1.1.0.
  Counters reset on restart; no Prometheus/Grafana in compose.
* Nightly `backup.sh` via systemd timer, 14 dated folders, `.env` excluded.
* A good document gets "✅ Vídeo recebido! Obrigado." once per video.
* The smoke script probes the public side with an empty `POST /enroll`
  expecting 400 (one of the VPS IP's 10 tries per 10 min). Accepted.

## 20. Installer (PR #8) and VPS stack split (2026-10-27)

Installer, as built:
* `BajaWorker.exe` (PyInstaller onedir + Inno Setup), service `BajaWorker`
  under NSSM, install dir `C:\Program Files\BajaWorker`, data `C:\BajaWorker`
  (ACL: SYSTEM + Administrators), firewall rules for 8710/8720, setup page
  on localhost:8700. Uninstall keeps `C:\BajaWorker`.
* First run is `BajaWorker.exe --first-run` (frozen, Linux-tested with a
  fake `tailscale`); re-runnable from the Start menu.
* Tailnet hostname `baja-w-<8 chars of worker id>` or `baja-studio`
  (generic on purpose: hostnames can reach public certificate logs).
* Vendor payloads pinned by SHA-256 in `installer/vendor.lock`, with mirror
  fallbacks checked against the same hash.
* Enroll URL baked at build time from the repository variable
  `BVP_ENROLL_URL`; `v*` builds fail without it. Set it before release 1.
* Not yet verified on a physical Windows PC: SmartScreen/UAC flow, real
  `tailscale up`, boot ordering, NVENC, upgrade over an enrolled install.

VPS layout (supersedes the single compose in §2/§15):
* The staging VPS runs three stacks. **Base** (repo `jbresolin/baja-vps`,
  always on): Caddy on host 80/443 importing `/srv/caddy/conf.d/*.caddy`,
  Evolution, Postgres, Redis, Evolution backups, external network
  `baja-edge`. **Scoring staging** (repo `baja-sae-brasil-online`): nginx
  unpublished, joins `baja-edge`, reached by Caddy at `baja-nginx:80` via a
  permanent compose override. **Pipeline** (this repo, up only around
  events): orchestrator + review UI on `baja-edge`, its own small Caddy for
  the tailnet listener on `TAILSCALE_IP:8080`, `up.sh`/`down.sh` that
  install/remove `conf.d/pipeline.caddy`, reload Caddy and toggle the
  Evolution instance webhook.
* If the scoring stack is down Caddy answers 502 for its hostnames;
  accepted on a staging box.
* Cloudflare Tunnel was considered and rejected for the public side
  (concern about tunnel limitations); Caddy terminates TLS.

Pipeline stack as built (`infra/vps/`, follow-up to PR #9):
* `docker-compose.yml` (project `baja-pipeline`): orchestrator and review UI
  on `baja-edge` with aliases `bvp-orchestrator` / `bvp-review-ui` (a bare
  `orchestrator` could collide on a shared network), plus a private
  `pipeline` network to `pipeline-edge` (Caddy, `Caddyfile.tailnet`,
  published on `${TAILSCALE_IP}:8080` only).
* `conf.d/pipeline.caddy` is a template; `up.sh` renders it with
  `envsubst '${PIPELINE_DOMAIN} ${CADDY_PIPELINE_DIR}'` because the base
  Caddy's own environment is the base repo's. The base Caddy serves
  `proxies/`/`thumbs/` and reads `reviewers.txt` from a read-only mount of
  `/srv/pipeline` (a requirement on the base stack). A reload the base Caddy
  refuses rolls the file back, so it never blocks other stacks' reloads.
* The webhook is set with `POST /webhook/set/{instance}` (v2.3.7 has no PUT
  route) using the instance token, so the global Evolution key is not in
  this repo. `down.sh` disables it but leaves a webhook pointing at another
  URL alone.
* `baja-edge` is `10.201.0.0/24` (the base stack pins it; this compose joins
  it as external with no subnet). The pipeline's own network is pinned to
  `10.202.0.0/24`. `BVP_TRUSTED_PROXY_CIDRS=127.0.0.1/32,10.201.0.0/24,10.202.0.0/24`
  in `.env`; the orchestrator's default also gained `10.201.0.0/24`. The
  smoke test fails if a `baja-edge` subnet is not covered.
* The pipeline hostname is DNS-only at Cloudflare (grey cloud): HTTP-01
  certificates, no Cloudflare-only matcher, the TCP peer is the real client.
* Backups cover only the pipeline (SQLite, reviewers, teams); the timer's
  `ExecCondition` skips nights when the orchestrator container does not exist.

### §20 addendum — edge network and Cloudflare (2026-10-28)
* `baja-edge` is an external network on the fixed subnet **10.201.0.0/24**
  (outside Docker's default pools, 172.16/12, 192.168/16 and Tailscale's
  100.64/10), created by the base stack.
* Staging hostnames stay Cloudflare-proxied (orange): their vhosts accept
  connections only from Cloudflare's IPv4+IPv6 ranges (`remote_ip`), use the
  same ranges as `trusted_proxies`, pass `CF-Connecting-IP` through
  unchanged and forward `X-Forwarded-For/-Proto`; nginx trusts only the
  `baja-edge` subnet as proxy. Certificates via DNS-01 (caddy-dns/cloudflare,
  custom Caddy build) with Cloudflare SSL mode Full (strict).
* Pipeline hostnames are DNS-only (grey): open vhosts, ordinary HTTP-01.
* Pipeline: `BVP_TRUSTED_PROXY_CIDRS` must include `10.201.0.0/24` (the base
  Caddy's address) and the pipeline's own compose network; the `/enroll`
  rate limiter reads the last `X-Forwarded-For` hop as before.

### §20 addendum 2 — stack split as built (2026-10-28, baja-vps PR + PR #10)
* Pipeline's own compose network: **10.202.0.0/24**; services answer on
  `baja-edge` as `bvp-orchestrator` and `bvp-review-ui`.
* Base Caddy is a custom build `baja-caddy:2.11.7-cf0.2.4` (caddy-dns/
  cloudflare v0.2.4). Cloudflare ranges are a static list in
  `caddy/cloudflare-ips.env`, feeding both the `remote_ip` gate and
  `trusted_proxies`; `refresh-cloudflare-ips.sh` updates it.
* Staging vhosts: apex, api, certificado, fila, juiz, resultados, forum
  under BAJA_DOMAIN, plus FORMULA_DOMAIN. `www` is not served (no nginx
  template). Port 80 is ungated (HTTPS redirect only).
* Evolution webhook is set with `POST /webhook/set/{instance}` using the
  instance token (`EVOLUTION_URL` + instance token in the pipeline `.env`;
  the global Evolution key never leaves the base stack).
* Caddy reload: `docker exec caddy caddy reload --config /etc/caddy/Caddyfile`.
* Scoring repo must add `set_real_ip_from 10.201.0.0/24` with
  `real_ip_header CF-Connecting-IP` in its staging override.

### §20 addendum 3 — base stack PR #1 (2026-10-29)
* Evolution Manager/API is tailnet-only on `TAILSCALE_IP:8081` (admins
  only in the ACL; workers never see it). Pipeline worker API stays on 8080.
* Scoring staging needs a third `LISTEN_MODE` (plain HTTP behind a
  TLS-terminating proxy, `https://` links, trusts `X-Forwarded-Proto`);
  `listen-tls` loops and `listen-http` yields `http://` links. Owned by the
  scoring-repo override PR.
* Event days: the scoring staging stack is stopped (T-7) and restarted
  after; no memory limits added to it.
* Off-VPS copy of the base-stack backups (rclone to the Google Shared Drive
  used by the platform backups): later item, not a blocker.
* Compose project `baja-base` reuses the old `baja_*` volume names so the
  WhatsApp session and certificates survive the switch.


### §8 addendum — shared tailnet (2026-11-03)
Supersedes "Baja tailnet" and `tag:server` above. The pipeline joins the
**existing** Baja tailnet (platform prod + staging, Uptime Kuma, João's
devices). Prod and staging stay untagged member devices; the staging VPS is
addressed by the pre-existing host alias `baja-staging`. Isolation: the
tailnet's allow-all rule is `autogroup:member → autogroup:member` and tagged
devices are not members, so `tag:worker`/`tag:studio` nodes reach only what
`infra/tailnet/acl.hujson` grants (staging:8080, worker:8710, studio:8720)
and are reached only by admins. The policy's tests assert workers are denied
prod, staging SSH/443/8081 and the monitor. `acl.hujson` is now the complete
policy file. Key expiry must be disabled on `baja-teste1` (staging).

## 21. Admin page (LIVESTACK-37, 2026-11-05)

Everything the operator used to configure by editing files on the VPS or
by curl is a page under `/review/admin/` (pt-BR, admins only). Only
secrets are edited on the server. **Supersedes** §15 "Reviewer auth", §17
"Team lookup" and the `reviewers.txt`/`teams.csv` reload rule of §19.

* **Login in the app.** Users (bcrypt hash, role `reviewer`/`admin`,
  disabled flag) live in the orchestrator's DB. `POST /auth/login` issues a
  session (only its SHA-256 stored, 12 h idle timeout); the review UI keeps
  it in the `bvp_session` cookie (httpOnly, Secure, SameSite=Lax, path `/`)
  and forwards it as `sessionBearer`. Caddy has no `basic_auth`;
  `/proxies/*` and `/thumbs/*` use `forward_auth` to `GET /auth/media`.
  `reviewers.txt` is imported once into an empty users table
  (`BVP_BOOTSTRAP_ADMIN` becomes admin), then ignored. Contract 2.0.0.
* **Bare domain.** `redir /review/ 302` was parsed as matcher `/review/`
  and target `302`, so `/` got an empty 200; now `redir * /review/ 302`.
* **Contacts.** Every DM sender is recorded (`unknown`). Intake mode
  `open`/`allowlist`; blocked senders get nothing, unallowed ones in
  allowlist mode one `SENDER_NOT_AUTHORIZED` per 24 h (videos only). A
  contact's default prova is filled into their jobs.
* **Provas and teams from the Baja results API** (brief amendment
  2026-11-04), for the event id set in Settings: on change, on the Sync
  button, every 6 h. Keyed by API prova id / car number; adds and renames,
  never deletes (missing rows become inactive). Manual provas stay, listed
  after synced ones; a manual correction of a synced team is an override
  kept across syncs. A prova's slug is fixed at creation, so a rename keeps
  the clip folder; `ready`/`reprocess` need a prova from the table
  (`unknown_prova`). The overlay uses the team's `short_name`. The
  `BVP_BAJA_APP_URL` adapter and any teams CSV upload are gone.
* **Settings** (intake mode, inbox soft cap, proxy eviction threshold,
  installer URL, event id, results API URL) are stored in the DB; `.env`
  gives first-start defaults only. Secrets show as configured/missing.
* **Enrollment and workers.** Tokens are listed (unused/used/expired/
  revoked) and unused ones revoked; a revoked worker's token answers 401,
  its leases end and its holder rows are dropped. Tailnet removal is manual.
* **Audit.** Every admin change is an event with `details: {before,
  after}`; each page shows its latest changes (`GET /admin/audit`).

## 22. After the first real video (LIVESTACK-38, 2026-11-04)

The first real video went end to end on the production VPS on 2026-11-04.
Fixes and additions, with the decisions taken while building them (the PR
"Review and bot fixes from the first real video" lists them in full):

* **Review version.** `Job.version` only moves on reviewer actions (any
  `PATCH …/review`, including the state change it causes); machine
  activity never bumps it, so a busy worker no longer makes every save a
  `version_conflict`. `regenerate-proxy` does not bump it either.
* **Media info.** The first holder sends the raw's whole ffprobe report
  (`PUT /jobs/{id}/media-info`, contract 2.1.0); every location/GPS tag is
  removed on the worker and again on the orchestrator, only
  `location_present` is kept. The job page shows it under the player.
* **Bot answers on the video.** ✅/⚠️/❌ reactions on the volunteer's
  message (its key as it arrived, `@lid` included); every text is a quoted
  reply to that video, sent to the phone JID. A ⚠️ is never replaced by ✅.
* **Discard can be undone** (`restore`, back to `discarded_from`). Nothing
  is deleted during the discard grace period (24 h, inbox copy included;
  editable on the admin Settings page, fixed on the job at discard time);
  after it, restore works while a copy is left, else `raw_unavailable`.
  `discarded` is therefore no longer a final state.
* **Clips are the archive** (§11 as amended): workers keep their clips,
  the master archives every version (`archive_clip`), outbox copies wait
  for ACK + archive (72 h at most, also a Settings value), signed-in users
  download outbox clips at `/clip-downloads/*` (Caddy `forward_auth` to
  `/auth/media`, like proxies) and see where each clip is.
* **Clip overlay** drawn with Pillow in BajaOvrLay's Ardósia lower-third
  look, from a vendored `tokens.css` and Bebas Neue (`worker/overlay_theme/`).
* **Worker for novices:** a tray icon (`BajaWorkerTray.exe`), pause
  (`paused` in the heartbeat: no offers, still serves peers), stop/start
  without UAC (service rights for Users), a pt-BR status page and a local
  JSON API on 127.0.0.1:8700; a pending tailnet join is explained in pt-BR
  instead of a `ConnectError`.

## 23. Admin polish from real use (LIVESTACK-42, 2026-11-05)

After a day of real use (brief "05 — Worker and admin polish from real
use", items 6-11; the worker items are LIVESTACK-41). Contract 2.2.0.

* **Names on the clips.** Settings has two independent choices, team
  full/short and school full/sigla (default short/sigla, the old look); a
  missing name falls back to the other. Applied when a render is offered
  (`domain/clip_names.py`), so a change affects every clip rendered
  afterwards, and in what the UI shows for a clip (job page, clips page).
  `ProcessTask.school_short` carries the full school name under "completo"
  rather than adding a field, so workers need no change. `latest.m3u` keeps
  the full team name. Migration 0008 stores the full school name on jobs;
  older jobs fall back to the sigla.
* **Worker display name.** `Worker.name` is the display name (typed on the
  token form, prefilled with the host name; changed on Admin → Workers);
  `Worker.hostname` is shown beside it.
* **One master, switched in the UI.** "Tornar master" promotes a worker and
  demotes the master in one step; only master ↔ worker (a studio has
  tag:studio and enrolls again). Workers send their running role in the
  heartbeat and get the orchestrator's back (never to workers that do not
  send it, since older parsers refuse unknown fields); on a difference they
  save it and restart through NSSM. Deploy the orchestrator before workers
  that send `role`.
* **History out of the way.** Revoked workers are off Frota and folded at
  the bottom of Admin → Workers; spent tokens are folded on Cadastro de PCs.
* **Banners** keep their text in a `<p>`; only a banner with a button beside
  its text is a flex row.
* **In-place admin toggles.** Provas activate/order and contacts
  allow/block answer with re-rendered rows over JSON; no reload.

## 24. Worker polish from real use (LIVESTACK-41, 2026-11-05)

João upgraded his desktop worker to 0.2.0, re-enrolled it and ran the
first studio. The worker-side fixes (brief "05 — Worker and admin polish
from real use", items 1–5 and 12–15; installer 0.3.0, contract 2.3.0):

* **The status page always comes up** (`worker/lifecycle.py`). Page and
  local API start first, unconditionally; then visible phases: broken
  `worker.json` (shown with file, line, column and a pt-BR hint, never a
  crash), token form, studio clip folder, waiting for the tailnet address
  ("Esta máquina não está conectada à rede Baja.", and explicitly when the
  saved address is not this PC's any more), running. `BajaWorker.exe
  --service` no longer waits for Tailscale before starting the worker.
* **"Registrar de novo"** (page and tray) clears only the identity and
  returns to the token form in the same process; offered automatically
  when a heartbeat gets 401 (revoked).
* **"Usar a rede atual"** (`--first-run`, non-studio, only when Caddy's
  tailnet listener already answers `/health`): the PC stays on its own
  tailnet, heartbeats say `shared_tailnet`, and the orchestrator never
  makes it a second holder or a peer source and tells it "outbox".
* **Studio clip folder** chosen at setup (default `C:\BajaClips`), Users
  get inherited read access (by SID); the page shows `latest.m3u` for OBS.
* **The page never reloads**: only its live region is refreshed in place;
  a form in use is never replaced.
* **File names people can read**: clips `<prova>/<car>/<prova>-<car 3
  digits>-p<passagem>[-vN].mp4` everywhere (studio, archive, kept clips,
  downloads); raws on workers `<sender>-<YYYYMMDD-HHMMSS>-<job id first
  8>.<ext>`, fixed at intake; the VPS inbox keeps `<job_id>.<ext>`.
  Nothing on disk is renamed.
* **Delivery to the studio is idempotent and lock-tolerant**: same content
  = delivered, locks retried, a locked clip on air is never overwritten
  (new version beside it as `-v2`). The double delivery came from the
  worker's 60 s outbox fallback racing a late studio ACK; the worker now
  checks the job first. Workers probe the studio (3 s) before pushing and
  remember an unreachable one for 5 minutes.
* **"Baixar original"**: task kind `upload_original`, temporary
  `originals/` on the VPS (24 h after the last request, 10 GB cap, both
  Settings values), served by Caddy under the raw's readable name.

## 25. Edits after delivery (LIVESTACK-43, 2026-11-06)

João changed the cut-in of a job whose clip was already on the studio
box: the save worked, but nothing said the clip on air no longer matched,
and no re-render followed (brief "06 — Edits after delivery are visible
and reprocessable"). Contract 2.4.0.

* **Clips remember their render inputs.** Each clip version keeps what it
  was rendered from (cuts, review fields, name choices and the overlay
  texts they give, overlay theme version = SHA-256 of the worker's
  `tokens.css`, the raw's sha256). The worker reports them
  (`PUT /jobs/{id}/render-inputs`) before delivering; the orchestrator
  snapshots the task it handed out at every process claim, which supplies
  the name choices (workers only see chosen names) and stands in when a
  worker reports nothing. No `ProcessTask` field was added; but `Job`
  gained `clip_inputs` (and `ClipVersion.render_inputs`), and workers
  before this one refuse unknown fields when they read `GET /jobs/{id}`
  (studio playlist titles, outbox deliver, the direct-push fallback
  check). So, as for 2.3.0, **upgrade the workers together with the
  orchestrator** this time. From this version on, clients ignore fields
  they do not know (§14), so later additions need no lockstep upgrade.
* **Mismatch is computed by the orchestrator** (it knows the Settings),
  newest version against the review now: `Job.clip_inputs`,
  `ManifestEntry.clip_inputs`, `JobSummary.clip_outdated`,
  `GET /review/queue?outdated=true`. Texts are compared, not choices, so a
  choice that draws the same name is no difference. Clips rendered before
  this have no recorded inputs and show no warning rather than a guessed one.
* **Reprocess is the obvious action after delivery.** "Salvar e
  reprocessar" is the existing `reprocess` action (it always saved the
  fields it carries), now the primary button whenever a clip exists; it
  was already offered for enviado/entregue/concluído on main, but looked
  like a second-rank button next to "Salvar". The next rendering is
  delivered under its `-vN` name, so the version on air is never written
  over; `latest.m3u` moves to it. With no holder online the reprocess is
  accepted and the job says it waits for one, at once.


## 26. First test of 0.3.0 (2026-11-06)

Fixed on main after João's first end-to-end test of installer 0.3.0.

* **Cuts are optional.** Many videos need no trimming. On `ready` and
  `reprocess` an empty cut-in is stored as 0 and an empty cut-out as the
  probed duration, so the job, the render inputs and the mismatch check
  all show the cut that is rendered. `save` leaves them empty. The job
  page's empty cut fields say "início do vídeo" / "fim do vídeo".
* **Refused task kinds are asked for again after 5 minutes.** A worker
  that met an orchestrator older than one of its task kinds stopped asking
  for that kind until it was restarted. With the usual order (workers
  first, then the VPS), "Baixar original" then stayed on "Preparando"
  for good.
* **Outbox wording.** A clip in the outbox is "esperando o estúdio
  buscar", not "estúdio offline": a worker on a shared tailnet always
  delivers through the outbox while the studio is online.
* **Frota.** The studio is never "perto do limite" (it takes no raws, so
  the orchestrator always reports `accepting_new_raws: false` for it), and
  the online count leaves out revoked workers, as the list already does.
* **The studio's outbox ACK reaches the orchestrator.** Caddy's tailnet
  listener sent every `/outbox/*` request to the file check, including the
  studio's `POST /outbox/<job_id>/ack`, which it refused with 403. A clip
  pulled from the outbox was stored but never confirmed, and the studio
  retried every lease (45 s). Only GET/HEAD go to the file check now. The
  end-to-end tests route the workers' API calls through the fake Caddy, as
  on the VPS, and cover the outbox route. `up.sh` recreates `pipeline-edge`
  every time, so a pulled `Caddyfile.tailnet` is really loaded.
* **The :8700 page shows the installer's version** (it showed the Python
  package's "0.1.0" on every build).
* **Shared-tailnet workers are offered the direct push again.** LIVESTACK-41
  item 4 sent every clip from a "rede compartilhada" worker to the outbox,
  on the assumption that it cannot reach the studio. João's desktop can
  (the studio is shared into his tailnet), and pushed directly until the
  VPS was updated. The orchestrator cannot tell, so it offers the push and
  the worker's 3 s `/health` check (item 13) falls back to the outbox.

## 27. Help numbering the passagens (LIVESTACK-45, 2026-11-06)

A reviewer must say whether a video is a car's 1st, 2nd or nth passagem in
a prova, and nothing on screen helped: the queue was in arrival order,
which is not filming order, and the job page showed no other video of the
car (brief "08 — Help reviewers number the passagens"). Contract 2.5.0.

* **Every job has a recording time** (`Job.recorded_at` and
  `recorded_at_source`, also on `JobSummary`): the raw's `creation_time`
  (format tags, else the first video stream's) when plausible (not after
  the bot received it, not more than 7 days before), else the WhatsApp
  send time (`source.sent_at`, now stored), else the time received
  (`source.received_at`, the webhook's arrival, not the job's creation
  after the download). Rules in `orchestrator/domain/recording_time.py`.
  The send time gets the same plausibility test. A `creation_time` without
  a zone is UTC; one with an offset is converted.
* **No worker change.** The first holder already sends the whole ffprobe
  report (`PUT /jobs/{id}/media-info`, §22), tags included; the
  orchestrator reads `creation_time` from it when it arrives. 0.3.0
  workers need nothing, and they ignore the new answer fields (§14).
* **Older jobs.** Migration 0011 gives every job its creation as
  recording time (`received`); the first start then reads the probe report
  already stored, once (`first_start.backfill_recorded_at`), without
  touching `updated_at`.
* **The review queue is in filming order**: `GET /review/queue` sorts by
  `recorded_at`, then arrival, then id, for every state filter (the clips
  page's outbox list uses the same call; its order does not matter there).
  Each row says "gravado 14:02" (São Paulo time, with the date when not
  today) with a small "envio" or "chegada" marker when it is not the
  file's own time.
* **One car's videos:** `GET /review/car-videos?prova=…&car_number=…`
  (reviewer session) lists them, discarded ones left out, in filming
  order. Jobs are matched by the prova's clip folder (slug), and `prova`
  may be a name or a slug, so a renamed prova, or a page still showing
  the old name, finds the same videos.
* **The suggestion and the warnings are computed by the review UI**, in
  Python (`review_ui/passagem_help_view.py`), from that list and the form
  values; the job page asks `GET /review/api/jobs/{id}/passagem-help` on
  every change of prova, car or passagem (debounced) and swaps the panel
  in, never reloading. Suggestion: one more than the passagem of the last
  numbered video filmed before this one; 1 when none was; **no
  suggestion** when that number is already another video's (the text then
  says which, so the reviewer checks both instead of clicking a wrong
  number). It is applied only by the "Usar passagem N" button. Warnings:
  one per other video with the same number; at most one per direction for
  the order (the first video filmed after this one with a lower number,
  the last one filmed before it with a higher number).
* **Warnings never block.** They show under the passagem field and in a
  box above the action buttons; "Pronto" and "Salvar e reprocessar" ask
  for a confirmation listing them, and go ahead on OK.
* Times in the panel show the date only when not on this video's day; the
  order is called approximate when any time in it is a send or arrival
  time. The job page's header says when the video was filmed and how that
  is known.
* **Not handled:** cameras that write local time as if it were UTC (some
  action cams) look 3 h early and pass the plausibility test; a phone's
  `com.apple.quicktime.creationdate` (local time with offset) is not read.
  Matching passagens to official results and automatic numbering stay out
  of scope.

## 28. Welcome message for new contacts (LIVESTACK-44, 2026-11-06)

When João adds a filmmaker on Admin → Contatos, the bot now tells them
which number it is and how to send videos (brief "07 — Welcome message
for new contacts"). This also answers §12 open question 1 for anyone
added by hand. Part of contract 2.5.0, with LIVESTACK-45 (§27); neither was
deployed before both merged.

* **One text, a setting.** `AdminSettings.welcome_message`, edited on
  Configurações, stored with the other settings (no `.env` value; the
  shipped pt-BR default lives in `shared/welcome_message.py`, seeded on
  first start like every new key). Stored with `\n` line ends and the ends
  trimmed; at most 2000 characters. Empty = feature off.
* **Placeholders.** `{nome}` = the contact's display name, `{prova}` = their
  default prova; nothing when missing, and then the one space and a comma
  right before the placeholder go too ("Olá {nome}!" and "Olá, {nome}!" →
  "Olá!"). Anything else in braces stays as typed. The same rule in Python (sending, server-side preview)
  and `review_ui/static/js/welcome.js` (live preview), tested on the same
  cases. The preview uses the example values "Maria Conceição" / "Enduro".
* **Sending.** `CreateContactRequest.send_welcome` (default false, so
  scripts behave as before) → after the contact is committed the
  orchestrator sends the filled text with Evolution `sendText` to the
  contact's number (not a quoted reply). The answer is `ContactCreated`
  (a `Contact` plus `welcome: {sent, error}`); a failed send never undoes
  the contact. `POST /admin/contacts/{phone}/welcome` sends it again and
  answers 200 with the same `welcome` even when Evolution refused (the
  attempt happened); 409 `conflict` for a blocked contact or an empty
  message, 404 for an unknown contact.
* **Never to blocked contacts, never with an empty message.** On create
  these are not attempts: nothing is sent, no event, `welcome.error` says
  why. The page disables the controls in both cases; the orchestrator
  enforces it anyway (a page without JavaScript keeps the box ticked).
* **Record.** Every attempt is an admin event, `welcome_sent` or
  `welcome_failed` (actor = the admin, `details.after` = phone, text as
  sent, and Evolution's reason), shown under "Últimas alterações" on
  Contatos. `contacts.welcome_sent_at` (migration 0012) is the last time
  Evolution accepted it, shown on the row; failures are only events.
* **Evolution's reason** is what `sendText` answered (`HTTP 500 {…}`) or the
  connection error. The page shows it inside `lang="en"` in a yellow
  banner: "Contato criado, mas a mensagem não foi enviada: …" on create,
  "A mensagem de boas-vindas não foi enviada: …" from the row. That page is
  rendered in answer to the POST (not a redirect), because the reason
  cannot travel in `?feito=`.
* **Contacts page.** The add form's box is ticked for "Permitido", unticked
  for "Desconhecido", unticked and disabled for "Bloqueado" (`js/admin.js`).
  Each row has a "Boas-vindas" column: when last sent and "Enviar
  boas-vindas", which asks to confirm. `ContactsResponse.welcome_message_set`
  tells the page whether a message exists, so the Contacts page never asks
  Evolution for the Settings status block.

## 29. Render options: vertical videos and no audio (LIVESTACK-50, 2026-11-07)

A video filmed upright rendered as a 608×1080 strip with the 1920-wide
overlay cut off, and some clips had to go out without their sound (wind,
shouting, music). Brief "11 — Render options: vertical videos and no
audio". Contract 2.6.0, installer 0.4.0.

* **Orientation from the probe already sent.** The first holder's
  media-info report (§22) has the first video stream's size and its
  rotation note (display matrix side data, else the old `rotate` tag).
  The orchestrator stores the size *after* the note
  (`Job.display_width/height`, migration 0013) and `Job.vertical` (after
  the reviewer's "Girar" too); `JobSummary.vertical` marks the queue row.
  Jobs probed before are read once at the next start
  (`first_start.backfill_display_size`), with no bot reply. No worker
  change was needed for this part.
* **Every clip is 1920×1080.** `shared/framing.py` decides from the
  picture after both turns (the file's note, which ffmpeg obeys inside the
  filter graph, then "Girar"). **16:9** = what `scale=-2:1080` makes exactly
  1920 wide (1920×1080, 1280×720, 3840×2160; not 1920×1088 or 854×480):
  rendered exactly as before, byte-identical command, so horizontal clips
  and the golden tests do not change. **Anything else** (upright phone,
  4:3, ultra-wide) is fitted whole at full height or full width and the
  rest of the frame is filled per "Enquadramento":
  * `blurred` ("desfocado", default): the same video covering a 480×270
    canvas, boxblur 12:2, a 45 % black box over it (`drawbox`, any bit
    depth), scaled up to 1920×1080, the fitted video centred on it;
  * `black_bars` ("barras pretas"): `pad` with black;
  * `crop` ("cortar"): a 16:9 band of the video fills the frame: a
    full-width band for a picture taller than 16:9, a full-height one for
    a wider picture; `crop_position` 0…1 places it (0 top/left, 0.5
    middle, the default, 1 bottom/right). The job page draws the band over
    the player.
  The overlay is drawn on top as always, always 1920 wide; HDR is still
  tone-mapped last, on the 1080p picture (the blurred composite keeps 10
  bits until then, `overlay=…:format=auto`). Sizes and offsets are worked
  out in Python and written into the graph as integers, rounded half up
  like ffmpeg and JavaScript.
* **"Girar"** (0/90/180/270 clockwise, `transpose`/flips) runs before
  everything else, for files whose note is wrong. A sideways phone that
  says "upright" and is turned 90° is 16:9 again: only the turn is added
  to the old graph. The job page's player turns with it (CSS), and the
  orientation line and the framing choices follow the field before
  saving; the browser's own player controls are hidden while turned (they
  would turn too), the keyboard and the cut bar still work.
* **"Sem áudio"**: the render takes the path a raw without sound already
  took (`-an`, no loudnorm): the clip has no audio track. The job page
  mutes the proxy while it is ticked.
* **The bot asks for horizontal.** The job's *first* probe report showing
  a vertical picture makes the bot quote that video once with
  `AdminSettings.vertical_video_message` (default "📱 Vídeo na vertical. Da
  próxima vez, grave na horizontal, por favor."; empty = off; trimmed,
  `\n` line ends, 500 characters). A re-rendered proxy or a restart finds
  the report already stored and stays silent; a refused send is the event
  `vertical_reply_failed` and is not retried. The ✅ reaction stays: the
  video is fine and is used. Sent after the worker's PUT is answered.
* **Render inputs.** `rotation`, `framing`, `crop_position` and
  `no_audio` are render inputs (§25; `RenderInputField` `rotation`,
  `framing`, `audio`). Framing and the band are recorded *as they show*:
  none on a 16:9 picture (so "barras pretas" on a landscape clip never
  marks it out of date), the band only for "cortar", compared within half
  a percent. Inputs recorded before this read as no turn and sound kept.
  A vertical clip rendered before 0.4.0 (the narrow strip) therefore shows
  as out of date with "enquadramento: nenhum (16:9) → desfocado": true,
  and a reprocess fixes it.
* **Render features: which workers may render.** A 0.3.0 worker ignores
  task fields it does not know and would render the strip, with sound. So:
  a worker version declares the render features it can do
  (`WorkerCapabilities.render_features` at enrollment, stored in
  `capabilities_json`; `HeartbeatRequest.render_features` in every beat
  replaces it; left out = none); each process task lists
  `required_render_features`; the orchestrator offers (and lets claim) a
  render only to a holder that declared them all
  (`orchestrator/domain/render_features.py`). Today: `framing` (a turn, or
  a picture that is not 16:9) and `no_audio` ("Sem áudio" on a raw with
  sound). A job that needs nothing new goes to any worker, as before.
  While holders are online but none can render it, the job's waiting
  reason says so ("Esperando um PC … Baja Worker 0.4.0 ou mais novo").
  Feature names travel as plain strings, so a newer worker may declare
  one an older orchestrator ignores. **To add one** (LIVESTACK-47 added
  `pass_result`, §32): add it to `RenderFeature` and to the worker's
  `worker/render_features.py`, say in `required_render_features()` when a
  job needs it, bump the installer. Frota shows what each worker declares.
* **Deployment order: the VPS first, then the workers.** The orchestrator
  receives with `extra="forbid"` (§14), so an orchestrator older than
  2.6.0 answers 400 to a heartbeat carrying `render_features`. A 0.4.0
  worker that gets that 400 (naming the field) sends the beat again
  without the key and leaves it out for 5 minutes, then tries again;
  nothing is lost (its leases are renewed by the resent beat). Its
  render-inputs report with the new fields is also refused by an old
  orchestrator; the worker logs it and delivers anyway (§25), and the
  version keeps the claim snapshot. The review UI is deployed with the
  orchestrator (it sends the new review fields).
* **Not built:** stabilisation, zoom/pan inside a horizontal video, per-prova
  defaults for these options. A picture's pixel aspect (SAR) is not
  considered: sizes are in stored pixels, as `scale=-2:1080` did. The
  quote of the vertical reply carries the phone JID as `remoteJid` (the
  job never stored an `@lid` sender's original one); WhatsApp matches
  quotes by message id.

## 30. Reviewer context: received time and the sender's messages (LIVESTACK-49, 2026-11-07)

Filmmakers write what the reviewer needs next to the video ("carro 42,
segunda passagem", a reply "errei, é a 3"), and the bot ignored every
text; the job page showed when a video was filmed but not when it
arrived, which is how people refer to a file (brief "10 — Reviewer
context: received time and the sender's messages"). Part of contract
2.6.0, with LIVESTACK-50 (§29); neither was deployed before both merged.

* **Received time.** The job page header shows, side by side, "Gravado …"
  (with its source, as in §27), "Recebido …" (`IntakeSource.received_at`,
  the webhook's arrival) and "Enviado por …". The queue row and the "Outros
  vídeos" panel say "recebido 14:05" in the recording time's short format
  (`JobSummary.received_at`). In the queue it replaces the relative "há 5
  min" arrival time.
* **What is kept.** Every private message that is not a video, from a
  contact whose videos would be accepted (`contacts.messages_are_kept`: not
  blocked, and allowed when in allowlist mode), except the bot's own:
  text, captions of images and documents, and only the kind for the rest
  (audio, image without caption, sticker, location, contact card,
  "other"). Nothing is downloaded and nothing is answered. Reactions, poll
  votes and WhatsApp bookkeeping (`messageContextInfo`, sender keys) are
  not kept. Table `sender_messages` (migration 0014): WhatsApp id, sender
  JID (the phone JID, also for `@lid` senders, like jobs), received and sent
  time, kind, text (at most 4000 characters), the quoted id. A video's
  caption was **not** kept before (the brief assumed it was); it is now
  `jobs.caption` / `IntakeSource.caption`, kept with the job and not swept.
* **Evolution 2.3.7 shapes**, read from its source
  (`whatsapp.baileys.service.ts`), not yet captured on the VPS:
  `prepareMessage` rewrites an `extendedTextMessage` into `conversation`
  and moves its `contextInfo` up to `data.contextInfo`, so a reply's quoted
  id is `data.contextInfo.stanzaId`. Edits and deletions never arrive as
  `messages.upsert`: any message with a `protocolMessage` is sent as event
  `messages.edited` whose `data` is the protocolMessage (`key.id` = the
  changed message; type 14 / `MESSAGE_EDIT` with `editedMessage`, or 0 /
  `REVOKE`), and a deletion also as `messages.delete` (the key plus
  `status: DELETED`, only when Evolution finds the message in its own
  store). Both are read; the type as a number or a name. The webhook
  therefore subscribes to `MESSAGES_EDITED` and `MESSAGES_DELETE` too
  (`infra/vps/stack_ctl.py`); `up.sh` resets a webhook set without them.
* **Edits and deletions** are matched by message id only (the edited event
  says nothing about who sent it, and WhatsApp lets people change only
  their own messages). An edit replaces the text and sets `edited`; a
  deletion drops the text (not only hides it) and sets `deleted`; a later
  edit does not bring it back. Edits of a video's caption are not applied.
* **Which video a message belongs to** (`domain/sender_messages.py`), per
  sender, by the webhook's arrival time: replies quoting this video,
  whenever sent; "after" = after this video and before the sender's next;
  "before" = after the previous video and before this one (for the first
  video, everything earlier still kept). A reply quoting another of the
  sender's videos is listed only there. Every job counts as a boundary
  whatever its state (a discarded video was still sent). A message at the
  same instant as a video counts as after it. So a message between two
  videos is listed under both, as "after" of one and "before" of the other.
* **Contract.** A separate endpoint, `GET /jobs/{id}/sender-messages`
  (reviewer session only; workers can read the job but never people's
  messages), answers the items with their role in display order: caption,
  replies, after, before. `JobSummary.sender_message_count` (queue and
  car-videos only) counts every item the section lists, "before" included,
  and so does the section title; "Antes deste vídeo (n)" has its own count.
  `IntakeResponse.message_stored` says a message was kept or changed
  (`ignored` stays true: no job came of it).
* **Job page.** "Mensagens de Maria (3)" is a `<details>`, closed unless one
  of them is a reply to this video; replies are marked "resposta a este
  vídeo", the caption "legenda do vídeo", media "(áudio)", "(imagem)", edits
  "editada", deletions "apagada" (still listed, without text); "Antes deste
  vídeo" is folded inside. The queue row gets "💬 3". If the messages call
  fails, the page says so and works.
* **Retention.** `AdminSettings.sender_messages_keep_days` (Configurações,
  default 14, 1–365 whole days); the background loop deletes older messages
  hourly (`sweepers.delete_old_sender_messages_once`). Group chats stay
  ignored (§19).
* **Deployment.** Orchestrator and review UI only, no worker change (they
  ignore the new answer fields, §14). Run `up.sh` after deploying, so the
  Evolution webhook gets the two new events; until then texts and replies
  are kept but edits and deletions are not seen.

## 31. Leftovers from the 0.3.0 test (LIVESTACK-46, 2026-11-07)

* **Worker page, "Detalhes".** Only Portuguese rows; the status board's
  internal notes ("working folder", "last heartbeat", "accepting new raws",
  "orchestrator") are no longer dumped into the table. The working folder
  is a row of its own, "Pasta de trabalho".
* **"Último erro" says when, and whether it is over.** The board keeps the
  error's time and, after the next answered heartbeat, when it was
  resolved: "HTTP 502 (há 5 min; resolvido)". A start failure is recorded
  there too (it used to go to an English note while "Último erro" said "—").
* **Unknown values from a newer orchestrator.** New *fields* were already
  ignored (§14). New *values* in the fields workers act on (lease status,
  role in the heartbeat answer, job state in state-change answers) are now
  read as plain strings and left alone. Every answer a worker reads goes
  through `read_answer`: an answer it still cannot read is an
  `UnreadableAnswerError` (an `ApiError`), handled by the existing "call
  refused" paths instead of crashing a task. Contract 2.6.1.
* **Installer CI ffmpeg.** The Linux job downloads a pinned static ffmpeg
  build checked against its SHA-256 and cached, instead of `apt-get
  install ffmpeg`, which once hung for 24 minutes on Ubuntu's mirrors.
* **Backups use the orchestrator's SQLite** (2026-11-07). The first manual
  run of the nightly backup failed its integrity check: Ubuntu 24.04's
  SQLite 3.45.1 reported "NULL value in jobs.crop_position" on a DB that
  the orchestrator's 3.46.1 calls intact (`PRAGMA integrity_check` = ok).
  `backup.sh` and the restore steps now run `sqlite_backup.py` through
  `infra/vps/sqlite_in_orchestrator.sh`, in a throwaway container from the
  orchestrator container's exact image, as uid 10001, with no network.

## 32. Official pass results in the overlay (LIVESTACK-47, 2026-11-07)

The audience wants the result of the passagem as the judges recorded it
(brief "09 — Official pass results and a running clock in the overlay",
part A; part B, the running clock, is LIVESTACK-48). Contract 2.7.0,
installer 0.5.0.

* **The data** (checked against the real 2026 Manobrabilidade in
  `tests/fixtures/results_api/`). `resultado.php?evt=26BR&id=26BR_MAN&display=1`
  answers `columns` plus `rows[].cells[]`, cells in column order (not one
  object per car). A prova with several runs has `list` cells, one value
  per run in run order; raw values are a number only when the text is
  exactly one, so `"66 (4 )"` is text (the icons are gone) and the time is
  read from its leading number (comma or dot). The penalties are only in
  `display`: lines split on `<br />`, each `count<img class='kind'>`,
  struck-through text dropped. The display has a line either for every
  slot (a `---` line for a run not done, 2024) or only for the slots with
  a value (2026: `raw` keeps `null` for an empty slot, `display` skips
  it); both are paired (2026-12-03: pairing only the first way dropped
  every penalty on the 2026 SU pages). A line is used only when its own
  number is the run's number; otherwise, or when neither shape fits, no
  penalties are shown rather than another run's.
  Dashes of any length (`"-"`, `"---"`, as in the 2024 Sudeste
  Manobrabilidade), empty, `"SPOILERS"`, `"?"` and any other text are "no
  result" and never reach the overlay.
* **Configuration**: one JSON text on Configurações, stored as typed
  (`app_settings` key `pass_results_config`), checked on every save
  (`orchestrator/domain/pass_results_config.py`): a bad one answers 422 with
  `details.path` ("provas.MAN.result.decimals") and a `problem` code the
  review UI writes in pt-BR, and the old one stays. Unknown keys are errors
  (a typo must not be ignored silently); keys starting with `_` are
  comments, since JSON has none. Empty = off. Example:

  ```jsonc
  {
    "_comment": "Nacional 2026",                // "_" keys: ignored anywhere
    "penalties": {                              // icon class → its names
      "cone": {"one": "cone", "other": "cones"},
      "gate": {"one": "saída de pista", "other": "saídas de pista"}
    },
    "provas": {
      "MAN": {                                  // the results API's prova id
        "resultado": "MAN",                     // table "<event>_MAN"; default: the key
        "runs": "list_columns",                 // or "rows": one row per run
        "show_by_default": true,                // the job's toggle until a reviewer sets it; default true
        "result": {
          "column": "Tempo",                    // required
          "unit": "s",                          // default "" (no unit)
          "decimals": 0,                        // 0–3, default 0
          "penalties": true,                    // read the icons; default false
          "corrected_column": "Tempo Corrigido" // optional; shown after "→" when it differs
        },
        "clock": {"column": "Tempo", "decimals": 1}  // LIVESTACK-48; validated now
      },
      "SUS": {                                  // Suspensão: "37,81 s · 8 obstáculos"
        "result": {
          "column": "Tempo[s]",
          "unit": "s",
          "decimals": 2,
          "extra": [                            // optional, up to 4: "· <value> <unit>" each, in order
            {"column": "Obstáculos", "unit": "obstáculos"}  // unit default "", decimals default 0
          ],
          "seconds_before_end": 3               // LIVESTACK-75, optional (§45): only the clip's last 3 s;
                                                // or "from_mark": true; never with a clock
        }
      }
    }
  }
  ```

  A prova needs `result` or `clock`. Ids are 1–3 letters/digits. An icon
  class without a name is shown by its class name ("1 flag") and logged.
  A job's prova is matched by its results API id (`Prova.external_id`, from
  the sync): a manual prova never gets a result line.
* **The text**, from one function (`orchestrator/domain/pass_text.py`) for
  the render task, the job page, "Testar" and the mismatch check: the time
  with its unit, then `·` and the penalties ("8 cones, 2 saídas de pista"),
  then `→` and the corrected value when it differs *as shown* (after
  rounding to the configured decimals). pt-BR numbers: decimal comma,
  half-up rounding, no thousands separator (a time is never read as
  "1.234"). A missing corrected value leaves just the time. Then each
  `extra` column's value for the same run, `· <value> <unit>`, with its own
  decimals (Suspensão's obstacles, from the 2024 Sudeste table); an extra
  with no value for the run is left out. The unit is fixed text, or
  (§33) names by count like a penalty's.
* **Fetching** (`domain/pass_results_fetch.py`, background every 10 s):
  tables of configured provas that have jobs in `awaiting_review`,
  `ready`, `claimed`, `uploaded`, `delivered` or `done`, however long ago
  they were delivered, so a correction made the next morning still flags
  the clip. Each is asked every 30 s, or after its `Cache-Control: max-age`
  when longer. **Until the event is finished**: the API says so by caching
  300 s instead of 5 (so the question needs no `evento.php` call; any
  max-age of 60 s or more counts). After the first answer that says it,
  one last fetch 300 s later (a fresh answer, for corrections made at the
  close), then that table is no longer fetched
  (`pass_result_tables.finished_answers` reaches 2; the Settings page says
  "parada: o evento terminou…"). A failed fetch does not count as the last
  one. An answer saying the event runs again resets it; only "Testar" can
  still see one, so reopening an event means clicking "Testar". "Testar" fetches
  at once, reusing an answer from the last 5 s. Table `pass_result_tables`
  (migration 0015) keeps the last good answer and, per table, the last
  attempt, its error, and `failing_since`; a failure never removes the good
  answer, so texts keep coming from it (marked stale) and nothing on air is
  blanked. The Settings page shows that status per configured prova.
* **The job page**: "Mostrar resultado da passagem" next to the passagem
  toggle, only when the prova is configured. `jobs.show_pass_result` is NULL
  until a reviewer sets it, and NULL follows the prova's `show_by_default`
  (`Job.pass_result.show` is the value in force). Under it, the text that
  will be burned in, or why there is none (`PassResultProblem`), and
  "inacessível desde …" when the last fetch failed.
* **The worker** draws `ProcessTask.pass_result_text` as a third pill
  **below** the role pill (its top 3 px under y 940): the name and role
  pills stay exactly where they were, so a clip looks the same with or
  without a result and the existing golden images did not change. Board
  row tokens (`--board-row-height` 40 px, `--size-board` 30 px,
  `--tracking-row`), capitals, the "·" muted like the role pill's. The
  vendored Bebas Neue has **no "→"**: the worker draws the arrow as a
  shape (0.6 em long, centred on the capitals), and a cut text never ends
  on it. Golden images: clean run, cones only, cones and gates, a long
  line that shrinks (`tests/worker/golden/overlay-result-*.png`).
* **Render feature `pass_result`** (in the §29 mechanism; no separate
  gating): a task needs it when it carries a text. A 0.4.0 worker would
  ignore the field and render without the pill, so it is not offered that
  render; the job says "Esperando um PC … 0.5.0" when that is the only
  thing missing. A job without a result (none yet, toggle off, prova not
  configured) needs nothing new and goes to any worker.
* **Results that arrive or change later** (§25): `pass_result_text` is a
  render input. "Now" is the text from the latest fetch, when shown, so a
  result published or corrected after the render, the toggle changed, or
  the prova taken out of the configuration flags the clip ("no longer
  matches", `?outdated=true`) with a sentence saying the result was
  published or changed. A failed fetch never flags anything. Reprocessing
  stays the reviewer's decision.
* **Deployment order: the VPS first, then the workers.** A 0.5.0 worker
  always sends `pass_result_text` (null or not) in its render-inputs
  report, which an orchestrator before 2.7.0 refuses (`extra="forbid"`);
  the worker logs it and delivers, and the version keeps the claim
  snapshot. Heartbeats are fine either way (feature names are plain
  strings). The review UI goes with the orchestrator.
* **Not built / not checked without a real event**: the "rows" mode (run n
  = the car's n-th row) is built as the brief says but no real table of
  that kind was seen, and the API documents rows **in position order**, so
  the n-th row may not be the n-th run; times written as "1:05,3" would be
  "not a number" (none seen); a correction made after the event's last
  fetch is not seen (the event is over by then); how the API writes a
  "---" run in `raw` was not seen (the 24SE snapshots are of the old pages;
  `"---"`, `"-"` and null all mean no result).

## 33. The running clock in the overlay (LIVESTACK-48, 2026-11-07)

For timed provas the audience wants a clock over the video that stops on
the official time (brief "09", part B, on top of §32). Contract 2.8.0,
installer 0.6.0.

* **The largada** is a mark on the job page like the cuts ("Marcar", the
  `l` key, `-`/`=` nudge it by a frame, a line on the cut bar, "Limpar"),
  stored on the job in raw-video seconds (`jobs.largada_s`, migration
  0016). Only provas whose configuration has a `clock` block offer it.
  The browser writes it rounded **down** to the millisecond, so the frame
  the reviewer marked is at or after it and shows 0. `ReviewUpdate` keeps
  "left out = keep"; `clear_largada: true` removes the mark. A largada
  past the end of the video is refused (422).
* **"Mostrar cronômetro"** (`jobs.show_clock`, NULL = the prova's
  `show_by_default`, like the result toggle): João asked for a toggle for
  the clock next to the result's. Off = no clock in the clip.
* **The official time** is the `clock.column` value of the run, the raw
  time, not the corrected one, read by the same table lookup as the result
  line (`pass_text.run_value`), from the same fetched tables. It becomes
  whole **clock units** once, on the orchestrator, **rounded half up**
  like the result line's number (`shared.pass_clock.official_units`:
  31.79 s with 1 decimal = 318). Until 2026-12-05 it was rounded down, and
  a clip showed "31,7 s" on the clock over "31,8 s" in the result line;
  the two must always agree (`tests/orchestrator/
  test_clock_matches_result_line.py`). The running count is still rounded
  down, so a time that rounds up stops up to half a unit after the
  official instant. No
  official time = no clock (the job page says why, with the result line's
  sentences); a negative value is "not a number".
* **The rule** (`shared/pass_clock.py`; `review_ui/static/js/pass_clock.js`):
  at raw time *t*, elapsed = µs(*t*) − µs(largada), each rounded half up
  to whole microseconds; before the largada nothing; else
  `min(⌊elapsed · 10^decimals / 10⁶⌋, official_units)`, written with a
  decimal comma and no leading zeros ("0,0", "9,9", "10,0", "66,0").
  Counting in whole µs and whole units avoids float traps (1.0 − 0.9 is
  0.0999… in floating point). `tests/fixtures/pass_clock/vectors.json` is
  read by the Python and the JavaScript tests; ffmpeg's expression is
  checked frame by frame against the Python rule.
* **Burning it in.** The pills stay one still PNG; the clock is two more
  steps, both switched on from the largada (timeline `enable`): its pill,
  a small PNG drawn by Pillow like the others (worker/overlay_clock.py),
  and the digits by ffmpeg's `drawtext` with the vendored Bebas Neue and
  the pills' text colour, right-aligned in the pill on the pills' baseline
  (`y_align=baseline`), its text an expression of the frame's own `t`
  (`%{eif:…}`; raw time = cut-in + *t*, the render seeks to the cut-in).
  So every output frame, VFR included, shows its own value; the clock
  freezes by `min()`, the same text at the same place. The pill sits on
  the result pill's row, one `--row-gap` to its right (alone at the left
  edge without a result), board-row sized, as wide as the official time
  (Bebas Neue's digits all have the same advance, so "9,9" then "10,0"
  never shifts). With a clock, the result pill has that much less room.
  **Why drawtext**: the first version showed Pillow-drawn digit strips
  moved per frame by `overlay` expressions over a cut-out region; it was
  just as exact but made a 20 s 4K HEVC render ~25 % slower with ffmpeg
  6.1 (six extra filters). drawtext costs nothing measurable (5.2–5.6 s
  with or without the clock on that render). Its digits lack the 0.02 em
  tracking Pillow adds; side by side they are otherwise the same.
  Option values are quoted and `:` and `\` escaped (a Windows font path
  "C:/…"); a font path with a `'` is refused. The worker's BtbN gpl build
  has libfreetype.
* **Render feature `clock`** (§29 mechanism): a task needs it when it
  carries `ProcessTask.pass_clock`. A 0.5.0 worker is not offered it; the
  job says "Esperando um PC … 0.6.0". The waiting reason names the newest
  feature a holder lacks when leaving it out is enough
  (`render_features.NEWER_FEATURE_REASONS`).
* **Render inputs** (§25): `RenderInputs.pass_clock` (largada within
  0.5 ms, official units, decimals). The official time arriving or being
  corrected, the largada moved, or the toggle changed flags a delivered
  clip ("O cronômetro agora entraria no clipe…"). Never reprocessed
  automatically.
* **Preview on the job page.** "Pré-visualizar overlay" (any job with a
  proxy) draws the lower third over the proxy in HTML/CSS with the
  worker's own `tokens.css` and font: the review UI has byte-for-byte
  copies (`tools/refresh_overlay_theme.py` writes both; a test compares
  them) and serves `tokens.css` with its `:root` rule scoped to
  `.overlay-preview`, because `--radius` and `--text` mean something else
  in `app.css`. Texts come from the server (`Job.clip_team_name`,
  `clip_school_name`, the result line, the official units); the form's
  fields are read live, so unsaved toggles, passagem, largada and cuts
  show. The clock runs from the video's `currentTime` on every animation
  frame; outside the cut nothing is drawn. A quick check: names are the
  saved ones, and the browser shrinks long lines differently.
* **`extra` units by count** (João): an `extra` item's `unit` may be
  `{"one": …, "other": …}`; "one" when the number *as shown* is exactly 1
  ("1 obstáculo", "1,0 obstáculo"; 0 and 1,5 take "other", like the
  penalties). Fixed text still works.
* **"Testar"** also says where the clock stops ("Cronômetro para em
  66,0 s") or why it would not run; a prova with only a `clock` block can
  be tested.
* **Deployment order: the VPS first, then the workers.** A 0.6.0 worker
  always sends `pass_clock` (null or not) in its render-inputs report,
  which an orchestrator before 2.8.0 refuses; it logs that and delivers,
  and the version keeps the claim snapshot. The review UI goes with the
  orchestrator.
* **Not checked without a real event**: the largada on real phone footage
  (proxy CFR 30 fps vs a VFR raw: the mark is a proxy time, the rule is
  applied to raw frame times, so a frame may differ by up to one proxy
  frame from what the reviewer saw when the raw's frames fall between the
  proxy's); drawtext on the worker's ffmpeg 9.0 (tested with 6.1:
  `y_align`, `%{eif}` padding and the escaping are the same there, per its
  documentation); the render-time cost on a worker PC (measured here on a
  32-thread machine).
## 34. Review fixes from the 2026-11-07 test (LIVESTACK-51, 2026-11-07)

Two reviewers reviewed real videos together on 2026-11-07 (comments
on LIVEBAJA-18; brief "12 — Review fixes from the 2026-11-07 test").
Contract 2.9.0; orchestrator and review UI only, no worker change (workers
ignore the new answer fields, §14). Migrations 0017 and 0018.

* **Two reviewers on one video: presence, never a lock.** The job page
  says it is open (`PUT /jobs/{id}/presence`) when it is rendered and
  every 20 s, and `DELETE`s it on `pagehide` (a `keepalive` request). The
  orchestrator keeps it in memory (`domain/presence.py`; a restart forgets
  it until the next pings) and drops a reviewer after 45 s without a ping,
  so a closed laptop frees the video by itself. Reviewers are the signed-in
  usernames (§21); the same user in two tabs is one entry; "desde" is the
  first ping. Opening a job someone else is on shows "Pedro está
  revisando este vídeo (desde 14:02)." with **Revisar mesmo assim**, and
  the form is `inert` (fields, action buttons, Ctrl+S and the mark keys)
  until it is chosen; playing and seeking still work. If the other
  reviewer leaves or expires, the next answer frees the form without a
  click. Once working, a reviewer who is joined by someone else gets a
  quiet note, not a banner. The queue lists `JobSummary.reviewing` as
  "👤 Pedro", leaving out the signed-in user. There is no "next
  video" action in the queue (only ↑↓/j k and Enter), so nothing to skip.
  The version check (§22) still stops a second save that would overwrite.
  A tab left in the background more than a few minutes may drop off
  (browsers slow its timers); it pings again as soon as it is shown.
* **The default prova bug was the 9th digit** (checked on a copy of the
  production DB): the admin typed a filmmaker's number with the mobile 9th
  digit and gave it a default prova; WhatsApp's JID for that older number
  has no 9th digit, so intake recorded the four videos under a second,
  `unknown` contact with no default prova. The default had been set before the
  videos and the prova was active. A second contact had been typed without
  the country code. **One form per phone** (`domain/phones.py`): a
  Brazilian mobile is 55 + DDD + 9 + 8 digits (a 12-digit 55 number whose
  8-digit part starts with 6–9 gets the 9; landlines, 2–5, are left
  alone); a number *typed* as DDD + 8 or 9 digits (DDD without 0; 11
  digits starting with 9 after the DDD, or 10 digits starting with 2–9)
  gets 55. Used by intake (`record_sender`), the admin's create/edit/
  welcome (a `{phone}` in the path may be written any way), the queue's
  sender and the duplicates' names. Jobs and messages keep their JID as it
  came and are matched through the same rule. Migration 0018 rewrites
  every contact in that form and merges the rows that are one phone: the
  admin-edited fields (status, name, default prova, notes) come from the
  row with a status other than `unknown`, then the most recently changed,
  each empty field filled from the other row; push name from the row that
  wrote last; first seen earliest, last seen and the reply times latest.
  Each merge is an admin event `contact_merged` (Contatos, "Últimas
  alterações"). The number shown is that one form, which is how the admin
  types it today. The welcome message is still sent to the contact's
  number in that form (as before); whether Evolution delivers to an older
  number written with the 9 was not tested.
* **A default set later** can be applied to the sender's videos still
  waiting for review (received, proxy_ready, awaiting_review) with no prova
  (`UpdateContactRequest.apply_default_prova_to_waiting`, `domain/
  waiting_prova.py`); each contact says how many (`Contact.
  waiting_without_prova`). A prova a reviewer chose, and reviewed videos,
  are never touched. Saving a row whose sender has such videos and a
  default prova chosen asks "Aplicar Enduro aos 3 vídeos deste contato que
  ainda não têm prova?" (every save while there are any, not only when the
  prova changed, so a default set before this fix can be applied too);
  without JavaScript nothing is applied. It is not a reviewer change: the
  job's version stays, and each job logs `default_prova_applied`. The hint
  under the field says a contact without a default prova (a "coringa")
  leaves the prova empty.
* **Duplicate videos, by content** (`domain/duplicates.py`). A new job
  whose raw SHA-256 matches an earlier job that is not discarded is a
  duplicate. For WhatsApp that SHA-256 is the message's `fileSha256`, which
  the download already verifies (§15), so the check runs once, at job
  creation, in the same transaction (two copies arriving together make one
  original); test uploads compare the SHA-256 computed while storing. The
  VPS still downloads the copy (restore needs the raw); it is created and
  at once moved `received → discarded` by `system` with
  "duplicate of job <id>", `duplicate_of` set, `discarded_from: received`
  and the usual grace period, so **Restaurar** works like any discard (back
  to `received`, then workers download it; the link stays). The state
  machine gained `received ↔ discarded` for this; reviewers still discard
  only from `DISCARDABLE_STATES`. Workers are never offered a discarded
  job. The bot puts ⚠️ on the copy (never ✅) and quotes it once with
  `AdminSettings.duplicate_video_message` (Configurações; default "⚠️ Este
  vídeo já tinha sido recebido (às {hora}). Não precisa reenviar.";
  `{hora}` = when the first copy arrived, São Paulo, with "dd/mm" when not
  the same day; empty = no text, the ⚠️ stays). The first job lists its
  copies (`Job.duplicates`: "Também recebido de: Maria, 14:40"); the copy
  links back; the queue marks "duplicado". A copy of a discarded video is
  a new video. **Not detected:** a copy with different bytes (re-encoded,
  e.g. recompressed by WhatsApp or trimmed); comparing pictures is out of
  scope. Old jobs are not checked after the fact.
* **Turning the video keeps the controls usable.** The job page has its own
  control bar under the picture, outside the stage that "Girar" turns:
  play/pause, one frame back/forward, the time, the cut bar as a drag
  scrubber, the total time. The browser's own controls show only unturned
  (as before). The turn and the "cortar" band are pure functions
  (`playerLayout`, `cropBandBox` in `js/render_options.js`), tested in Node
  for 0°, 90°, 180° and 270°; the band is drawn in the stage, so it is
  never turned either.
* **Queue filter "Enviado por"**: the senders with videos in the current
  view, by the contact's name, else the WhatsApp name, else the number
  (`JobSummary.sender_phone`, `sender_display_name`, filled by
  `GET /review/queue`), combinable with the other filters, `?sender=` in
  the URL and the auto-refresh.

## 35. CI runs the real-ffmpeg tests on the workers' ffmpeg (2026-11-08)

* CI installs the same pinned ffmpeg 9.0 build the workers ship (BtbN,
  static linux64 twin of `installer/vendor.lock`), through the shared
  action `.github/actions/pinned-ffmpeg`, also used by the installer's
  Linux smoke build. The frame-exact clock tests (§33), the framings
  (§29) and HDR tone-mapping now run on every push instead of being
  skipped.
* Running them on 9.0 found one test-only problem: the synthetic HDR test
  clip lost its colour labels (9.0 no longer writes `-color_trc` /
  `-color_primaries` given only as output options), so it was not
  recognised as HDR. The clip maker now sets them with `setparams`. The
  workers' own renders were not affected: their outputs come out labelled
  BT.709 as before.
* **Overlay preview follows the form** (2026-11-08). The preview drew the
  names and texts the job page was opened with, so a car typed (or saved
  without a reload) showed no number or team. The name pill now follows
  the typed car with the team the form looks up (a `team-looked-up` event
  from `review_form.js`), and after a save without a reload the page
  fetches the preview's server texts again
  (`GET /review/api/jobs/{id}/overlay-preview`).

## 36. Clock polish (LIVESTACK-53, 2026-11-08)

From João's first use of the clock (brief "14 — Clock polish: live
blocks, result after the stop, bigger clock top right"). Contract 2.10.0,
installer 0.7.0.

* **The blocks follow the form.** `GET /jobs/{id}/pass-preview` (reviewer
  session; `domain/pass_preview.py`) runs the very functions behind
  `Job.pass_result` and `Job.pass_clock` on the saved job with the asked
  prova, car and passagem put in; nothing is stored. A value left out is
  the saved one, as in `PATCH …/review` (so "choose a prova" keeps the
  saved prova, as a save would). The toggles and the largada are the saved
  ones: the page reads its own fields for those. The first video of a
  prova that has no other job finds its table never fetched (the
  background loop only fetches tables of provas with saved jobs), so the
  preview fetches it then, as "Testar" does
  (`pass_results_fetch.fetch_if_never_fetched`): with a 3 s timeout, not
  again within 30 s of the table's last try by anyone (the row's
  `attempt_at`), one preview at a time per table (a lock: a second one
  waits and finds the answer, or the failed try). A failure leaves
  "ainda não buscado", as before. A table with an answer is never fetched
  by a preview; the loop keeps it fresh. The review UI relays it as
  `GET /review/api/jobs/{id}/pass-blocks`, rendering the same templates;
  `js/pass_blocks.js` asks 300 ms after prova, car or passagem change and
  after a save, and swaps the blocks in two fixed slots. Fields the
  reviewer changed on the page (a box, a largada typed or marked) keep
  their values; the others take the server's (a new prova's default). A
  block that goes away is detached and kept: its fields are no longer in
  the form, so not sent (as for any prova without a clock), and they come
  back with the next prova that has one. `js/player.js` now looks the
  largada field up when used and listens on the form, so "Marcar", `l`,
  the nudges and the cut-bar line work as soon as the block arrives. On a
  failed request the blocks stay as they were.
* **With a clock, the result appears when it stops.** The freeze is a
  whole number of microseconds after the largada (`official_units ×
  10^(6 − decimals)`), so "is the result shown" is elapsed µs ≥ that,
  true exactly from the frame whose clock shows the official time
  (`shared.pass_clock.result_shown`, `js resultShownAt`; vectors gain
  `result_shown` on every case plus `late_cases`). In the render the
  result pill, only when the clip has a clock, is its own small PNG with
  even edges, laid on by an `overlay` enabled with that comparison; the
  still PNG then has only the name and role pills. Without a clock nothing
  changed (same command, same golden images). **The late warning** shows
  when both a clock and a result line are going into the clip and the cut
  ends at or before the freeze (the clip has no frame at its cut-out); it
  is decided live in the page (`js/clock_late.js`) and never blocks.
* **The clock's size**: 80 px digits (João's choice after the proposals
  of 56 and 48 px; 2.67 × the pills' 30 px). The pill is the theme's
  on-air clock (`--size-time` 56 px in a `--strip-height` 72 px pill,
  padded `--space-5`, corners `--radius`) grown by 80/56, to whole
  pixels: 103 px tall, padded 29, corners 11, so the digits keep the
  same air above and below. Changing it is `clock_size(…)` in
  `worker/overlay_clock.py` and `--clock-size` in the preview's CSS.
* **The unit**: `clock.unit` in the configuration (default `"s"`, `""` =
  none, ≤ 12 characters, validated like the other keys). Bebas Neue has
  only capitals and a second font is not wanted, so the unit is a capital
  at 65 % of the digits (`UNIT_SIZE_RATIO`, 52 px), which reads like a
  lowercase "s", in `--text-muted`, after a thin space. The result pill
  uses the same trick for its times' unit ("66 s" and, after the arrow,
  "86 s", in the text colour); the penalty and extra words ("4 CONES")
  stay full size: the worker knows the line's shape (the time first, the
  corrected time after "→") but not which other words are units. The
  vendored Bebas Neue has no U+2009, and Pillow draws the unit into the
  pill image once (it never changes), so the thin space is a
  gap of 1/6 em of the digits' size. drawtext still writes only the
  digits, right-aligned before it; the width stays fixed for the official
  time. The page's sentences say "66,0 s" with an ordinary space, like
  the result line's "66 s".
* **Top right.** Right edge as far from the frame's right as the lower
  third is from the left (`--bug-left`, 96 px), so the corners mirror;
  top at the theme's title-safe top, `--stage-safe-top` 54 px (5 %): less
  than the lower third's 140 px from the bottom and well inside
  action-safe (3.5 % = 38 px). A tighter 40 px would also be action-safe;
  54 keeps the clock on the theme's own top line (the on-air bug and
  tower start there). The result pill keeps its place under the role pill
  and has its whole row again. The overlay is always the 16:9 frame, so
  on a vertical video the clock sits over the blur or the bar, not on the
  upright picture (golden frames made by ffmpeg straight to PNG through
  the render's own picture filters, so they do not depend on an encoder).
* **Render feature `clock_top_right`** (installer 0.7.0). A render with a
  clock needs `clock` and `clock_top_right`. A render with a result line
  needs `pass_result` and `clock_top_right` too, clock or not (João's
  call after review): otherwise a 0.5.0 or 0.6.0 worker would draw that
  result in the old look (a full-size "S"), and which look a clip got
  would depend on which PC happened to hold the raw. So a worker before
  0.7.0 is offered only renders with neither a result nor a clock, which
  still go to any worker. The name stays `clock_top_right` (it is on the
  wire and in the 0.7.0 worker's list); its waiting sentence and Frota
  label speak of the new result and clock look ("novo visual do
  resultado e do cronômetro"). Two
  fixes on the way: the waiting reason names the newest feature left out
  (a 0.5.0 holder of a clock job was told 0.6.0, which would still not
  do), and the sweeper's own sentences are built from the feature list.
* **Render inputs.** The layout is not a render input (like the theme
  version). `RenderClock.unit` is: a clock recorded before 2.10.0 has none
  (null) and is not compared on it, so the new look never flags a
  delivered clip; a unit changed in the configuration after delivery does.
  On a worker, a clip left by 0.6.0 (its sidecar's clock has no unit) is
  rendered again rather than reused.
* **Deployment order: the VPS first, then the workers.** An orchestrator
  before 2.10.0 refuses a 0.7.0 worker's render-inputs report (its clock
  carries `unit`); the worker logs it and delivers, and the version keeps
  the claim snapshot. The review UI goes with the orchestrator.
  LIVESTACK-52 (clip preview and download, §37) also touches the worker.
  0.7.0 was never released, so both ship in it (João, 2026-11-08); there
  is no 0.8.0 for it.
* **Not checked without real PCs**: the render cost of the extra result
  overlay on a worker PC (one small overlay with `enable`; measured here
  only on the CI-sized test clips); drawtext at 80 px on the workers'
  ffmpeg 9.0 on Windows (CI runs 9.0 on Linux); the page's block swapping
  in a real browser (the decisions are tested in Node on stand-ins, the
  endpoint end to end; there is no browser test setup).

## 37. Watch and download the rendered clip (LIVESTACK-52, 2026-11-08)

Reviewers could not see what was rendered (orientation, cuts, overlay,
result pill, clock): the clip lived only on the worker that rendered it,
the master's archive and the studio (brief "13 — Watch and download the
rendered clip", from LIVEBAJA-18). Contract 2.11.0, installer 0.7.0 (not
bumped: 0.7.0 was never released and ships with §36), migration 0019.

* **"Ver clipe": a preview of every rendered clip.** While the Settings
  switch "Gerar prévia dos clipes" (`AdminSettings.clip_previews_enabled`,
  default on) is on, a process task carries `preview_upload_url`. The
  worker delivers the clip as always, then makes the preview from the
  kept clip with **exactly the review proxy's settings** (480p, 1.5 Mbit/s
  capped, 30 fps CFR, AAC 96k, faststart; `build_clip_preview_command`
  wraps `build_proxy_command`, no tone mapping since the clip is already
  SDR) and uploads it, chunked, to `POST /jobs/{id}/clip-preview` with
  `Clip-SHA256`. **After the delivery, outside the lease**: the clip on
  air never waits for a preview, and a direct push's ACK ends the lease
  first, so the preview step stops only for a shutdown
  (`CancelToken.shutdown_only`). A failure is logged and never fails the
  task. The process stage stays busy those seconds. With no lease, the
  orchestrator accepts a preview only from the worker that rendered that
  version (403) and only while it is the job's newest (409, checked again
  on the completing chunk).
* **One file per clip version**: `previews/<job_id>.<clip sha256>.mp4`,
  served by Caddy `/previews/*` with `forward_auth` like proxies (a
  cached copy can never be the wrong version). When a newer version's
  preview arrives, the older file is deleted. Until it arrives the page
  does **not** show the older version's preview (it would show the old
  cut as if it were on air): `Job.clip_preview` (`ClipPreview`, also
  `ManifestEntry.preview`) describes the newest version only.
* **Why there is no preview** (`ClipPreviewState`, one function,
  `domain/clip_preview_status.py`): `making` for 15 minutes after the
  version was recorded, then `missing`; `switched_off` when the switch
  was off at the claim (`jobs.preview_wanted`, set at every process
  claim); `older_worker` when the renderer did not declare `clip_preview`;
  `evicted`. Clips rendered before this have `preview_wanted` NULL and
  say `missing` (out of scope: no previews of older clips). The page
  shows the reason and points at "Baixar clipe".
* **Eviction like proxies**: only below `proxy_evict_min_free_gb` free,
  finished jobs (done, discarded) first, oldest first, after the proxies
  (their sweeper runs first; a holder can make a proxy again, nobody makes
  a preview again). Previews of versions that are no longer the newest go
  at once, except files younger than 10 minutes (an upload may have just
  been renamed into place before its row says so).
* **"Baixar clipe"**, the same pattern as "Baixar original" (§24):
  `POST /jobs/{id}/clip-download` asks for the job's **newest** version
  (asking again starts the times over and replaces a copy of an older
  version). If the outbox has exactly that clip it is hard-linked into
  `requested_clips/<job_id>.mp4` at once; otherwise `upload_clip` is
  offered, right after `upload_original`, in tiers: the master (when that
  version is archived or it keeps it), then workers keeping it (the
  renderer first), then the studio, only when nobody else can and only
  while it is not delivering (no deliver lease and no job `uploaded`; the
  studio also leaves the kind out while its deliver stage is busy). A PC
  that cannot find the clip reports scope `worker` and the next is asked.
  The worker looks in its kept clips, the archive path, then the studio
  folder under any version name of the passagem (a locked clip makes the
  studio store "-v3"), always by SHA-256. "Archived" means the current
  master; a previous master's archive is not tracked.
* **The download is served by the orchestrator, not Caddy.** Deleting
  "30 minutes after the first complete download" needs to know a
  download finished, which only the sender can tell. So Caddy passes
  `GET/HEAD /requested-clips/*` to the orchestrator
  (`flush_interval -1`), which checks the `bvp_session` cookie like
  `/auth/media`, names the file (`Content-Disposition`, the clip's own
  readable name, "suspensao-007-p2.mp4"), honours one `Range`, and
  records the first complete download when the response that carries
  the file's last byte has handed it over (a generator that is closed
  when the browser leaves never gets there). A resumed download whose
  last range reaches the end counts; a range that stops early does not.
  Caveat: "handed over" is to Caddy's buffers, so a browser that drops
  the last few hundred kilobytes can be counted as complete; the 30
  minutes exist for exactly that retry. Clips are tens of MB, so an app
  process in this byte path (unlike proxies, §6) is fine.
* **Times** (Settings): `clip_download_keep_minutes` (30) after the first
  complete download, `clip_download_unused_hours` (24) after the request
  if never downloaded; below the eviction threshold, downloaded copies
  first, then the oldest request. No folder cap (the brief asks for none;
  copies are short-lived).
* **UI.** Job page: a closed "Ver clipe" block (`preload="none"`) and
  "Baixar clipe" in the actions; clips page: "Ver clipe" opens one
  `<dialog>` player, "sem prévia" with the reason on hover, "Baixar clipe"
  on every row, including the outbox list. The old direct link to outbox
  clips (`/clip-downloads/`) is gone from both pages (Caddy still serves
  it); an outbox clip is ready at once through the new button anyway. The
  page does not refresh a preview that is being made: reload.
* **Render features as abilities.** `clip_preview` and `upload_clip` are
  declared like render features (§29) but never required by a render:
  the first only explains a missing preview, the second gates the task.
  A 0.7.0 worker that meets an older orchestrator gets 400 for
  `upload_clip` on `/next` and leaves it out for 5 minutes (§26).
* **Storage** (measured with the real preview command on 30 s 1080p30
  clips, ffmpeg 6.1 libx264; both a plain test pattern and a heavy-noise
  worst case hit the bitrate cap): **≈ 6.1 MB per 30 s clip, ≈ 12.2 MB
  per minute; 400 clips of 30 s ≈ 2.45 GB**, next to ≈ 6 GB of proxies
  per 200 passes (§10). A real-ffmpeg test keeps it under 13 MB/min.
* **Deployment order: the VPS first, then the workers** (as §29).
* **Not checked without real PCs**: the NVENC preview encode and its time
  on a volunteer's PC (CI runs libx264 on ffmpeg 9.0); the studio reading
  a clip OBS has open while uploading it on Windows; a real browser's
  download through the real Caddy (completion is tested on the
  generator and through the in-memory client), and the dialog player
  (no browser test setup).

## 38. Wait for the official result before rendering (LIVESTACK-62, 2026-11-14)

Judges often enter a passagem's result a few minutes after the reviewer
has the video ready. The clip then rendered without the result line (and
without the clock, which needs the official time), was flagged
"desatualizado" when the result arrived (§32), and someone had to
remember to reprocess it. Now "Pronto" can wait for the result (brief
"Wait for the official result before rendering"). Contract 2.12.0,
migration 0020; orchestrator and review UI only, no worker change.

* **A hold is one column.** `jobs.result_hold_until` (`Job` and
  `JobSummary.result_hold_until`): while it is set the job is `ready`,
  editable as any ready job, and `task_rules` offers its render to no
  worker (`/next` skips it, `/claim` → 409 `not_claimable`). Cleared when
  the hold ends; a discard clears it too, and a restore does not bring
  it back. Being a column, it survives restarts.
* **Starting one.** `ReviewUpdate.wait_for_result: true` with `ready` or
  `reprocess` (the page's "Esperar o resultado oficial (até N min)" next
  to "Pronto" and "Salvar e reprocessar") sets the deadline to now +
  `AdminSettings.result_wait_minutes` (Configurações, default 15, whole
  minutes 1–120; fixed on the job, so a change affects new holds only).
  Left out or false = render at once, as before: the API default is "no
  hold" so scripts and older pages are never held by surprise; the page
  ticks the box by default. **No hold** when a render would draw nothing
  from the results (result line not shown, and no clock: no clock block,
  "Mostrar cronômetro" off or no largada), or when everything it would
  draw is already fetched: waiting could not change the clip.
  `domain/result_hold.py` decides; the page only asks.
* **Ending one** (`release_held_jobs`), first match wins: nothing left to
  wait for → `result_hold_dropped`; the result line (when shown) is in
  the latest good answer (a stale one counts, as for the render) and,
  with a clock, its official time → `result_hold_released_result_arrived`;
  the deadline passed → `result_hold_released_deadline_passed` (rendered
  with whatever there is; §32 flags the clip when the result comes);
  "Renderizar agora" → `result_hold_released_by_reviewer`. It runs right
  after every good results fetch (`pass_results_fetch.fetch_table`, so
  also after "Testar" and the pass preview's first fetch) and in the
  lease sweeper (every 5 s: deadlines, and configuration changes such as
  a prova taken out). A reviewer's `save` on a held job is checked at
  once: switching the result and the clock off drops it, a passagem
  whose result is already in releases it; other edits keep the hold and
  its deadline. A result missing for another reason (no event id set)
  simply waits for the deadline. Automatic ends are recorded as `system`,
  also a drop caused by a reviewer's save.
* **"Renderizar agora"** is `POST /jobs/{id}/render-now` (reviewer
  session), not a review action: no `expected_version`, the version does
  not move (like `regenerate-proxy`), and a job that is not held is
  answered as it is, so a second click (or a stale page) is harmless.
  The page does not reload (the form may hold unsaved typing): the banner
  goes and the next poll shows the job.
* **Waiting reason.** A held job's `waiting_reason` is "waiting for the
  official result of the passagem before rendering", never a "waiting for
  a worker" sentence (the sweeper's `waiting_reason_for_ready_job`); once
  released it gets the usual holder/render-feature sentence at once.
* **Results fetcher.** Confirmed: `ready` is among the states whose
  tables are fetched (`repositories/pass_results.py`), so a held job keeps
  its prova's table fetched; tested.
* **Events.** `result_hold_started` carries `details: {until, waits_for:
  ["result", "clock"]}`; the job page writes "renderização esperando o
  resultado oficial até 14:42" from it. The four ends have one kind each.
* **Job page.** The box is on the page whenever "Pronto" or "Salvar e
  reprocessar" is and the orchestrator says how long it waits
  (`Job.result_wait_minutes`, the Settings' value: reviewers cannot read
  the admin Settings). It is *shown* only while "Mostrar resultado da
  passagem" or "Mostrar cronômetro" is ticked (the brief's rule; the
  largada is the orchestrator's business), following the form and the
  swapped result/clock blocks (`js/result_wait.js`); a hidden box is
  disabled and `js/review_form.js` leaves it out of the request. So a
  prova without a results configuration never shows it. While held, the
  status strip has "Aguardando o resultado oficial (até 14:42)." with
  "Renderizar agora" instead of the generic waiting note.
* **Lists.** The queue and the "Outros vídeos" panel (the places a ready
  job is listed) show "⏳ aguardando resultado até 14:42"; the queue row's
  waiting note is left out for a held job. The clips page lists no ready
  jobs.
* **Deployment: orchestrator and review UI together.** The review UI
  sends `wait_for_result`, which an orchestrator before 2.12.0 refuses
  (`extra="forbid"`). Workers are unaffected: a held render is simply
  never offered, and they ignore the new answer fields (§14).
* **Not checked**: the box, the banner's button and the block swapping in
  a real browser (the decisions are tested in Node on stand-ins, the pages
  against the real orchestrator; there is no browser test setup); real
  judges' timing on an event day (the 15-minute default is the brief's).

## 39. Starting an event from scratch (2026-11-19)

* `infra/vps/clear_event_data.sh` deletes every video and everything about
  it (jobs, holders, leases, clip versions, the clips PCs reported, task
  exclusions, the jobs' events, intake records, senders' messages, cached
  results tables, PC speed samples) and empties the job folders on the VPS.
  It keeps the setup: users and sessions, contacts, provas, teams,
  Settings, workers, enrollment tokens, one-time import records and the
  admin history (events with no job). README §15.
* It runs only with the pipeline down, after typing APAGAR, and copies the
  DB first to `/var/backups/baja/before-clear-<time>/` (not rotated by the
  nightly backups). The DB part is one transaction, run with the
  orchestrator image's SQLite (`sqlite_in_orchestrator.sh clear-event-data`).
* PCs are emptied by hand (stop the service, empty `raws`, `clips`, `tmp`
  and the studio's clip folder): the orchestrator never tells a PC to
  delete raws of a job it does not know, so leftovers are harmless, only
  space.

## 40. Aceleração e Velocidade: stopwatch plus top speed (LIVESTACK-67, 2026-11-20)

One video, two tables: "Aceleração e Velocidade" (results API prova AVF)
publishes the acceleration time in table ACE (column "Aceleração", s)
and the top speed through the speed trap in table VEL (column
"Velocidade", km/h); run n of one pairs with run n of the other. The clip
shows the stopwatch top right as every clock (§36), frozen on the
official ACE time, and under it the run's top speed, "37,2 km/h", from
the frame where the reviewer marked the car crossing the trap. Contract
2.13.0, installer 0.8.0, migration 0021.

* **Configuration.** A prova's entry may have a `speed` block:
  `"AVF": {"resultado": "ACE", "clock": {"column": "Aceleração",
  "decimals": 2, "unit": "s"}, "speed": {"resultado": "VEL", "column":
  "Velocidade", "unit": "km/h", "decimals": 1}}`. `resultado` and `column`
  are required (a speed is a second table, so there is no default table),
  `unit` defaults to `""` and `decimals` to 0 (0–3), like the result line;
  unknown keys are refused. **A `speed` block needs a `clock` block**
  (`problem: speed_needs_clock`, "o bloco speed precisa de um bloco clock"):
  the speed is drawn under the clock. The rule "a prova needs a result or
  a clock" stays and answers first. Run n is read with the prova's
  `runs` mode, as for the clock (`pass_text.run_value`).
* **Fetching.** The speed table ("26BR_VEL") is fetched like the prova's
  own: same schedule, stale handling and "finished event" stop, each table
  on its own row of `pass_result_tables`; the pass preview fetches it once
  when never fetched, as it does the clock's; "Testar" fetches both and
  says "Velocidade: 37,2 km/h." (or why not). The Settings status lists it
  as a row of its own, "(velocidade)".
* **The text.** The official speed rounded **half up** to the configured
  decimals with a decimal comma (37.18 → "37,2"), as the result line writes
  numbers: it is a value read on screen, not a count like the clock (which
  rounds down so it never shows a time not reached). A negative value is
  "not a number"; `"-"` and the other "no result" values give no speed.
* **The mark.** "Velocidade" next to "Largada" in the "Cronômetro" block,
  only for a prova with a `speed` block: "Marcar", the `v` key (it was
  free), `-`/`=` nudge it, a second line on the cut bar in green (the
  largada's is orange), "Limpar". Stored as `jobs.speed_mark_s` in
  raw-video seconds, written by the page rounded **down** to the
  millisecond like the largada, so the marked frame shows the speed.
  `ReviewUpdate.speed_mark_s` / `clear_speed_mark`; 422 past the end of the
  video. A mark **before the largada is accepted**; the page warns while
  it is (`js/speed_order.js`, compared in whole microseconds, so two marks
  on one frame never warn) and never blocks. The live blocks
  (`pass-preview` → `PassPreview.pass_speed`) bring the mark with the
  clock block, so choosing AVF shows both marks before a save.
* **Only under a clock.** `Job.pass_speed.render` (what a render draws) is
  set only when the mark is set, the speed is known **and the clip has a
  clock** (`pass_clock.render`). There is no "Mostrar velocidade": the mark
  is the speed's switch, and "Mostrar cronômetro" switches the whole
  corner off (the mark is kept). The page says which is missing ("Sem
  marca de velocidade…", "A velocidade só entra no clipe junto com o
  cronômetro…", "Sem velocidade oficial ainda: …"). Why: one corner with
  one layout; a speed pill alone at the top would need its own place and
  its own golden images for a case the event does not have (both tables
  come from the same run).
* **On the clip.** A second pill under the clock, right edges aligned, one
  `--row-gap` (3 px) below. **Size: 56 px digits** (João's choice of 40/48/56
  on 2026-11-20; 0.7 of the clock's 80 px, the theme's own on-air clock
  size), in the theme's on-air clock pill as it is: 72 px tall; the unit a
  capital at 65 % (36 px) in `--text-muted` after a
  1/6 em gap, like the clock's "s" (Bebas Neue has no lowercase, so
  "KM/H"). The number has no tracking, like the clock's digits (drawn by
  drawtext). Golden images: clock running before the mark, clock frozen
  with the speed, speed missing (`tests/worker/golden/overlay-speed-*.png`;
  40/48/56 px side by side in `docs/img/avf-speed/speed-sizes-compared.png`).
  Changing it is `SPEED_SIZE` in `worker/overlay_speed.py` and
  `--speed-size` in the preview's CSS.
* **Burning it in.** The speed never changes, so the whole pill (number
  and unit) is one small PNG (Pillow), laid on by one more `overlay` after
  the clock's (and the result's) steps, so it is on top, with
  `enable='gte(round(t·10⁶) + µs(cut-in) − µs(mark), 0)'`: the largada's
  rule, frame-exact (`shared.pass_clock.speed_shown_at`, renamed
  `shown_from_mark_at` in §45). The vectors file
  gains `speed_cases`, read by the Python and the JavaScript tests; a
  real-ffmpeg test checks the frame before and at the mark. The overlay
  preview draws it from the same rule, from the form's mark, only while
  the preview draws a clock.
* **Render feature `speed`** (§29 mechanism): a task needs it when it
  carries `ProcessTask.pass_speed`. A 0.7.x worker is not offered it; the
  job says "Esperando um PC … Baja Worker 0.8.0" (`NEWER_FEATURE_REASONS`
  names it first, as the newest). A clip with a clock and no speed needs
  nothing new.
* **Render inputs** (§25): `RenderInputs.pass_speed` (`RenderSpeed`: mark,
  the text as drawn, unit; `ReportedSpeed` in the worker's report).
  Compared as the **text** drawn, the unit, and the mark within 0.5 ms: a
  correction that rounds to the same "37,2" changes nothing on screen, so
  it does not flag. Published, corrected, mark moved or removed, or the
  clock gone: `speed` in `changed`, "A velocidade agora entraria no
  clipe: 37,2 km/h a partir de 0:04,000." and the like. A sidecar from a
  worker before 0.8.0 (no `pass_speed` key) is rendered again, not reused.
* **The result hold** (§38) also waits for the speed when it would be
  drawn: the clock is waited for and the speed mark is set. Then a held
  render is released only when the ACE time and the VEL speed are both
  in (or at the deadline, or "Renderizar agora"); `result_hold_started`
  lists `"speed"` in `waits_for`.
* **Fixtures.** The API's answers for ACE and VEL were never captured, so
  `tests/fixtures/results_api/26BR_ACE.display.json` and
  `26BR_VEL.display.json` are **derived** from the old results-page
  snapshots of the scoring repository (cars 1, 2, 4, 7, real values,
  invented names; the folder's README says how).
* **On the way.** The `l` key could set the largada on a form waiting for
  "Revisar mesmo assim" (§34): `l` and `v` are now among the keys an
  inert form ignores. Two files the speed made too long were split, with
  no change of behaviour: "Testar" moved from
  `pass_results_settings_view.py` to `pass_results_trial_view.py`, and the
  configuration's value checks (with `ConfigError`) from
  `pass_results_config.py` to `pass_results_config_values.py`.
* **Deployment order: the VPS first, then the workers** (as §29). An
  orchestrator before 2.13.0 refuses a 0.8.0 worker's render-inputs report
  (it always carries `pass_speed`); the worker logs it and delivers, and
  the version keeps the claim snapshot. The review UI goes with the
  orchestrator (it sends `speed_mark_s`).
* **Out of scope**: other two-table provas, the speed in the lower third.
* **The other way: N seconds before the clip's end** (LIVESTACK-68): a
  prova's `speed` block may say `seconds_before_end`; the speed is then
  shown for the last N seconds of the clip and the mark above is not
  used. §42.
* **Not checked**: the frame-exact tests ran on ffmpeg 6.1 here, not on
  the workers' 9.0 (the pinned BtbN build's URL answers 404: BtbN deleted
  that autobuild, so CI's download fails too unless its cache has it;
  installer/MAINTAINERS.md says to bump the pin); the mark, the warning
  and the preview in a real browser (the scripts are tested in Node on
  stand-ins); real AVF footage (where the trap is in the picture) and the
  real API's ACE/VEL answers.

## 41. Our ffmpeg is hosted in this repo (2026-11-20)

* BtbN deleted the `autobuild-2026-10-27-18-38` release that
  `installer/vendor.lock` and `.github/actions/pinned-ffmpeg` pinned (it
  prunes old autobuilds), so a fresh download got 404; only the Actions
  caches still held the files. They are re-published, byte for byte (same
  SHA-256), as the prerelease `vendor-ffmpeg-n9.0.2` of this repo by the
  hand-started workflow `rehost-ffmpeg.yml`, and both pins point there.
  A prerelease is never "latest", so volunteers are not offered it.
* Bumping ffmpeg later: download the new build, check it, publish it the
  same way under a new `vendor-ffmpeg-<version>` tag, then change the URL
  and SHA-256 in both places (installer/MAINTAINERS.md).

## 42. The speed N seconds before the clip's end (LIVESTACK-68, 2026-11-20)

After talking to the team, João wanted a second way to show the AVF top
speed (§40): always N seconds before the end of the cut clip, with no mark
to set. The marked frame stays as the other way, per prova. Contract
2.14.0; orchestrator and review UI only, **no worker change, no installer
bump, no migration**.

* **Configuration.** The prova's `speed` block may have
  `"seconds_before_end": 3`: a number of seconds, more than 0 and at most
  30, decimals allowed (2.5). Present: the speed is shown for the last N
  seconds of the clip and the mark is not used; absent: the mark, as in
  §40. Refused with `problem: more_than_and_at_most` (`more_than: 0`,
  `maximum: 30`; "o valor deve ser maior que 0 e no máximo 30") or
  `wrong_type` with `expected: number` (text in quotes, `true`, `null`,
  and NaN/Infinity, which Python's json reads but no clip can use). Leaving
  the key out, not `null`, is "from the mark". The mode is per prova, not
  per job (the brief's scope).
* **Where it starts.** `start = max(cut-in, ⌊end − N⌋ms)`, where the end is
  the job's `cut_out_s`, or its `duration_s` without one, counted in whole
  microseconds (each value rounded half up, as every mark) and rounded
  down to the millisecond like the marks; a missing cut-in is 0. The clamp
  comes after the rounding, so a cut-in between milliseconds is kept as it
  is and the start is never before the clip's first frame; a clip shorter
  than N shows the speed throughout. No cut-out and no duration: no start,
  no speed, and the page says "Sem o fim do clipe…". An empty cut-out is
  the duration until "Pronto" stores the duration as the cut-out (§26), so
  both give the same start; only a raw no holder has probed yet has
  neither.
  `shared.pass_clock.speed_start_before_end` and
  `js/pass_clock.js` `speedStartBeforeEnd` (renamed `start_before_clip_end`
  and `startBeforeClipEnd` in §45), held together by the vectors'
  `speed_before_end_cases` (float traps such as 5.1 − 3 included).
* **The worker does not change.** `domain/pass_speed.py` puts the start
  into `RenderSpeed.speed_mark_s`, where a mark would go, so the task, the
  render feature (`speed`, 0.8.0) and the frame-exact rule are §40's. A
  0.7.x worker is not offered it, as for any speed.
* **The stored mark is ignored, not cleared.** `jobs.speed_mark_s` stays
  as it is (and `Job.speed_mark_s`, `PassSpeed.speed_mark_s` still report
  it); the page has no mark field in this mode, so it sends nothing about
  it. Switching the configuration back brings the mark back. A
  `speed_mark_s` sent anyway is still stored (and still unused).
* **`PassSpeed`** gains `seconds_before_end` (N, or null for the mark) and
  `speed_start_s`, the start actually used: the mark in the mark mode, the
  computed start here, null for none. The hold and the page read that one
  field in both modes. `PassResultTestResponse.speed_seconds_before_end`
  lets "Testar" say "Velocidade: 37,2 km/h (entra 3 s antes do fim do
  clipe)."
* **The result hold** (§38) waits for the speed when the clock is waited
  for and the speed has a start: in this mode, whenever the clock is.
* **Render inputs** (§25) are compared as in §40 (the start within
  0.5 ms). Moving the cut-out moves the start, so a delivered clip lists
  `cut` and `speed`. Switching a prova between the two ways flags a clip
  only when what would be drawn changes: a mark 3 s before the cut-out
  lands on the same start and flags nothing. When only the start moved
  (same text and unit), the sentence is "A velocidade (37,2 km/h) entra em
  outro momento: no clipe no ar a partir de 0:02,000; agora seria a partir
  de 0:03,000." instead of "A velocidade mudou…", which read wrong with the
  value unchanged; a moved mark in the mark mode gets it too.
* **Job page.** The "Velocidade" row (Marcar, `v`, the nudges, Limpar),
  the before-largada warning and "Sem marca de velocidade…" are replaced
  by one line, "Velocidade: entra 3 s antes do fim do clipe." (N with a
  decimal comma); the status reads "Velocidade na tarja: 37,2 km/h, sob o
  cronômetro." The fieldset carries `data-speed-seconds-before-end`;
  without a speed mark field the `v` key is not a shortcut (and the
  shortcuts box leaves it out). `js/player.js` draws the green line at the
  start from the form's cut-in and cut-out (the raw's duration,
  `data-duration`, without a cut-out), redrawn whenever a cut changes; it
  is not a mark, so it cannot be dragged or nudged. `player.speedStart()`
  is that start (the speed mark in the mark mode), and the overlay preview
  draws the speed from it, before a save. The live blocks bring the mode
  with the clock block, so choosing AVF shows the line at once.
* **Deployment: VPS only** (orchestrator and review UI together). Workers
  0.8.0 render it as they are. A review UI before this one with a 2.14.0
  orchestrator would show the mark controls for a prova in this mode, and
  the mark would be ignored; an older orchestrator refuses the key in the
  configuration (`unknown_key`), so set it only after the update.
* **Not checked**: the line, the green line and the preview in a real
  browser (the scripts are tested in Node on stand-ins, the pages against
  the real orchestrator); real AVF footage with the speed 3 s before the
  end.

## 43. Suspensão: passed / not passed and cones (LIVESTACK-73, 2026-12-01)

João wanted a result line on Suspensão videos (brief "18 — Suspensão
result line: passed / not passed and cones"). Suspensão is three obstacle
provas, ST1, ST2 and ST3 ("Suspensão 1/2/3"), sharing one results table,
`<event>_SUS`. Each obstacle has a list column, "Passou Obstáculo 1/2/3",
one value per attempt (attempt n = passagem n, the `list_columns` way):
`"SIM (1 )"` passed touching 1 cone, `"NÃO (0 )"` not passed, null not
run yet. The line had to start with a number, so these were
`not_a_number`. Contract 2.16.0; orchestrator and review UI only, **no
worker change, no installer bump, no migration, no new render feature**.
The table's tie-break prova PRS and its "Passagens" and "Pontos" columns
are not used.

* **Configuration** (`orchestrator/domain/pass_results_config_verdict.py`).
  A `result` block may have `verdict`, word → text shown, and `count`,
  names by count for the number in brackets:

  ```jsonc
  "ST1": {
    "resultado": "SUS",
    "show_by_default": true,
    "result": {
      "column": "Passou Obstáculo 1",
      "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
      "count": {"one": "cone", "other": "cones"}   // optional
    }
  }
  ```

  Refused with a `problem` the Settings page writes in pt-BR:
  `not_with_verdict` (`refused_key`) for `unit`, `decimals`, `penalties`
  or `corrected_column` in the same block, and for a `clock` block in the
  prova (a word has no time to stop a clock on), **even when they hold
  their default value**: a key there would say something the line will
  not do; `count_needs_verdict`; `empty_verdict` (a map of only `_`
  comments is empty too); `same_verdict_word` (`word`) when two words are
  the same once compared as below, since the second could never be used.
  The shown texts and the words: text, not empty, at most 60 characters.
  `extra` columns stay allowed and follow the verdict as they follow a
  time ("Passou · 1 cone · 8 passagens").
* **The text** (`orchestrator/domain/pass_verdict.py`, called by
  `pass_text.build_pass_text`, so the job page, "Testar", the render task,
  the hold (§38) and the outdated flag (§25) all agree). The value's
  spaces are collapsed, then it is read as a word (anything without
  brackets, so "NÃO PASSOU" is one word) and an optional bracketed part.
  The word's text, then `·` and the count with its name; zero, no brackets
  or no `count` leave the word alone: `"SIM (0 )"` → "Passou", `"SIM (1 )"`
  → "Passou · 1 cone", `"NÃO (2 )"` → "Não passou · 2 cones".
  **Words match ignoring case, accents and surrounding or repeated
  spaces** (`verdict_word_key`: Unicode NFKD with the accents dropped,
  casefold): "Nao", "não " and "NÃO" are one word.
* **No result yet**: null and the texts that mean it for a time (`"-"`,
  `"---"`, empty, `"SPOILERS"`, `"?"`, through the shared
  `results_table.means_no_result`) are `no_result_yet`, so a held render
  waits for the attempt and the clip is flagged when it arrives.
* **`not_a_verdict`** (new `PassResultProblem` value): a word not in the
  map, brackets that do not hold one whole number (`"SIM (x )"`, `"SIM (1
  /2 )"`), text after the brackets, or a raw list/object. Never shown,
  never a crash. The pt-BR sentence is fixed ("…não é uma das palavras
  configuradas para esta prova (verdict)…"); **the word found is in the
  English `problem_detail`** ("the word 'TALVEZ' is not in the verdict map
  (value 'TALVEZ (1 )')"), which the job page and "Testar" already show
  beside it, marked as English. The brackets are checked even without
  `count`: an unexpected shape is reported rather than half shown.
* **The worker** draws the line as text, as any other: the result pill
  splits "Não passou · 2 cones" into the words, a muted "·" and "2 CONES",
  all full size (only a part *starting with a number* right at the start
  or after "→" is read as a time with a smaller unit), and Bebas Neue has
  every character (`tests/worker/test_overlay_verdict_line.py`, no worker
  code changed). The task needs `pass_result` and `clock_top_right`, as
  any result line: 0.7.0 workers and newer render it.
* **Code**: `PenaltyNames` (names by count) moved to
  `pass_results_config_values.py` with `checked_names_by_count`, shared by
  penalties, extra units and `count`; it is still importable from
  `pass_results_config`. The 422 detail is `refused_key`, not `key`: the
  review UI fills sentences with `markup(key, **values)`, where `key` is
  taken.
* **Data**: `tests/fixtures/results_api/26SU_SUS.json` holds the brief's
  real attempt values (cars 14, 11 and 1) with invented team names and
  made-up "Passagens"/"Pontos" (its README says what is derived).
* **Deployment: VPS only**, orchestrator and review UI together (a review
  UI before this one cannot read `not_a_verdict` in `Job.pass_result`).
  Workers are unchanged. An orchestrator before 2.16.0 refuses `verdict`
  and `count` (`unknown_key`), so paste the ST1–ST3 configuration after
  the update.
* **Not checked**: a whole real API answer of the SU table (only the
  brief's values were seen; whether the API ever writes the word without
  brackets, or with other text, is not known: both are handled); a
  rendered clip with the line.

## 44. General videos: no team or passagem (LIVESTACK-74, 2026-12-01)

During the event João had videos about no one car: interviews with staff,
several cars on the track. The job page required a car and a passagem, and
the clip's file name and lower third were built from them, so these could
not go out properly (brief "19 — General videos: no team or passagem").
Contract 2.15.0, installer 0.9.0, migration 0022.

* **"Vídeo geral (entrevista, vários carros…)"** on the job page
  (`jobs.general_video`). Ticked, every car-only part of the form is
  hidden (car, passagem, team, "Mostrar o número da passagem", the result
  and clock blocks, "Outros vídeos deste carro", the wait for the result:
  `[data-car-only]`, `js/general_video.js`) and "Título", "Segunda linha"
  and "Sem tarja" are shown; the page sends those and none of the car's
  fields. Unticked, it is a car's video again, with its usual fields.
* **Review rules** (`orchestrator/domain/general_video.py`). Saved ticked,
  `car_number`, `passagem` and the team columns are stored as NULL,
  whatever the request or the job had (a car typed before the box was
  ticked does not stay). The prova is optional; one that is set must
  still be in the provas list (`unknown_prova`). "Pronto" and "Salvar e
  reprocessar" need the cuts and the title, unless "Sem tarja" (then
  nothing but the cuts): `missing_review_fields` names `general_title`.
  Title and second line: ≤ 60 characters (`GeneralText`), trimmed, blank =
  NULL; the page sends `""` to clear one, since left out means keep. The
  three general fields stay stored when the box is unticked and count only
  while it is ticked.
* **Results and the clock never apply.** `pass_result_for_job`,
  `pass_clock_for_job` and `pass_speed_for_job` answer "not configured"
  for a general video before looking anything up, so the render task, the
  job page, the render inputs and the hold (§38: nothing to wait for, so
  never held) all see none. Its prova's results table is not fetched
  because of it (`prova_names_with_jobs_needing_results` leaves general
  videos out). The live blocks (`GET /jobs/{id}/pass-preview`) are worked
  out as for a car's video even when the saved job is general: the page
  shows them only when the box is unticked.
* **Not in the brief, decided here:** a contact's default prova is never
  applied to a general video waiting for review (§34's "Aplicar Enduro aos
  N vídeos…"): a reviewer ticked the box and left the prova empty on
  purpose. `GET /review/car-videos` already found none (no car); it now
  says so in its query too.
* **On the clip** (`worker/overlay.py`, `lay_out_general_video`). The name
  pill holds the title with no car chip; the role pill the second line,
  else the prova's name, else there is none. Same tokens, sizes, tracking
  and capitals as a car's pills; never a result, a clock or a speed. "Sem
  tarja" makes no overlay PNG at all (`overlay_png=None`, the command
  without the overlay step); framing, rotation, "Sem áudio" and the cuts
  still apply. Golden images: title and second line, title and prova,
  title alone (`tests/worker/golden/overlay-general-*.png`). With no small
  pill the title's pill sits on the bottom line (y 940), as the lowest
  pill of a car's lower third does.
* **Render feature `general_video`** (§29 mechanism, installer 0.9.0): a
  general video's task has `car_number` and `passagem` (and maybe
  `prova`) null, which an older worker refuses to read, so only workers
  that declared it are offered the render. The job says "Esperando um PC
  … Baja Worker 0.9.0" meanwhile (newest in `NEWER_FEATURE_REASONS`).
* **The clip's name** (`shared.layout`): `geral/<YYYYMMDD-HHMM>-<title
  slug>.mp4`, the minute from `Job.recorded_at` (else the job's arrival),
  São Paulo time like raw names; the slug by `slugify`, cut at 60
  characters; "sem-titulo" for "Sem tarja" without a title. A folder of
  its own: `geral/<file>` (two parts) is never a prova called "Geral",
  whose clips are `geral/<car>/…`.
  * **"-v2 when a different clip would take the same name"**: the first
    free name of `…`, `…-v2`, `…-v3` (up to 99) among the names of every
    general clip version, every job's current clip and the names promised
    to *other* jobs at their process claims. The promise is kept on the job
    (`jobs.general_clip_path`, set at every claim of a general video), so
    two general videos of the same minute and title claimed before either
    is delivered still get different names; a claim lost before delivery
    gets its own name back.
  * **A reprocess** gets a new name by the same rule (the old version may
    be on air). So a general clip version is not "first name + -vN" like a
    car's: each version is stored under its own name
    (`ClipVersion.relative_path`), and that is also its archive path and
    download name (`clip_version_relative_path`,
    `unversioned_clip_relative_path` leaves `geral/` names alone). An
    outbox upload is filed under the promised name.
* **The studio** (`worker/studio/library.py`). The playlist title is the
  title and the prova, "Entrevista · Diretor de prova — Enduro"
  (`general_playlist_title`; "Vídeo geral" without a title, "Vídeo geral
  (<file stem>)" when `GET /jobs/{id}` could not be read). A new general
  clip replaces only an older version **of the same job** in
  `latest.m3u` (the index keeps `job_id` and `title`), and the studio never
  deletes a file in `geral/`: the names do not say which job they belong to.
* **Render inputs** (§25): `general_video`, `general_title`,
  `general_second_line`, `no_lower_third` on `RenderInputs`, the claim
  snapshot and the worker's report (whose `prova`, `car_number`,
  `passagem` may now be null). Ticking or unticking the box lists
  `general_video` alone among the four (the whole lower third changes;
  car and passagem are listed too, as for any car change). Otherwise the
  title and the second line are compared as typed (not while "Sem tarja"
  is on in the clip and now: nothing is drawn either way), then "Sem
  tarja". Inputs from before 2.15.0 have them null: a car's clip with a
  lower third, never flagged by the upgrade. pt-BR sentences in
  `clip_inputs_view.py`. `render_inputs.py` passed 300 lines, so the
  comparison moved to `render_inputs_changes.py` unchanged.
* **Every place that reads car or passagem, checked for NULL**: the review
  queue row and the clips page (by title: "Vídeo geral · Entrevista" or
  "Enduro · vídeo geral · Largada"; the clips page's prova filter and the
  manifest's `?prova=` skip a general video without a prova), the job
  page (team lookup, passagem panel, blocks), `car_videos`, the manifest
  (`ManifestEntry` fields nullable, plus `general_video`, `general_title`),
  render inputs, the archive, download and upload-clip paths, the outbox
  upload's path, the studio's playlist, the worker's status page and local
  API (the title instead of "carro N"), `waiting_prova`. **The bot**: none
  of its texts names a car, a team or a passagem (§22's reaction and the
  fixed replies), so a general video gets the same ✅ and nothing else;
  tested, nothing to change.
* **Deployment order: the VPS first, then 0.9.0 on the PCs.** The
  orchestrator and the review UI go together (the page always sends
  `general_video`, which an older orchestrator refuses). Until a holder
  runs 0.9.0, a general video waits ready and says so; car videos are
  unaffected. Update the studio PC too: a 0.8.0 studio stores a general
  clip correctly but titles it by its path in `latest.m3u`, and each new
  general clip there takes the previous one's place in the playlist (the
  files stay).
* **Not checked without a browser**: the box hiding and showing the parts,
  the overlay preview of the title (the decisions are tested in Node on
  stand-ins, the pages against the real orchestrator).

## 45. The result line from a mark or the clip's end (LIVESTACK-75, 2026-12-03)

For a prova without a clock (Suspensão ST1–ST3, Manobrabilidade without
its stopwatch, …) the result pill was in the still lower third, on for the
whole clip: a Suspensão clip told the audience the outcome before the car
reached the obstacle (brief "20 — Result line from a mark or the clip's
end"). It gets the AVF speed's two ways (§40, §42). Contract 2.17.0,
installer 0.10.0, migration 0023.

* **Configuration** (`orchestrator/domain/pass_results_config_result_start.py`).
  The `result` block may say `"seconds_before_end": 3` (the last N s of
  the cut clip; N checked like the speed's: more than 0, at most 30,
  decimals allowed, `more_than_and_at_most` / `wrong_type`) or
  `"from_mark": true` (from the reviewer's "Resultado" mark). Neither: the
  whole clip, exactly as before. Number and `verdict` results alike:

  ```jsonc
  "ST1": {"resultado": "SUS",
          "result": {"column": "Passou Obstáculo 1",
                     "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
                     "count": {"one": "cone", "other": "cones"},
                     "from_mark": true}}
  "MAN": {"result": {"column": "Tempo", "unit": "s", "seconds_before_end": 3}}  // no clock
  ```

  Refused: **both keys** (`not_both`, `refused_key: from_mark`,
  `other_key: seconds_before_end`), and **either key in a prova with a
  `clock` block** (`not_with_clock`, `refused_key`): with a clock the
  result already appears when it stops (§36). Both refusals go by the key
  being there, `"from_mark": false` included, like the verdict's
  number-only keys (§43). `from_mark: false` alone is the whole clip.
* **Where it starts** (`orchestrator/domain/result_start.py`), in
  raw-video seconds, `PassResult.result_start_s`:
  * end mode: the speed's rule, `max(cut-in, ⌊end − N⌋ms)` with the end the
    cut-out or the duration (`shared.pass_clock.start_before_clip_end`);
    no end known: null;
  * mark mode: `jobs.result_mark_s`; **no mark: null, the whole clip**,
    and the job page says "Sem marca de resultado: o resultado aparece no
    clipe todo.";
  * null = the whole clip. The stored mark is kept, not used, outside the
    mark mode (switching back brings it back), as the speed's (§42).
  The mark is stored, cleared (`clear_result_mark`), refused past the end
  and snapped to the end within 0.1 s like the others (`review.py`'s
  `TIMES_IN_THE_VIDEO`).
* **The speed's rules got neutral names**, now that the result shares
  them: `speed_start_before_end` → `start_before_clip_end`,
  `speed_shown_at` → `shown_from_mark_at` (and `startBeforeClipEnd`,
  `shownFromMarkAt` in `js/pass_clock.js`). Same code, same vectors (the
  file keeps its `speed_cases` / `speed_before_end_cases` names); the
  speed's tests only changed their imports.
* **The render task** carries `pass_result_start_s` next to
  `pass_result_text`, set only when it carries a line (`render_start`:
  a mark with the toggle off asks for nothing). Such a task needs the new
  **render feature `result_from_time`** (§29 mechanism, newest in
  `NEWER_FEATURE_REASONS`): a 0.9.0 worker would ignore the start and show
  the result on the whole clip. Whole-clip results need nothing new and
  still go to any worker that draws result lines.
* **The worker** (installer 0.10.0). With a start, the result pill is left
  out of the still PNG and drawn on an image of its own, exactly the pill
  `OverlayLayout.result` already is at the clock's freeze (§36): same
  place, look and size; a test puts that image back on the still and
  gets the whole-clip golden picture pixel for pixel, so the golden images
  did not change. ffmpeg lays it on with `enable='gte(round(t·10⁶) +
  µs(cut-in) − µs(start), 0)'` (`shared/ffmpeg_timed_result.py`), the
  speed's rule; the real-ffmpeg test checks one frame before the start and
  at it, a start exactly on a frame and one before the cut-in. A task with
  a start and a clock is never sent; the command refuses both. The start
  is in the sidecar (a 0.9.0 sidecar is rendered again) and in the report.
* **Render inputs** (§25): `RenderInputs.pass_result_start_s` (null = the
  whole clip, also every input recorded before), compared only while both
  clips draw a line (a line published or gone is `pass_result`'s), within
  0.5 ms, **a start at or before the cut-in counting as the whole clip**
  (`RenderInputs.result_shown_from`): on screen the pill is on from the
  first frame either way. So moving the mark, moving the cut-out in the
  end mode or switching the mode lists `result_start` only when the
  start actually moves. "O resultado (Passou · 1 cone) aparece em outro
  momento: no clipe no ar, a partir de 0:06,200; agora seria no clipe
  todo."
* **The hold** (§38) is unchanged: it waits for the value, not the moment.
* **Job page.** Mark mode: a "Resultado" row in the result block (not
  in "Cronômetro": these provas have no clock), set like the largada
  ("Marcar", the `r` key, `-`/`=`, a line on the cut bar in its own
  colour, `--error-ink`, "Limpar"), `r` in the shortcuts box, and the "Sem
  marca…" line while the field is empty (`js/player.js` follows it). End
  mode: "Resultado: aparece 3 s antes do fim do clipe." (N with a decimal
  comma), N on the block (`data-result-seconds-before-end`) and the line
  at the form's cut-out minus N. `player.resultStart()` feeds the overlay
  preview (`resultShownNow`), so the result shows from its start before a
  save. The live blocks bring the mode and the mark, so choosing the prova
  shows them at once. General videos never show any of it (their result
  is "not configured", and the player ignores a hidden field while the
  box is ticked).
* **"Testar"** adds "(aparece 3 s antes do fim do clipe)" or "(aparece na
  marca de resultado)" under the line
  (`PassResultTestResponse.result_seconds_before_end`, `result_from_mark`).
* **Not in the brief, decided here:** the mark lives in the result block
  (the brief's "next to the others" read as "set the same way": a prova
  with a mark has no clock block to put it in); both refusals go by the
  key's presence; a start at or before the cut-in compares as the whole
  clip; the "Sem marca…" line follows the field live; the cut-bar line
  uses the theme's error ink (orange is the largada's, green the speed's).
* **Deployment order: the VPS first, then 0.10.0 on the PCs.** The
  orchestrator and the review UI go together (the page sends
  `result_mark_s`, which an older orchestrator refuses). An orchestrator
  before 2.17.0 refuses a 0.10.0 worker's render-inputs report (it always
  carries `pass_result_start_s`); the worker logs it and delivers. Until a
  holder runs 0.10.0, a result with a start waits ready and says so;
  whole-clip results are unaffected. An older orchestrator refuses the new
  keys in the configuration (`unknown_key`), so set them after the update.
* **Out of scope** (brief): hiding the result again before the end, a
  per-video mode, results on general videos; the AVF speed is unchanged.
* **A mark outside the cut is warned, never blocked** (João, on this PR):
  a result or speed mark at or after the end of the cut is never reached,
  so the clip would go out without it; a result mark before the start of
  the cut shows the result from the first frame, giving the outcome away.
  js/mark_outside_cut.js shows a warning under the mark for each case, from
  the form's own fields (no cut-out: the video's end). A speed mark before
  the cut has no warning of its own: it is before the largada too, and
  "A marca de velocidade está antes da largada" already says so.
* **Not checked**: the mark, the line, the warnings and the preview in a
  real browser (the scripts are tested in Node on stand-ins, the pages
  against the real orchestrator); real Suspensão footage.

## 46. The pass-results configurator on Settings (LIVESTACK-77, 2026-12-03)

The pass-results configuration had grown many options (§32–§45) and was
edited as a JSON text; João wanted a form instead of remembering keys
(brief "22 — Pass-results configurator"). Contract 2.18.0; orchestrator and
review UI only, **no worker change, no installer bump, no migration, no new
storage**: the configuration is still the one JSON text of §32.

* **One save, one text.** With scripts on, "Resultados das passagens" opens
  on a form per prova (`static/js/results_configurator.js` and its
  `results_config_*.js` modules); the JSON box, its "Salvar" and the old
  "Testar" become "Avançado (JSON)". Every change in the form is written
  straight into the box, and "Salvar" posts the box exactly as before (same
  route, same 422 sentences, same `pass_results_config_updated` history
  entry), so saving from either view stores the same thing. Back from the
  JSON view the form reads the box again; a text it cannot read (not JSON,
  not an object, `provas` not an object) keeps the JSON view and says why.
  Without scripts the block is the JSON box, as before.
* **The form never rebuilds the document.** It keeps the JSON as written
  and changes only the key a field is about (`results_config_model.js`,
  pure functions over the document; changes of shape in
  `results_config_changes.js`). So keys it does not know (`_comment`, a key
  of a later version) stay exactly where they were, and each card lists
  them ("Só no JSON …"). Re-typing what a field shows never adds a key: a
  value equal to its default is written only when the key was already
  there. A text untouched in the form is saved byte for byte as typed;
  once edited it is written with two-space indents.
* **The rules come from the save's own check** (one source of truth).
  `POST /admin/pass-results/check` (`domain/pass_results_config_check.py`)
  runs `parse_config_document` (split out of `parse_config`) on each part:
  the top level, `penalties`, each prova alone. A save reports only the
  first problem; the form gets each part's first, so two provas' problems
  show at once. `valid` is exactly "a save would accept it", and the
  problem a save reports is always listed. The review UI words each one
  with the sentence a refused save uses (`problem_words`), and the form
  shows it beside the field whose path the check names
  (`results_config_problems.js`); a path with no field of its own (a
  misspelt key, `unit` next to a verdict, whose form has no unit field)
  shows on its nearest block. Each card's title counts its problems; a line
  above "Salvar" says how many there are. The check runs 400 ms after the
  typing pauses.
* **What the form shows, per prova** (`results_config_fields.js`,
  `_result_fields.js`): the prova (synced ones), the table (`resultado`),
  how runs are read (`runs`), "Mostrar por padrão"; the result (none,
  number: column, unit, decimals, penalties, corrected column; "Passou /
  não passou": column, words → texts, the count's names), its extra columns
  (text unit or names by count), when it appears (whole clip, from the
  "Resultado" mark, the last N s); the clock (column, decimals, unit); the
  speed (table, column, unit, decimals, from the mark or the last N s).
  Choices the check would refuse are switched off with the reason under
  them: a clock next to a verdict, the result's timing with a clock, the
  speed without a clock. A switch already on stays usable, so a JSON
  pasted with such a combination can be undone from the form.
* **Tables and columns.** `GET /admin/pass-results/tables` lists
  evento.php's `resultados` (asked at most once a minute, kept in memory,
  `domain/results_tables_cache.py`; a failure keeps the last good list and
  says so); the table picker is that list, or a text field with
  "Carregar" when the API listed none. `GET
  /admin/pass-results/tables/{resultado}` fetches the table as "Testar"
  does (an answer from the last 5 s is reused) and stores it like any
  fetched table; every column picker (result, corrected, extras, clock)
  then offers the prova table's real columns with their kind in pt-BR,
  the speed's column picker its own table's. A value that is not a column
  of the table stays, marked "(não está na tabela)".
* **Live preview.** Under each open prova: a car (the teams table) and a
  passagem. 600 ms after a change, the form's text (saved or not) goes to
  "Testar" (`POST /admin/pass-results/test` with `config_text`, unchanged),
  relayed with the car's clip names; the pills are drawn with the job
  page's overlay classes, `css/overlay_preview.css` and the scoped
  `tokens.css`, on a 16:9 frame scaled to the card, **as at the end of the
  clip**: the clock stopped on the official time, the result and the speed
  shown (the speed only with the clock, as in a clip). Under it the
  sentences of "Testar": the line or why none, when it appears, the clock's
  stop, the speed, the fetch, unknown icons, the car's row as a list. A
  text the check refuses gets "Teste não feito: …".
* **Not in the brief, decided here:**
  * Penalty names are shared by every prova in the JSON (`penalties` at
    the top), so they have one card above the provas, "Nomes das
    penalidades (todas as provas)"; each prova has the "Mostrar as
    penalidades" box. There is no penalties column to pick: the icons come
    from the result column's display (§32).
  * A block switched on starts with its required values empty (`column:
    ""`), so the check asks for them beside the field rather than the form
    guessing a column; N starts at 3 s, the design's example.
  * Number fields carry min/max only as input hints; a value past them is
    still written, and the check's sentence says why beside it. An emptied
    N is written as null for the same reason.
  * The generated controls belong to no form (`form` names a form that does
    not exist): they are never posted, and Enter in a field does not save.
  * "Adicionar prova" offers the active synced provas not yet configured;
    another id needs the JSON view (a manual prova never gets a result,
    §32).
  * Two rows of a map with the very same word cannot both live in JSON;
    the second is flagged "Igual a outra linha: só a última vale."
    (words equal only by case or accents are the check's `same_verdict_word`).
  * On a phone (under 600 px) the block's tables become one entry per row,
    and the preview's car row is a list, so nothing is wider than the screen.
* **Deployment: VPS only**, orchestrator and review UI together (the
  review UI calls the three new routes). Workers are unchanged.
* **Not checked**: the real API's `resultados` list on a live event (only
  the docs' example was seen; the fake serves it for four fixture tables);
  Safari on an iPhone (the form was driven in Chromium, desktop and a
  390 px phone viewport; the scripts' decisions are tested in Node on
  stand-ins, the routes against the real orchestrator).

## 47. Lowercase units and the fullscreen preview (LIVESTACK-76, 2026-12-03)

Two things from João's use of the clock, the speed and the job page
(brief "21 — Lowercase units and fullscreen preview"). Installer 0.11.0;
**no contract change, no migration, no new render feature**.

* **The clock's and the speed's units in lowercase.** Bebas Neue has no
  lowercase, so "s" and "km/h" came out as small capitals "S" and "KM/H"
  (§36, §40). Where a unit is drawn as its own piece (the clock's, the
  speed's) it is now written **as configured** (`clock.unit`,
  `speed.unit`, trimmed, no longer uppercased; a unit typed "S" stays
  "S") in **Roboto Condensed Medium** (weight 500), same muted colour,
  same thin space (1/6 em of the digits), same baseline. The digits stay
  Bebas Neue, for Pillow and for ffmpeg's drawtext.
* **Its size: 0.7 of the digits** (`UNIT_FONT_SIZE_RATIO` in
  `worker/overlay_clock.py`, shared by the speed through `clock_size`):
  56 px beside the clock's 80 px digits, 39.2 px beside the speed's 56 px.
  Roboto Condensed's x-height is 0.528 em, so the "s" is about 53 % of the
  Bebas digits' height (the digits are 0.70 em) and the "k" and "h" about
  three quarters of it. Proposed on the golden images for João (0.65 and
  0.75 were the neighbours tried); changing it is that constant and the
  `0.7` in `.ovl-clock-unit` / `.ovl-speed-unit`
  (`review_ui/static/css/overlay_preview.css`). The pill is as wide as
  Roboto Condensed says the unit is, so the clock pill moved a few pixels.
* **The font file.** From the npm package `@fontsource/roboto-condensed`
  5.3.0 (`files/roboto-condensed-latin-500-normal.woff`), unpacked by
  fontTools into `worker/overlay_theme/RobotoCondensed-Medium.ttf` (a
  plain TTF, so any Pillow build reads it; the same WOFF always gives the
  same bytes), with the package's `LICENSE` beside it
  (`RobotoCondensed-LICENSE.txt`) and `RobotoCondensed-ORIGIN.md` (version,
  SHA-256 of each source and vendored file), all written by
  `tools/refresh_unit_font.py`, which also copies the TTF and the licence
  into `review_ui/overlay_theme/` (tests keep the copies equal and the files
  equal to what ORIGIN records). It ships with the installer as data like
  Bebas Neue. **Licence: SIL OFL 1.1, not Apache 2.0** as the brief said:
  Google moved Roboto to the OFL (font version 3.x); the package's
  `package.json`, `metadata.json` and `LICENSE` all say OFL 1.1, and only
  the font's own name table still points at the Apache licence. Both
  allow shipping it; the OFL text is what ships. `installer/MAINTAINERS.md`
  lists both fonts' licences. The latin subset has every character the
  configured units use ("s", "seg", "km/h", "quilômetros/hora"), a–z,
  A–Z, Portuguese accents and "/", "%", "°" (a test, like the verdict's
  Bebas glyph test).
* **The overlay preview** (job page) draws the same: a second
  `@font-face` ('Roboto Condensed', 500) in the scoped tokens stylesheet,
  the font served at `/review/overlay-theme/RobotoCondensed-Medium.ttf`,
  the units' rules at 0.7, `clockUnitText` without capitals. The shared
  test vectors (`tests/fixtures/pass_clock/vectors.json`) hold times, not
  sizes, so they did not change.
* **Out of scope: the result line and the names stay all Bebas Neue.**
  (The result line's unit followed in §48, LIVESTACK-78.) A
  unit inside the result line keeps §36's look: "37,81 s" is drawn as
  "37,81" and a Bebas capital "S" at 65 % of the line's 30 px (19.5 px),
  in the text colour, after an ordinary space. With a clock in the corner
  the two units now differ ("37,81 s" lowercase and muted top right,
  "37,81 S" small capital under the lower third); the result line was not
  changed.
* **Golden images** (`tests/worker/golden/`): the four clock frames
  (`overlay-clock-{start,mid,frozen,alone}-1080p.png`), the three speed
  frames (`overlay-speed-{running,frozen-with-speed,missing}-1080p.png`)
  and the two vertical framings (`overlay-clock-vertical-{bars,blurred}-
  1080p.png`) changed only in the corner pills; every other golden image
  is unchanged.
* **Rollout.** The review UI (job page, preview) goes with the VPS update;
  the units go with 0.11.0 on the PCs. Either order works (no field
  changed on the wire). Until a holder runs 0.11.0 its clips draw the old
  capitals, which João accepted, so no render feature routes the units.
  The look is not a render input (§36), so delivered clips are not
  flagged; "Salvar e reprocessar" on a 0.11.0 PC redraws one. (A clip
  0.10.0 rendered but had not uploaded when the PC was updated is
  uploaded as it is: its sidecar's inputs still match.)
* **The overlay preview in fullscreen.** The browser's own fullscreen
  shows only the `<video>`, without the preview layer over it. The
  picture, the layer **and the page's control bar** now sit in one
  container, `#player-frame`, which is what goes fullscreen
  (`js/player_fullscreen.js`): a ⛶ button at the end of the control bar,
  the **`f`** key (in the shortcuts box; nothing else on the page or in
  the player uses it, and browsers give a bare `f` no page action), and a
  double-click on the picture (the page's own handler, the browser's
  default prevented). When the video still becomes
  `document.fullscreenElement` (its own button: Firefox has no
  `controlsList`), the page leaves that fullscreen and asks for the
  container's at once; over the container's own fullscreen, leaving it is
  enough. Where supported, `controlslist="nofullscreen"` hides the native
  button. In fullscreen the picture fills the screen above the control
  bar, the layer is placed from the video's size exactly as on the page
  (`overlay_preview.js` and `render_options.js` follow the video's
  resizes), the marks' keys and nudges work (read on the document), and
  Esc leaves.
* **Not in the brief, decided here:** the control bar goes fullscreen
  with the picture (the brief's "player and overlay layer"): the button,
  the time and the cut bar stay usable there. A double-click opens the
  page's fullscreen itself, so the swap is rarely needed. Browsers allow
  fullscreen only shortly after a click or a key, and the swap's request
  comes after the browser's own; **if it is refused** the page does not
  leave the reviewer in the video's fullscreen without the overlay: it
  has already left it, and a note says "A tela cheia do próprio vídeo não
  mostra o overlay. Use o botão ⛶ embaixo do vídeo ou a tecla f." Without
  the Fullscreen API on elements the button is hidden and `f` does
  nothing. The `f` line and the button appear only with a proxy (no
  player, nothing to put in fullscreen).
* **Not checked**: a real browser (Firefox: whether the swap's request is
  allowed right after the video's own fullscreen, and whether its
  double-click still opens the video's fullscreen after the page's
  handler; both end in the container or the note), only Node on stand-ins
  and the page's HTML; the units drawn on a worker PC (Windows Pillow
  reading the TTF; CI draws them on Linux with Pillow and ffmpeg 9.0).

## 48. Lowercase unit in the result line (LIVESTACK-78, 2026-12-03)

§47 left the result line in Bebas capitals, so a Tração clip read
"11,32 M" (brief "23 — Lowercase unit in the result line"). Installer
0.11.1; **no contract change, no migration, no new render feature**.

* **The split comes before the capitals.** `result_runs`
  (`worker/overlay_result.py`) used to capitalise the whole line and only
  then split the time's unit off, so the configured case was lost. It now
  splits the line as sent; a time's unit (the run after its number, in
  the first part and after the "→") is kept **as typed** ("m", "s",
  "seg"; a unit typed "S" stays "S"), and every other word is
  capitalised as before ("4 CONES", "PASSOU", "NÃO PASSOU"). A line
  without a unit, and a verdict line, look exactly as before.
* **How the unit is drawn.** In the units' font (Roboto Condensed Medium,
  `unit_font`, as the clock's unit since §47), **muted** like the clock's,
  **without letter-spacing** (the clock's unit has none either; the
  line's `--tracking-row`, 0.02 em, is Bebas Neue's), after the same
  ordinary space as before, on the line's baseline. A `TextRun` carries
  `in_unit_font`; `font_for_run` (`worker/overlay_text.py`) measures and
  draws such a run in Roboto Condensed, so the pill is as wide as what is
  drawn and the shrink and the cut work as before (a cut that ends in the
  unit puts its "…" in Roboto Condensed, which has it).
* **Its size: 0.75 of the line** (`UNIT_SIZE_RATIO`,
  `worker/overlay_text.py`; was 0.65 for the Bebas capital): 22.5 px
  beside the line's 30 px. At the clock's 0.7 the "s" beside 30 px digits
  looked thin and lost; at 0.75 its x-height is about 57 % of the Bebas
  digits' height (the clock's, 53 %), and at 0.8 it began to compete with
  the digits. Proposed on the golden images for João (0.65, 0.7 and 0.8
  tried); changing it is that constant and the `0.75em` in `.ovl-unit`
  (`review_ui/static/css/overlay_preview.css`).
* **Colour: muted**, as the brief asks ("same muted colour"). Before, the
  result line's small capital was in the **text** colour (§36, §47), so
  this is a change of colour too; going back is `muted=True` in
  `_word_runs` and `color` in `.ovl-unit`.
* **The previews** (job page and the Settings configurator, both through
  `resultParts` in `js/overlay_preview.js`) split the same way and draw
  `.ovl-unit` in Roboto Condensed 500, muted, no letter-spacing, at
  0.75em. A test runs the same lines through the worker and `resultParts`
  in Node and checks they pick the same units. The split rule has no
  shared vectors file (`tests/fixtures/pass_clock/vectors.json` holds
  times and when the result shows, not result lines), so none changed.
* **Golden images** (`tests/worker/golden/`): the four result cases
  (`overlay-result-{clean,cones,cones-gates,long}-1080p.png`), the frozen
  clock (`overlay-clock-frozen-1080p.png`) and the two vertical framings
  (`overlay-clock-vertical-{bars,blurred}-1080p.png`) changed only inside
  the result pill; a new case, `overlay-result-tracao-1080p.png` (invented
  car 31, "11,32 m"), shows the lowercase "m". Every other golden image is
  unchanged, pixel for pixel.
* **Rollout.** The previews go with the VPS update; the clips with 0.11.1
  on the PCs. Until a holder runs 0.11.1 its clips draw the old capital
  unit, which the brief accepts, so no render feature routes it; as in
  §47 the look is not a render input, and "Salvar e reprocessar" on a
  0.11.1 PC redraws a clip.
* **Not checked**: the previews in a real browser (only Node on the parts
  and the stylesheet's text), and the unit drawn on a worker PC (CI draws
  it on Linux with Pillow and ffmpeg 9.0).

## 49. The layout engine: overlays from a layout file (LIVESTACK-80, 2026-12-05)

Every overlay element was worker code written for it (Pillow) with a
JavaScript twin for the previews; a change as small as a lowercase unit
needed both, new golden images and an installer on every PC (§47, §48).
Brief "24 — Layout engine (flex worker)": the worker becomes a general
renderer, *render video X, with cuts Y, drawing overlays with the data Z,
in the layout A*. This is its first part (PR 1): the engine, and today's
look written as the first layout file. Installer 0.12.0; **no contract
change, no migration**; one new render feature that nothing requires yet.
Layouts as VPS configuration, server-drawn previews and the end of the
JavaScript twin are LIVESTACK-81.

* **Where it is.** `shared/layout_engine/` (its README says where to start
  reading). The format, for people who write layouts, is
  [layouts.md](layouts.md); this section is the decisions.
* **Acceptance: not one pixel changed.** Every golden image drawn with
  Pillow is reproduced byte for byte, every channel, alpha included
  (`tests/worker/test_first_layout_goldens.py`; the older golden tests
  keep their tolerance beside it). The two frames of a vertical video go
  through ffmpeg's scaler and blur and keep their tolerance; they were
  byte-identical too where this was developed. Before the old drawing
  code was deleted, both were run side by side on about 2 000 random
  overlays (names, results, clocks, speeds; 1080, 720 and 2160 lines,
  608 px wide): every picture identical. The frame-exact tests with the
  real ffmpeg pass with their expectations untouched.
* **The four steps.** resolve (which elements show for this data, with
  what content) → measure → place → draw, each filling in the same tree
  of nodes (`nodes.py`). Sizes stay fractions and are rounded only where
  something is drawn, exactly where the old code rounded; that, and
  adding widths in drawing order, is what made the pictures identical.
* **The vocabulary** is the brief's: box, group, text (runs), image,
  clock; lengths in `px`, `%w`, `%h`, `em`; placement of an anchor point
  on a point of the canvas, a safe area or another element; stacks whose
  hidden children take no room; overflow `shrink` / `ellipsis` / `wrap`;
  bindings with named transforms (no expressions); conditions
  present / absent / true / false / equals with all / any; windows with
  named moments; `fade` and `slide`; theme tokens. All of it is in the
  engine and tested, though today's look uses no image, no transition,
  no window end, no count-down, no `%` and no wrap.
* **Three things today's look needed that the brief did not list**, each
  added to the format rather than special-cased in code:
  * **overrides**: fields of an element that take another value while a
    condition holds. The name pill is padded 8 px on the left beside the
    car chip, 20 px without one, and 8 px on the right when it holds
    only the chip; no static padding and gap gives all three.
  * **the arrow run**: the result line's "→" is a shape (Bebas Neue has
    no such glyph, §32), with its proportions in the layout.
  * **"the first moment that exists"**: a window's moment may be a list.
    The result line appears at `clock-digits.freeze`, else at
    `marks.result`, else it is on from the start: one element instead of
    three copies with conditions.
* **Hidden without a condition.** A text with no runs left, an image
  whose data names none, a clock without its start moment, and a box
  whose children are all hidden are not drawn; an element placed on a
  hidden element is hidden too (the speed under the clock). The first
  layout needs only one `show` (the lower third, for "Sem tarja").
* **Timing is top-level.** Only a top-level element has windows, a place
  and a z-order. The result line is therefore its own element, placed
  under the lower third's safe-area corner, not a child of the stack: it
  is what the old code did (the name and role pills never move).
* **Layers.** Neighbours in drawing order with the same windows and no
  transition are merged into one PNG. A layer on for the whole clip is a
  frame-sized picture laid with the step the render always had
  (`overlay=x=0:y=main_h-overlay_h`, no time test), so a clip without
  timed parts has **the same ffmpeg command as before**; any other layer
  is cut to an even box, as the clock's, the result's and the speed's
  pictures already were. Files are `<job>.<id of the first element>.png`:
  `.lower-third.png` (was `.overlay.png`), `.clock.png`, `.result.png`,
  `.speed.png`.
* **Time.** Whole microseconds of the source video, each time rounded on
  its own (`shared.pass_clock`), in Python and in ffmpeg's expressions
  alike. So **the data document's marks are seconds of the source video,
  with the cut given beside them**, not clip seconds as the brief's draft
  said: subtracting the cut-in as floats first can move a mark by a
  microsecond and a pill by a frame (the vectors file has such cases).
  One form serves every window, `gte(round(t*1000000)±N,0)`; the result
  at the clock's stop used to compare the elapsed time with the official
  time instead, which is the same frames written differently.
* **The clock** counts up or down in units of its last decimal, stops at
  a count or at a moment, and is written in seconds or minutes
  (`clock_face.py`). Counting up to an official time it agrees with every
  case of `tests/fixtures/pass_clock/vectors.json`. Its box is sized as
  the old one was: a digit slot is a "0" plus the letter spacing, and
  the digits end before the last slot's spacing. The expression clamps
  the count at 0, so a clock shown before its start waits on its first
  value.
* **Fades and slides** are worked on in a region: the region is cut out
  of the frame, the layer is laid on a copy (at its sliding position,
  with its clock's digits), the copy is mixed with the untouched region
  by the alpha, and the result is put back. No per-frame images; exact
  to the frame (checked with the real ffmpeg: the frames at each edge, a
  fade's midpoint, a slide's position on every frame). A slide moves in
  steps of 2 px, as ffmpeg places pictures on 4:2:0 video.
* **The data document** (`data_document.py`, version 1) is built by the
  worker from today's task fields (`worker/overlay_data.py`), since the
  orchestrator still sends those. The result arrives as one written
  line, so the worker splits it into parts (value with unit, text,
  separator, arrow: `worker/overlay_result_parts.py`, the old split
  rule); the structured result of the brief (value, penalties as a
  list, verdict) comes with LIVESTACK-81 as additive fields. What a
  general video carries (never a car, a result, a clock or a speed) is
  decided when the document is built, not in the layout. `event.logo`
  and `team.logo` are there for the image element; nothing fills them yet.
* **Theme.** `ardosia.theme.json` holds the tokens the layout names,
  under BajaOvrLay's own names where they come from its tokens.css. The
  CSS stays vendored (the review UI's preview still draws from its
  copy); a test holds every shared token to the CSS's value
  (`tools/overlay_theme_css.py`, the old parser, now only for that). The
  clip's own numbers (80 px clock in a 103 px pill, the units' 0.7 and
  0.75) are tokens of the theme without a CSS counterpart.
* **Assets** are named by content hash (`sha256:…`) and, for now, found
  in the worker's theme folder by hashing its files
  (`assets.FolderAssets`). A store that downloads and caches takes its
  place in LIVESTACK-81; nothing else changes.
* **Versions.** A layout says which engine version it needs; this engine
  runs version 1 and refuses any other, when the layout is read and
  again when it is rendered. A worker declares `layout_engine_1` (one
  render feature per version). `overlay_theme_version` in the
  render-inputs report is now the SHA-256 of the layout file followed by
  the theme file (it was tokens.css's): still "which look this worker
  draws", and it changes once for every clip with this release.
* **Pillow** is an extra of `shared` (`shared[drawing]`), which the
  worker asks for. `shared.ffmpeg` imports only the engine's
  command-building modules, and a test checks that importing it does not
  import Pillow, so the orchestrator's and the review UI's images are
  unchanged.
* **Deleted**: `worker/overlay.py`, `overlay_arrow.py`, `overlay_clock.py`,
  `overlay_draw.py`, `overlay_result.py`, `overlay_speed.py`,
  `overlay_text.py`, `overlay_tokens.py`, `shared/ffmpeg_clock.py` and
  `shared/ffmpeg_timed_result.py`. Their tests were kept with their
  expectations and now ask the engine (`tests/worker/overlay_parts.py`).
  The review UI's JavaScript preview is untouched.
* **Rollout.** 0.12.0 on the PCs; the VPS needs nothing (no contract
  change, and its images do not use the engine yet). A 0.11.1 PC and a
  0.12.0 PC draw the same picture, so the order does not matter.
* **Not checked**: the frozen 0.12.0 worker drawing a clip on a Windows
  PC (CI builds the installer and runs its checks; the pictures are
  compared on Linux), and render time on real footage (a clip without
  transitions runs the same ffmpeg steps as before).

## 50. The result from whichever column has a value (LIVESTACK-89, 2026-12-05)

This was merged before §49 (the layout engine, #39), which was already
written as §49 when this one was opened, so this took §50.

In **Tração** a run has either a **time** (the car completed the course,
column "Tempo") or a **distance** (it stopped on the way, column
"Distância"), in two columns of the same table; the other one is empty
for that run. A result read one column, so a Tração clip showed the
distance ("11,32 m", §48) and a run that finished showed nothing (brief
"29 — Result from whichever column has a value"). Contract 2.19.0;
**VPS only: no worker change, no installer, no migration, no new render
feature.**

* **Configuration**: a number `result` block may have **`or`**, a list of
  alternatives tried in order when the main column has no value for the
  run. Each has its own `column` and may have `unit`, `decimals`,
  `penalties`, `corrected_column` and `extra`, meaning what they mean in
  the main block (`orchestrator/domain/pass_results_config_alternatives.py`).
  Tração:

  ```jsonc
  "TRA": {
    "show_by_default": true,
    "result": {
      "column": "Tempo", "unit": "s", "decimals": 2,       // the run finished: "23,03 s"
      "or": [
        {"column": "Distância", "unit": "m", "decimals": 2} // it stopped: "15,81 m"
      ]
    }
  }
  ```

* **Which column is shown**: the first of (main, then each alternative in
  the order written) whose column **has a value** for the run, and the
  whole line is that column's: its unit and decimals, its penalties, its
  corrected column, its extras. The main block's are not mixed into an
  alternative's line. With a value in both, the main column wins.
* **"Has no value"** is exactly what "no result yet" already meant for a
  column (§32: `null`, dashes of any length, empty, "SPOILERS", "?"), and
  a passagem past that column's list (`no_such_run`). Everything else
  **stops the search and is the answer**: a value that is there but is
  not a number (`not_a_number`), a column the table does not have
  (`column_missing`), a car not in the table. A judge's typo in "Tempo"
  must be seen, not papered over by the distance; a misspelt alternative
  in Settings must not look like "no result yet" forever. An alternative
  is only looked at when it is needed, so its problems never touch a run
  the main column answers.
* **None has a value**: the answer is the main column's, word for word
  what a result without `or` gives ("no result yet", or "no such run"
  past the list). So the hold (§38) waits until either column gets its
  value and releases on the first fetch that sees it, and the outdated
  flag (§25, §32) works on the text as always: a result entered late in
  either column flags the clip, and so does a value moving from one
  column to the other (a time entered for a run delivered with its
  distance: "15,81 m" → "24,50 s").
* **Refused** on save (and beside the field in the form), each with a
  pt-BR sentence (`review_ui/catalog/result_alternatives.py`):
  `or` next to `verdict` (`not_with_verdict`: a word is read another
  way); a `verdict` inside an alternative (`alternative_with_verdict`);
  an empty `or` (`no_alternatives`: leave the key out); more than **3**
  (`too_many`); an alternative repeating the main column or an earlier
  alternative's (`same_column`: it is tried only when that very column is
  empty, so it could never be shown); unknown keys in an alternative, the
  timing keys included (when the line appears is said once, in the main
  block, and applies whichever column gives the value); and `or` in a
  prova with a **`clock`** block (`alternatives_not_with_clock`: the
  clock counts up to one column's time, §33, and a run whose value is in
  another column has no time to stop on). `or` works with
  `seconds_before_end` and `from_mark` (§45).
* **One function still**: all of it is inside `build_pass_text`
  (`orchestrator/domain/pass_text.py`), so the job page, "Testar", the
  render task, the hold, the render inputs and the "results changed"
  sentence agree without a change of their own. The worker gets a text
  as before.
* **"Testar" names the column**: for a result with alternatives the
  answer carries `result_column`, and "Testar" and the form's preview
  write it in front of the line, "Tempo: 23,03 s" / "Distância: 15,81 m"
  (the admin is checking which column was used; the line alone does not
  say). The preview's pill, the job page and the clip show the line
  without it. A result with one column names none, so nothing changes
  there.
* **The form** (§46): "Resultado na tarja → Número" has **"Se estiver
  vazio, usar:"**, rows with a column picker (the table's real columns),
  unit and decimals, "Adicionar coluna alternativa" and "Remover"
  (`review_ui/static/js/results_config_alternative_fields.js`). Removing
  the last row removes the `or` key; "add" is switched off at three rows
  and in a prova with a clock, where the hint says why (rows already
  there stay, so they can be removed); choosing "Passou / não passou"
  drops the rows with the other number-only keys. An alternative's
  `penalties`, `corrected_column` and `extra` have no fields: the form
  keeps them and lists them under "Só no JSON". A configuration with
  `or` goes through the form unchanged.
* **Code**: the extras' check moved to `pass_results_config_extras.py`
  (shared by the result and its alternatives), and the unit and column
  length limits to `pass_results_config_values.py`. `build_pass_text`
  writes the main block as an alternative (`columns_to_read`) so one
  function builds the line for whichever column has the value.
* **Rollout**: update the VPS (orchestrator and review UI together),
  paste the Tração block above into Settings (or add the row in the
  form), "Testar" a finished run and an unfinished one. Clips already
  delivered for runs that finished had no line; they are flagged "no
  longer matches" once the configuration reads their time (as long as
  the table is still fetched, §32), and reprocessing stays the
  reviewer's decision (§25).
* **Not checked**: **the results API's real answer for the Tração table
  was not seen.** The fixture `tests/fixtures/results_api/26SU_TRA.json`
  was built by hand from the values on the 2026 SU results page, in the
  shape of `26SU_MAN.json` (list columns, `null` for an empty slot,
  `display` skipping it). If the API writes an empty slot another way
  that already means "no result" (a dash, an empty text), it falls
  through the same; if it writes something else (a `0`, a word), that
  run would show the wrong column or `not_a_number`, and "Testar" shows
  the car's row to tell. The column names "Tempo" and "Distância" are as
  the results page writes them; the form's picker lists the real ones.
  The form was drawn once in headless Chrome on a stand-in page (rows,
  add, remove), not on the real Settings page.

## 51. Discard after processing, and the clip withdrawn from the studio (LIVESTACK-90, 2026-12-06)

Section 49 is still left free for the open pull request #39.

While reviewing, João found that a video already rendered and delivered
was one that should have been discarded, and the job page had no way to
do it: "Descartar" existed only before the render (brief "30 — Discard
after processing"). His choice: the discard is allowed, with a notice
that the clip was already delivered, and the clip is pulled from the
studio PC too. Contract 2.20.0, migration 0024, render feature
`withdraw_clip`. **It ships in installer 0.12.0 (PR #39 sets the number);
only the studio PC needs the new worker for the withdrawal.**

* **Discard from the processed states.** `discard` is accepted from
  `claimed`, `uploaded`, `delivered` and `done` as well (the states
  `reprocess` is accepted from; `shared.state_machine.DISCARDABLE_STATES`).
  As for any discard: every lease is revoked, the outbox file is removed,
  the raws stay for the grace period (§22), and the video no longer
  counts for its car's passagens, so the number is free again.
* **The acknowledgement.** "A clip of this video is, or may be, in the
  studio" is the same as "the job has a clip version" (a version is
  recorded when a clip reaches the outbox or the studio). `GET /jobs/{id}`
  says so (`Job.clip_may_be_in_studio`), and a discard of such a job is
  refused with 422 `validation_error` (`details.field` and the sentence
  name the field) unless it carries `acknowledge_delivered_clip: true`, so
  a script cannot do it by accident. A video only being rendered for the
  first time has no version and needs nothing. The rule looks at the
  versions, not at the state: a job back at `ready` or `claimed` after a
  reprocess still has version 1 in the studio, so it needs the
  acknowledgement too, and its version 1 is withdrawn.
* **The notice.** The job page's "Descartar" asks through the browser's
  own confirm box, which is drawn over the page, so nothing on the page
  moves. For a delivered clip the question is the notice
  (`script.confirm_discard_delivered`): the clip was already delivered; it
  leaves the studio's list and folder; what playout already loaded or
  aired cannot be undone. Only after it is confirmed does the script send
  the acknowledgement (`js/review_form.js`, `discardQuestion`,
  `discardBody`).
* **Asking the studio.** The discard stamps the job
  (`clip_withdrawal_requested_at`). From then on the answer to every
  heartbeat of the studio lists it in `clips_to_withdraw`, next to
  `deletable_job_ids`: the job, the relative paths its versions were
  delivered under (the first name, each `-vN`, the studio's own name for
  the current clip) and the SHA-256 of every version
  (`orchestrator/domain/clip_withdrawal.py`). Only a studio that declared
  the feature gets the field; for every other worker it is left out of
  the answer, like `role`.
* **The safety rule.** The studio deletes a file, and takes its line out
  of `latest.m3u` and the index, **only when the file's SHA-256 is one of
  the listed hashes**. The paths only say where to look. The same path
  may by now hold another video's clip (the reviewer discards the wrong
  video, then gives its passagem to the right one, delivered to the same
  name): that file has other content and stays, with its playlist line.
  The same holds for `-v2` names and for `geral/`. The studio also looks
  at every `-vN` name beside a listed one, because a locked file makes it
  store a clip under the next free name. The check and the deletion
  happen under the lock that places clips
  (`ClipPlacer.delete_if_content_is_one_of`), so a clip being placed at
  that moment is never the one deleted. On its side the orchestrator
  never lists a hash that is also a clip version of a job that is not
  discarded (two jobs of the same raw, reviewed the same way, can render
  the same bytes).
* **A clip on air.** A matching file leaves the playlist at once. Its
  deletion fails while a program holds it open (Windows); the studio then
  confirms nothing, so the clip is listed again on the next beat and the
  deletion is tried again. The studio keeps no list of its own. A file
  that cannot even be read is treated as unknown content: kept, tried
  again.
* **The confirmation.** When nothing of the clip is left (deleted now,
  deleted earlier, or never arrived) the studio calls `POST
  /jobs/{id}/clip-withdrawn` with the names it deleted. The orchestrator
  stamps `clip_withdrawn_at`, writes a `clip_withdrawn` event and stops
  listing the job. `Job.studio_withdrawal` is `pending` or `withdrawn`,
  and the job page says "Aguardando o estúdio retirar o clipe…" or "Clipe
  retirado do estúdio … às 14:02".
* **A studio that was not updated.** A worker before 0.12.0 does not
  declare `withdraw_clip`, is sent nothing new, and keeps the clip. While
  a withdrawal is pending and no studio declares the feature,
  `studio_withdrawal.studio_needs_update` is true and the job page adds
  "O PC do estúdio precisa ser atualizado para retirar o clipe". The
  worker-feature mechanism (§29) was used rather than the version number:
  it is what the orchestrator already stores on every beat. "No studio
  declares it" rather than "one does not": a studio PC registered twice
  leaves an old entry that never beats again.
* **A clip that lands after the discard.** A worker may be pushing the
  clip to the studio at the very moment of the discard. The studio's ACK
  is refused as before (409, the job stays discarded), but the clip it
  names is recorded as a version and the withdrawal is opened, or opened
  again if the studio had already confirmed an earlier one
  (`withdraw_clip_that_arrived_after_discard`), so that file is asked
  back too.
* **Restore.** "Restaurar" on a video discarded from `claimed`,
  `uploaded`, `delivered` or `done` sends it to `ready`
  (`shared.state_machine.restore_target_for`): its outbox file is gone
  and the studio copy was withdrawn, so it is rendered and delivered
  again with the same review data, as the next clip version. The
  withdrawal is dropped (both columns cleared); a clip the studio had not
  withdrawn yet is replaced by the new delivery, as after a reprocess.
  The raw rule is unchanged (409 `raw_unavailable`). Restore from the
  earlier states is unchanged, except that a job restored to `ready` now
  says at once when no holder can render it (`waiting_reason`).
* **Left alone**: the playout program (a clip it already loaded keeps
  playing; nothing tells OBS to unload it), and the master's archive
  copies: the archive is not playout. The master stops being offered the
  unarchived versions of a discarded job, as before.
* **Rollout**: update the VPS first (orchestrator and review UI
  together; migration 0024 runs at start and asks for nothing: old jobs
  have both columns empty). Discards after processing work from then on.
  Clips are withdrawn once the studio PC runs 0.12.0; until then the job
  page says the studio needs the update, and a discard made meanwhile is
  withdrawn on the studio's first heartbeat after it.
* **Decisions taken** (the brief flags them for João): discard exists
  from all four processed states, as the brief says, not only from
  `delivered`/`done`; the notice's wording is in
  `review_ui/catalog/discard_after_processing.py`. One more, taken
  because the alternative leaves a hole: the acknowledgement and the
  withdrawal follow the clip versions, so they also apply to a discard
  from `ready` or `failed` of a job reprocessed after a delivery, which
  until now was accepted silently and left the clip in the studio.
* **Not checked**: a real Windows studio PC with a clip held open by OBS
  or VLC. The locked-file behaviour is tested with a stand-in that
  refuses to delete "open" files, as the placement tests do (§24); on
  Linux an open file can be deleted. In particular it is assumed that a
  file open for playing can still be **read** to check its hash (players
  open with shared reading); if one cannot, it is kept and tried again,
  never deleted blind. The notice was not seen in a real browser: the
  script's two functions run in Node and the page's marker is checked in
  the HTML. A fleet with more than one live studio PC is not handled
  apart: the first confirmation closes the withdrawal (the pipeline
  expects one studio, §7).

## 52. WhatsApp through the gateway (LIVESTACK-83, 2026-12-05)

The Baja Bot account is going to serve more than this pipeline (the
coordination bot first), and Evolution has one webhook. A small always-on
service, the **WhatsApp gateway**, now owns the account: Evolution's
webhook points at it for good, it passes each event to the service its
routes name, and it sends texts and reactions for them (brief "27 —
WhatsApp gateway"). Its code is in `jbresolin/bajabot`, folder `gateway/`;
the base stack (`jbresolin/baja-vps`) runs it. This pipeline is its service
`video-pipeline`. **The contract between the two is `docs/whatsapp-gateway.md`.**
Contract 2.21.0 (additive); no migration, no worker or installer change.

* **Two modes for one release.** With `BVP_WHATSAPP_GATEWAY_URL` and
  `BVP_WHATSAPP_GATEWAY_TOKEN` set the orchestrator is in **gateway mode**;
  with neither it is in **direct mode** and talks to Evolution exactly as
  before. One of the two alone, or neither together with no Evolution key,
  stops the start with the variable named (`config.check_whatsapp_mode`).
  An empty value counts as unset, because compose passes unset variables
  as empty. **Direct mode is to be removed after the first event on the
  gateway**: `clients/evolution.py`, the webhook half of `stack_ctl.py`,
  `check_evolution_state`/`check_webhook`, and the `BVP_EVOLUTION_*`
  settings.
* **One client interface.** `clients/whatsapp.py` holds `WhatsAppClient`
  (send a text, send a text and report why not, send a reaction, the
  Settings status) and `context.whatsapp` is one of its two
  implementations: `WhatsAppGatewayClient` or the old `EvolutionClient`.
  `context.evolution` is gone; nothing outside `app.build_whatsapp_client`
  knows the mode.
* **Intake is unchanged.** The gateway forwards Evolution's body byte for
  byte to the same route with the same `X-Webhook-Secret`, so the parser,
  the duplicate check and the replies are the same code. The route only
  logs the gateway's `X-Gateway-Delivery-Id` and `X-Gateway-Route`.
* **Media does not go through the gateway.** The orchestrator has always
  downloaded the encrypted file from the WhatsApp CDN itself, with the
  address and keys in the webhook body (§15); that is not an Evolution call,
  so the gateway has no media endpoint. Evolution's own media call
  (`getBase64FromMediaMessage`) loads the whole file into memory and was
  never an option for 2 GB documents.
* **In gateway mode the orchestrator holds no Evolution key** and does not
  know the instance's name. `BVP_EVOLUTION_API_KEY` became optional
  (required only in direct mode). The Settings secrets list shows
  `BVP_WHATSAPP_GATEWAY_TOKEN` instead of it.
* **Failed sends keep their reasons.** The gateway answers a failed send
  with 502 and `{"error": {"code", "message", "evolution_status"}}`; the
  client passes `message` on as the reason (`gateway: Evolution answered
  HTTP 500: … (evolution_refused)`), so the welcome banner and the
  `welcome_failed` event still carry Evolution's own words. A gateway that
  does not answer reads `gateway did not answer: …`. As before, a failed
  reply never fails intake.
* **Settings status** (`SettingsStatus`). `evolution` now means "the
  WhatsApp session": in gateway mode its `state`, `instance` and `error`
  come from the gateway's `GET /status` (its `unknown` is shown as no
  state, with the gateway's reason) and `webhook_url`/`webhook_enabled`
  are null, because the webhook is the gateway's. New
  `whatsapp_gateway: WhatsAppGatewayStatus | null` (null in direct mode):
  the service's name and state (`up`/`down`), when the session's state last
  changed, and the last successful delivery. The page shows "WhatsApp (pelo
  gateway, …)", "desde …", and "Serviço … no gateway: Recebendo mensagens |
  Parado: as mensagens não chegam · última mensagem entregue: …" in place
  of the webhook line. The gateway's status is up to a minute old (it asks
  Evolution once a minute); direct mode asked Evolution on every page load.
* **`up.sh` / `down.sh` / smoke test follow the same switch**
  (`BVP_WHATSAPP_GATEWAY_URL` in `.env`). Gateway mode: `up.sh` sets the
  service **up** at the gateway (`PUT /services/video-pipeline/state`) after
  the routes are installed, `down.sh` sets it **down** first, and the smoke
  test reads `GET /status` (the gateway answers, the session is `open`, the
  service is up and forwards to `bvp-orchestrator`). They never read or set
  Evolution's webhook. From the host the gateway is reached at
  `WHATSAPP_GATEWAY_URL` (the base Caddy's tailnet listener, port 8082),
  and the token goes to curl through a header file, never on a command line.
* **What "down" means is unchanged**: between `down.sh` and the next
  `up.sh` the bot does not answer videos. The gateway drops the service's
  messages (logged there as `service_down`) and keeps none.
* **Behaviour that does change in gateway mode:**
  * A delivery the orchestrator refuses is retried by the gateway for about
    **two minutes** (2 s doubling to 30 s), not by Evolution for ~20
    minutes. The one place this shows: a video refused with 413
    `inbox_full` has two minutes for space to appear instead of twenty. The
    sender is told to resend either way. The window is the service's
    `retry` block in the gateway's `config.yaml`, if a longer one is wanted.
  * A retried delivery can arrive after a later event (an edit before the
    message it edits). The first attempt is made in order.
  * If the gateway restarts while a delivery is waiting to retry, that
    event is lost (logged there as `abandoned`). While the gateway is down
    Evolution retries its webhook for ~20 minutes, as it did for us.
* **Tests.** The harness's fake Evolution has a gateway twin
  (`testing/fake_whatsapp_gateway.py`) that implements the contract in
  front of the same fake Evolution; `build_harness(..., whatsapp_mode=
  GATEWAY_MODE)` wires it. `tests/orchestrator/conftest.py` runs every
  harness test of the WhatsApp-related files (intake with the media
  download, bot replies and reactions, duplicates, vertical reply, welcome,
  notes, sender messages, Settings, end to end) once per mode;
  `test_whatsapp_gateway_mode.py` covers the switch, each failure and the
  status block; `tests/review_ui/test_admin_settings_whatsapp_status.py`
  the page; `tests/infra/test_whatsapp_gateway_mode.py` the scripts.
* **Shared package.** `shared/models/api_operations.py` gained
  `WhatsAppGatewayStatus` and the nullable `SettingsStatus.whatsapp_gateway`
  (read by clients, so older review UIs ignore it), and
  `shared/testing/credentials.py` one placeholder. Nothing else in `shared`
  or the worker changed.
* **Tailnet.** Port 8082 on the staging VPS is the gateway's status/admin
  listener, admins only. `infra/tailnet/acl.hujson` grants nothing new; its
  tests now also deny 8082 to workers and the studio. João's shared-in
  personal devices need `tcp:8082` added to their grant to read it.
* **Switch-over and going back**: `infra/vps/README.md` §8 (the pipeline's
  side) and the base stack's README §7.2 (the whole sequence).
* **Checked by hand once, not by any test**: the real gateway process
  (bajabot `gateway/` at 0.1.0) and this orchestrator's dev server on one
  machine, with a stand-in for Evolution and for the WhatsApp CDN: a
  document event posted to the gateway was dropped while the service was
  down, delivered once it was up, downloaded and decrypted into a job, its
  ✅ went back out through the gateway with the gateway's key, and the
  Settings status showed the gateway's view. The automated tests on this
  side use the fake gateway only.
* **Not checked**: anything against the real Evolution or a real WhatsApp
  account, the gateway's container image, and the base stack's Caddy
  listener on port 8082 (no Docker or Caddy where this was written).

## 53. Remove background music: the optional music pack (LIVESTACK-87, 2026-12-06)

Trackside clips often carry the PA's music, and a platform may mute or
claim a stream for it. Brief "28 — Remove background music", settled by
João's answers (2026-12-05): go ahead with the Bandit v2 weights (CC
BY-SA 4.0) downloaded by each PC from their published source; **NVIDIA
PCs only**; "Reduzir" stays at −18 dB. Contract 2.22.0, migration 0025,
installer 0.13.0.

* **What the test showed** (João's PC, RTX 5080, six trackside clips):
  only a three-stem model (speech / music / effects) drops the music and
  keeps speech **and** engines and crowd; Bandit v2 was the best by
  measurement and by ear, about 8.5× real time, 3 GB of GPU memory at one
  piece at a time. It is also the only candidate whose weights carry an
  explicit licence.
* **The option per video.** "Música de fundo: manter / reduzir / remover"
  in "Imagem e som" on the job page (`jobs.music`, default `keep`; never
  automatic). `remove` = speech + effects; `reduce` = speech + effects +
  the music stem at `AdminSettings.music_reduce_db` (−18, between −40 and
  −3). The page says the risks in one place: quiet speech under loud
  music can vanish; reduced music can still be recognised by platforms;
  removing lowers the chance of a copyright claim and guarantees nothing.
  **"Sem áudio" wins**, and so does a raw without sound: the render then
  behaves as `keep` and needs no pack (`orchestrator/domain/
  music_removal.py`, the one place that decides it for the task, the
  required features and the recorded inputs).
* **Routing.** A render whose music is reduced or removed requires the
  render feature **`music_removal`** (§29). Unlike the others it is not a
  version: a worker declares it only while its music pack is installed
  and passed its self-test. With holders online but none having the pack,
  `waiting_reason` is "waiting for a holder of the raw that has the music
  removal pack installed…", and the job page offers **"Processar sem
  remover a música"**, which saves `keep` (a save on a `ready` job now
  recomputes the waiting reason at once).
* **Render inputs** (§25): `music` and, for `reduce` only,
  `music_reduce_db` (`RenderInputField` `music`). Recorded *as it
  sounds*: `keep` for a silent clip; the level only when reducing, so a
  new Settings level flags "reduzir" clips and no others; a tenth of a
  decibel is the same level. Inputs from before this read as `keep`.
* **In the render** (`worker/music_pack/clip_audio.py`, called from
  `tasks/process_music.py`): ffmpeg writes the cut's sound as a 48 kHz
  WAV; the pack splits it; ffmpeg adds the stems back as chosen
  (`shared/music_audio.py`, `amix normalize=0`); both are measured with
  ffmpeg's EBU R 128 meter and the result is turned up to the original's
  loudness (never by more than 12 dB, never when one side is silence);
  the final render takes its sound from that file through the same
  `loudnorm` as every clip (`build_final_render_command`,
  `replacement_audio`). The picture path is unchanged, and a clip that
  keeps its music is rendered by the identical command as before.
  **Every failure fails the task** (scope "worker", so another PC with
  the pack may take it): no pack on this PC after all, the separation
  crashed, ran past its time limit, or "succeeded" without writing all
  three stems. There is no fallback to the original sound: that would
  deliver a clip with the music in, silently. The time limit is 180 s to
  start plus four times (clip length ÷ the PC's measured speed).
* **The music pack** (`worker/music_pack/`, start at its README): a
  second Python environment under `<working folder>/music_pack/`, about
  5.4 GB, because the frozen worker cannot import PyTorch. Never part of
  the installer; a PC gets it only when someone presses "Instalar
  remoção de música" on its own page (localhost:8700) or an admin does
  on Admin → Workers. Offered only where `nvidia-smi` shows an NVIDIA GPU
  with 4 GB and driver 570 or newer; otherwise the page says why. Seven
  resumable steps, each recorded when finished (`record.json`): the
  pinned installer tool, the Python environment, PyTorch for CUDA 12.8,
  the other packages, the weights, the licences, a self-test (20 s of
  generated sound through the real script on the GPU, which also measures
  the speed). Problems are pt-BR sentences ("O disco encheu…", "O
  download … foi interrompido … Clique em Reparar"); "Reparar" runs the
  missing steps; a restart half way resumes by itself; an install that
  *failed* waits for a person. A worker update whose pins changed redoes
  the install by itself and does not declare the feature meanwhile.
* **Pinned, never trusted** (`pack.lock.json`, `requirements-*.lock`):
  the installer tool by version and SHA-256, every Python package by
  exact version (the PyPI ones also by hash), the weights by SHA-256.
  A file without a pinned SHA-256 is **not downloaded at all**.
* **Model code**: the Music-Source-Separation-Training implementation of
  Bandit v2 (MIT), vendored in `worker/music_pack/runtime/bandit_v2/`
  with two changes that remove `pytorch_lightning` and `librosa`
  (`VENDORED.md`), run by one script of ours (`separate_stems.py`: WAV
  in, three stems out, 8 s pieces every 2 s, batch size from free GPU
  memory, 1 on small cards, at most 4; deterministic; float32, no mixed
  precision). No dependency on `husher` or `eluate`. The script reads
  the published checkpoint **without running code from it**: PyTorch's
  safe mode first, else a reader that builds only tensor data and turns
  every other class into an inert placeholder. The model is built with
  `fs=48000` explicitly (MSST's copy of the configuration leaves it out
  and would assume 44.1 kHz).
* **Licences and attribution** (João's answer 1): the weights are
  downloaded **unmodified** from Zenodo record 12701995 by each PC and
  are never in this repository, the installer, or a server of ours.
  (a) `THIRD_PARTY_NOTICES.md` at the root, shipped with the worker
  (`runtime/licences/`, a test keeps the two copies equal): model,
  authors, source URL, licence and its URL, "unmodified", and the code's
  notices (Apache-2.0 original, MIT vendored implementation, both texts
  in full); (b) the same attribution on the install screen, on the
  worker's page and on Admin → Workers (`shared/music_pack_notice.py`,
  one text; a test checks it is in the notices word for word), and the
  notices are copied into the pack's folder; (c) "Licenças e créditos
  de terceiros" in the worker page's "Detalhes" (`/licencas`). The
  repository's own licence is not changed.
* **Frota's side of the pack.** Each heartbeat carries
  `music_pack` (state, step, percent, problem, GPU, measured speed); the
  orchestrator stores it on the worker (`workers.music_pack_json`) for
  Frota and Admin → Workers. An admin's request is stored with a fresh id
  (`workers.music_pack_command_json`) and repeated in every heartbeat
  answer until the worker's report names that id, so a lost answer loses
  nothing and a worker never runs a request twice (it keeps the id on
  disk). Refused: a revoked worker, one that never reported a pack
  (before 0.13.0), an install on a PC that reported `unsupported`.
* **Listening before it goes on air.** The clip preview is the check.
  For a clip whose music was reduced or removed, "Ver clipe" has
  **"Ouvir: resultado / original"**: "original" mutes the preview and
  plays the review proxy's sound from the clip's cut-in, kept in step
  (`static/js/clip_listen.js`). Reprocessing with another choice is the
  undo.
* **Deployment order: the VPS first, then the workers** (§29). An
  orchestrator before 2.22.0 answers 400 to a heartbeat carrying
  `music_pack`; a 0.13.0 worker sends it again without the field and
  leaves it out for 5 minutes, as for `render_features`.
* **Decisions not in the brief.**
  * *uv instead of "an embedded Python plus pip"*: one pinned exe that
    downloads a standalone Python, installs from lock files with hash
    checks and keeps a resumable cache.
  * *The buttons are on Admin → Workers, not on Frota.* Frota is
    replaced in place every few seconds and has no forms; the admin page
    already holds the other per-PC actions. Frota shows each PC's state.
  * *"Ouvir original" uses the review proxy*, not a second audio track
    in the preview (the brief's wording): browsers do not switch audio
    tracks reliably, and the proxy is already on the VPS. If the proxy
    was evicted there is no switch.
  * *Loudness is matched before `loudnorm`*, which every clip still goes
    through; the match is capped at +12 dB.
  * *No GPU preference in the scheduler*: with NVIDIA-only packs every
    eligible PC has a GPU. The measured speed is reported and shown, and
    sets the time limit; it does not order the offers.
  * *Two requests the brief lists are absent on purpose*: no CPU lock
    file and no CPU timing paths (João's answer 2). Nothing prevents
    adding them: the script takes `--device cpu`, the GPU check is one
    function, the lock is a file.
* **Not built**: AMD/Intel GPUs; keeping the model loaded between clips
  (each separation starts Python and loads the weights: measure first);
  automatic detection of music; the live programme audio; an estimate on
  the job page of how long a clip will take.
* **Weights pinned in installer 0.13.1 (2026-12-06):** `checkpoint-multi.ckpt`,
  446 680 129 bytes, SHA-256 `abcfccf6…98e64cfc`, from a copy João
  downloaded from the Zenodo record and used in his own test; its MD5
  matches the one Zenodo publishes (`fea28687…3622a3`). A 0.13.0 worker
  still has no pin and refuses the install with the message above.

* **Not checked** (this was written on a machine with no NVIDIA GPU and
  no route to Zenodo or to PyTorch's index):
  * **the real separation was never run**: not the weights, not the GPU,
    not a Windows PC. The script ran end to end on a Linux CPU with
    *random* weights saved in the shape of a Lightning checkpoint (three
    inputs: stereo, mono, shorter than one piece; stems of exactly the
    input's length), which proves the plumbing, not the sound;
  * whether the published checkpoint's weight names match the vendored
    model once "model." is stripped (the loader is strict, so a mismatch
    is a loud failure of the self-test, not a wrong sound);
  * the torch lock has exact versions and **no hashes**
    (`tools/lock_music_pack.py --torch-hashes` adds them);
  * uv creating the environment and installing from PyTorch's index on
    Windows, as the LocalSystem service; `nvidia-smi` being on the
    service's PATH; the minimum driver (570) for the CUDA 12.8 build;
  * the 12 GB free-space requirement and the "about 5.4 GB" on disk;
  * a clip with **no music**, and a **sit-down interview with PA music
    behind it**, the two cases the brief's test could not cover (João
    will try the first; the second may not be available);
  * a clip that is almost only music: with "remover" what is left is
    turned up at most 12 dB by the match, and then by `loudnorm` like any
    quiet clip, so the model's faint leftovers may be audible;
  * "Ouvir: original" in a real browser (the script was run in Node on
    stand-ins).


## 55. Hold a version for review, and roll back to the previous one (LIVESTACK-92, 2026-12-19)

Section 54 is left free for LIVESTACK-91, built at the same time.

Two things João asked for while reviewing videos (brief "32 — Versions:
hold for review, roll back"): a way to process a video normally without
sending it to the studio until someone has watched it, and a way to
remove a version and go back to the one before, even after it was
delivered. Contract 2.24.0, migration 0026 (renumbered at merge if
needed). **No worker changed**: VPS only, any installer.

* **The toggle.** "Marcar para revisão antes de publicar", next to
  "Pronto" and "Salvar e reprocessar", off by default. It is stored on the
  job (`jobs.hold_for_review`) with those two actions only, so every later
  rendering of the video (a reprocess, a restore, a retry) keeps the
  choice until a reviewer unticks it. A plain "Salvar" never changes it.
* **Held = always through the outbox.** A held job's process offer says
  `delivery: outbox` even with the studio online. Every worker version
  already follows that field, so none needed an update. The clip reaches
  the outbox, is recorded as a version as always, and the version is
  marked held (`clip_versions.held_at`). The job is `uploaded`; the
  studio is not offered `deliver` for it (`task_rules._evaluate_deliver`).
  No new job state: the job page and the queue say "aguardando revisão
  para publicar" from `Job.held_version`.
* **Where a held version is kept**: the VPS outbox (an `uploaded` job's
  outbox copy is never cleaned up), the master's archive (it archives
  every version, held or not), and the rendering worker's kept clip until
  the master has it. So the rendering PC may go away. The job page plays
  the outbox copy through Caddy's reviewer path (`/clip-downloads/…`, the
  same as "Baixar"), full quality; "Ver clipe" (the 480p preview) works
  too when the renderer makes previews.
* **"Publicar"** marks the version published; the studio pulls it like
  any outbox clip, under its usual name (`…-v2.mp4` for a second version).
  If the outbox copy is gone (never expected while held), the copy the
  master archived is brought back first (below). If it is recorded
  nowhere either, the answer is 409 `kept_copy_missing`, the page says so
  in pt-BR, and nothing changes.
* **"Descartar esta versão"** removes the held version (`removal:
  dropped`, who, when) and deletes its outbox copy (the archive keeps its
  own). The job goes back to the version before it, which never stopped
  being on air: state `done`, its clip columns, and the review data that
  made it. A first rendering goes back to `awaiting_review`. A reprocess
  or a discard of a job whose current version is held drops it the same
  way, so no version waits for a "Publicar" that can never come.
* **Review data per version.** At every render claim the job's review
  fields (the form's fields and the team names looked up for the car) are
  snapshot (`jobs.claimed_review_json`), and the version made from that
  claim keeps them (`clip_versions.review_json`) with the reviewer who
  asked for it (`requested_by`). Versions from before this change have
  none: going back to one restores the file, not the review, and the job
  page says so next to the button and in the list.
* **"Voltar para a versão anterior"** is offered when the current version
  is published and finished with (`uploaded`, `delivered` or `done`) and
  an earlier version was not removed. Not for a held version (that is
  "Descartar esta versão"), not with one version left (that is
  "Descartar"), not while a render runs. It needs the same kind of
  acknowledgement as a discard after delivery (the browser's confirm box
  with the notice; `acknowledge_delivered_clip: true`). In one transaction:
  the current version is removed (`removal: rolled_back`, who, when) and
  its withdrawal is requested; the review data goes back; the earlier
  version becomes the job's clip, under the name it should have now (the
  usual naming from the restored review, with its own version number:
  v1 comes back as `enduro-042-p3.mp4`, v2 as `…-v2.mp4`); the job is
  `uploaded`; and that version's bytes are asked back from a kept copy.
  The studio drops the earlier version's file when a newer one arrives
  (§24), so it really has to be delivered again; when it still has it,
  its deliver task finds the same content and just ACKs.
* **Bringing a kept copy back.** `jobs.kept_copy_requested_at` marks the
  job. `upload_clip` (the "Baixar clipe" task, installer 0.7.0) is offered
  for it first, to the master when it archived or keeps that version,
  else to a worker that keeps it; never the studio. Its `upload_url` is
  `POST /jobs/{id}/kept-clip-upload`. The chunks go to
  `returning_clips/<job>.mp4`; when complete, with the right SHA-256, and
  still the version the job wants, the file moves into the outbox and the
  studio's deliver task follows. A copy that arrives for a version no
  longer wanted (another roll back came meanwhile) is refused and never
  reaches the outbox. While no PC keeping it is online, the job page says
  it waits for one (normally the master). It is never rendered again.
* **The studio withdraws the removed version with §51's mechanism**,
  unchanged on the studio: the heartbeat answer's `clips_to_withdraw` now
  also lists, for a job that is not discarded, its removed versions: the
  places to look (first name, `-vN` name, the studio's own name) and only
  their hashes. The version coming back has another hash, so it can never
  be deleted; a hash that is a live version of another job is never
  listed. The studio's `POST …/clip-withdrawn` names no versions, so the
  orchestrator stamps what each answer listed (`withdrawal_listed_at`)
  and a confirmation closes only those: a version removed between the
  answer and the confirmation is listed on the next beat. An older studio
  (no `withdraw_clip`) gets no list, still gets the earlier version
  delivered (which, as a newer clip of the same passagem, also takes the
  removed one off its playlist), and the page says the studio PC needs
  the update to delete the file.
* **History.** "Versões do clipe" on the job page, newest first: number,
  when rendered, by whom, held / publicada / entregue / removida (by
  whom, and whether the studio deleted it), which is current. Version
  numbers only grow: after v3 is removed the next rendering is v4.
  Nothing is ever deleted from the master's archive.
* **The queue**: "Aguardando publicação" (`GET /review/queue?held=true`,
  `JobSummary.held_for_review`) and a badge on the row.
* **Decisions taken** (the brief flags them for João; the conservative
  option each time): "Voltar" is **not** offered for a held version, only
  "Descartar esta versão" (they would do the same thing, and two buttons
  for one action invite mistakes). A held job **is not done**: it keeps
  its passagem (it is a live video of that car, like one being
  rendered), and nothing is sent to the WhatsApp sender for it; in fact
  the pipeline sends the sender nothing on delivery today, so there was
  nothing to hold back.
* **Not handled**: a version that was never delivered (a reprocess came
  before its delivery) becoming current again after "Descartar esta
  versão" is delivered from its kept copy, or, when none is recorded,
  left as current without a delivery. A version's kept copy recorded in
  the archive but missing from the master's disk makes the upload fail
  and the next PC is asked; with none left, the job waits and says so.
* **Not checked**: a real browser (the scripts' two functions run in Node,
  the pages are checked in their HTML), a real Windows studio PC with the
  removed version open in OBS (the §51 behaviour, unchanged), and the
  timing with a real master that archives late.
