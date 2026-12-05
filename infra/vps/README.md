# Baja staging VPS: the pipeline stack

Runbook for the **video pipeline** on the Baja staging VPS: orchestrator,
review UI and the pipeline's own tailnet listener. The stack runs only
around events: `./up.sh` before, `./down.sh` after.
Design context: [`docs/design.md`](../../docs/design.md) §8, §10, §13,
§15, §20. Orchestrator API: `docs/api.md`.

The VPS runs three stacks (design §20):

| Stack | Repo | Runs | Owns |
| --- | --- | --- | --- |
| **Base** | `jbresolin/baja-vps` | always | Caddy (container `caddy`, host 80/443, imports `/srv/caddy/conf.d/*.caddy`), Evolution (`evolution:8080`), the WhatsApp gateway (`whatsapp-gateway:8080`, which owns Evolution's webhook), Postgres, Redis, network `baja-edge`, Evolution's backups and its migration runbook, host basics (swap, journald, ufw) |
| Scoring staging | `baja-sae-brasil-online` | always | its nginx on `baja-edge`, behind the base Caddy |
| **Pipeline** | this folder | around events | orchestrator, review UI, `pipeline-edge` (tailnet Caddy), `conf.d/pipeline.caddy` while up, its service state at the WhatsApp gateway (in the old direct mode: the Evolution instance webhook while up; §8) |

Files in this directory:

| File | What it is |
| --- | --- |
| `docker-compose.yml` | orchestrator + review-ui on `baja-edge`, `pipeline-edge` on `${TAILSCALE_IP}:8080` |
| `Caddyfile.tailnet` | `pipeline-edge`'s config: the worker/studio API and inbox/outbox files (forward_auth) |
| `conf.d/pipeline.caddy` | Template of the public routes for the base Caddy; `up.sh` renders and installs it (§7) |
| `up.sh`, `down.sh` (+ `stack_lib.sh`, `stack_ctl.py`) | Bring the stack up / take it down (§6) |
| `.env.example` | Every variable, with comments. Copy to `.env` |
| `compose-smoke.sh` (+ `smoke_checks.py`) | Smoke test, PASS/FAIL table; `up.sh` runs it last (§11) |
| `backup.sh`, `systemd/baja-backup.{service,timer}`, `restore.md` | Nightly backups of the pipeline's state while it is up (§12) |
| `sqlite_backup.py`, `sqlite_in_orchestrator.sh` | Copy, check and restore the jobs DB, run with the orchestrator image's own SQLite (§12) |
| `clear_event_data.sh` (+ `clear_event_data.py`) | Delete every video and keep the setup, to start an event from scratch (§15) |
| `MONITORING.md` | Pointing an external Prometheus/Grafana at `GET /metrics` |
| `EVENT_DAY.md` | Event-day runbook: T-7, T-1, during, after |

```
             internet                                          tailnet (100.x)
                │ 443                                               │ :8080
  ┌─────────────▼──────────────────── VPS ──────────────────────────▼──────────┐
  │  BASE STACK                                │  PIPELINE STACK (this folder) │
  │  caddy ─ evo/scoring sites                 │                               │
  │    └─ import conf.d/pipeline.caddy ────────┼─► {PIPELINE_DOMAIN}           │
  │         /review*         ─► bvp-review-ui:8001 (its own login page)        │
  │         /proxies/* /thumbs/* ─► forward_auth /auth/media, file_server      │
  │         POST /enroll     ─► bvp-orchestrator:8000                          │
  │  evolution ── instance webhook ───────────►  orchestrator:8000            │
  │  postgres, redis                           │   ▲                           │
  │                                            │   │  network "pipeline"       │
  │            ── network baja-edge ──         │  pipeline-edge (Caddy)  ◄─────┘
  │                                            │   /inbox/* /outbox/* forward_auth
  │                                            │   everything else ─► orchestrator
  └────────────────────────────────────────────┴───────────────────────────────┘
```

## Key decisions (why it looks like this)

* **The pipeline owns its tailnet surface.** `pipeline-edge` is a small Caddy
  in this stack, published only on `${TAILSCALE_IP}:8080`. The base Caddy
  carries only public routes, and it carries ours only between `up.sh` and
  `down.sh`.
* **Public routes are a conf.d snippet, rendered at install time.** The base
  Caddy's environment belongs to the base stack, so the snippet cannot read
  `PIPELINE_DOMAIN` from it. `up.sh` substitutes it with `envsubst` (§7).
* **Containers are named for a shared network.** On `baja-edge` the
  orchestrator and review UI answer as `bvp-orchestrator` and `bvp-review-ui`,
  so a generic `orchestrator` from another stack can never shadow them.
* **WhatsApp follows the stack.** The base stack's WhatsApp gateway owns the
  Baja Bot account; this pipeline is one of its services. `up.sh` sets the
  service **up** at the gateway and `down.sh` sets it **down**. Between
  events the gateway drops the pipeline's messages and the bot does not
  answer videos. That is intended. (§8; the old direct mode, where `up.sh`
  and `down.sh` switch Evolution's webhook themselves, still works for one
  release.)
* **No Evolution key in gateway mode.** The gateway is the only holder of
  the Evolution API key; this stack has a token for the gateway instead. In
  direct mode `up.sh`, `down.sh` and the smoke test use the instance token
  (`BVP_EVOLUTION_API_KEY`), never the global key.
* **Only secrets are edited on the server.** Reviewer logins, WhatsApp
  senders, provas, teams, enrollment tokens and the intake settings are pages
  of the review UI under `/review/admin/` (admins only). Provas and teams come
  from the Baja results API (`https://api.bajasaebrasil.net`) for the event
  set on the Settings page, synced every 6 h; the VPS needs outbound HTTPS to
  it. `.env` keeps the secrets and a few first-start defaults (§3, §4).

---

## 1. What the base stack must provide

This stack does not start without the base stack. `up.sh` checks the first
three items and stops if one is missing:

| Item | Detail |
| --- | --- |
| Network `baja-edge` | External Docker network; Evolution and the base Caddy are on it, and it has internet egress |
| Container `caddy` | Running, config at `/etc/caddy/Caddyfile` with `import /srv/caddy/conf.d/*.caddy`, admin API on its default `localhost:2019` (for `caddy reload`) |
| `/srv/caddy/conf.d/` | Host folder, bind-mounted into `caddy` at the same path. `up.sh` writes `pipeline.caddy` there |
| `/srv/pipeline` in `caddy` | Read-only bind mount of the host's `/srv/pipeline`, by default at the same path (`CADDY_PIPELINE_DIR` otherwise). The base Caddy serves `proxies/` and `thumbs/` from it (after asking the orchestrator, §7). Docker creates an empty root-owned folder if it does not exist yet; §2.1 then fixes the owner |
| WhatsApp gateway (gateway mode, §8) | `whatsapp-gateway:8080` on `baja-edge`, with a service `video-pipeline` in its config that forwards to `http://bvp-orchestrator:8000/intake/evolution-webhook`; its status and service-state routes reachable from the VPS host at `WHATSAPP_GATEWAY_URL` (`http://<TAILSCALE_IP>:8082`) |
| Evolution (direct mode, §8) | `evolution:8080` on `baja-edge`, v2.3.x webhook API; reachable from the VPS host at `EVOLUTION_URL` (`http://<TAILSCALE_IP>:8081`) |
| `baja-edge` subnet | `10.201.0.0/24`, pinned by the base stack; `BVP_TRUSTED_PROXY_CIDRS` names it (§9). This compose declares no subnet for it |

## 2. One-time preparation on the VPS

Run all VPS steps as root (`sudo -i`). Host basics (Docker, swap, journald,
the firewall's public ports) are the base stack's runbook.

### 2.1 Checkout and directories

`/srv/pipeline` is `BVP_DATA_DIR` (design §15). The orchestrator mounts it
read-write; `pipeline-edge` and the base Caddy read-only. The orchestrator and
review-UI images run as **uid/gid 10001**, so the data folders (and the two
optional seed files below) belong to that user (design §17):

```bash
sudo git clone https://github.com/jbresolin/baja-video-pipeline.git /opt/baja
cd /opt/baja/infra/vps
sudo install -d -o 10001 -g 10001 -m 750 /srv/pipeline
sudo install -d -o 10001 -g 10001 /srv/pipeline/{inbox,proxies,thumbs,outbox,originals,previews,requested_clips,db}
sudo mkdir -p /var/lib/baja
sudo apt-get install -y gettext-base     # envsubst, for up.sh (usually already there)
```

Users, teams and the rest live in the orchestrator's database
(`/srv/pipeline/db/bvp.sqlite3`) and are edited on the admin pages. Two old
files are only read on the **first start** (§4): `reviewers.txt` becomes the
users, and `teams.csv` (`BVP_TEAMS_FILE`, `car_number,team_name,school`)
fills the empty teams table. Neither is needed on a new VPS. Both Caddies
run as root inside their containers and read the data folder read-only.

### 2.2 Binding to the Tailscale IP

`ip_nonlocal_bind` lets Docker publish `pipeline-edge` on the Tailscale IP
even if `tailscaled` has not brought the IP up yet at boot. Without it the
publish fails with "cannot assign requested address":

```bash
printf 'net.ipv4.ip_nonlocal_bind=1\n' | sudo tee /etc/sysctl.d/91-baja-pipeline.conf
sudo sysctl --system
```

### 2.3 Inbox as a 25 GiB filesystem (hard cap, design §10)

The inbox gets its own loop-mounted ext4 file, sized = `BVP_INBOX_CAP_GB`.
When it is full, writes fail with ENOSPC inside the inbox only, and the base
stack on the root filesystem keeps working. The soft cap (`BVP_INBOX_HOLD_GB`,
bot asks senders to hold) is the orchestrator's job, see §10. The image file
lives outside `/srv/pipeline`, so no container can see it.

```bash
sudo fallocate -l 25G /var/lib/baja/inbox.img
sudo mkfs.ext4 -m 0 -L baja-inbox /var/lib/baja/inbox.img
echo '/var/lib/baja/inbox.img /srv/pipeline/inbox ext4 loop,noatime,nofail 0 2' | sudo tee -a /etc/fstab
sudo mount /srv/pipeline/inbox
```

Make Docker wait for that mount at boot. The containers bind-mount
`/srv/pipeline` recursively, and they must see the mounted filesystem, not
the empty directory underneath it:

```bash
sudo mkdir -p /etc/systemd/system/docker.service.d
printf '[Unit]\nRequiresMountsFor=/srv/pipeline/inbox\n' | sudo tee /etc/systemd/system/docker.service.d/10-baja-inbox.conf
sudo systemctl daemon-reload
```

Ownership: the freshly mounted filesystem's root belongs to root, so hand
it back to the containers' user (uid/gid 10001, design §17). Without this
the orchestrator cannot write raws, and `compose-smoke.sh` reports
`owner /srv/pipeline/inbox` as FAIL:

```bash
sudo chown 10001:10001 /srv/pipeline/inbox
```

### 2.4 Firewall

Docker-published ports bypass ufw [R14]. `pipeline-edge` publishes only on
the Tailscale IP, so it is unreachable from the internet either way. If the
base stack's ufw policy does not already allow the tailnet interface, add:

```bash
sudo ufw allow in on tailscale0
```

## 3. `.env`

```bash
sudo cp .env.example .env
sudo chmod 600 .env
openssl rand -hex 24      # run once per secret: BVP_WEBHOOK_SECRET, BVP_ADMIN_TOKEN
sudo nano .env            # fill in everything
sudo docker compose config -q     # must print nothing
```

WhatsApp is configured for one of two modes (§8). Gateway mode:
`BVP_WHATSAPP_GATEWAY_URL`, `BVP_WHATSAPP_GATEWAY_TOKEN` (the service's
`token` in the gateway's config) and `WHATSAPP_GATEWAY_URL`. Direct mode:
`EVOLUTION_URL`, `BVP_EVOLUTION_INSTANCE` and `BVP_EVOLUTION_API_KEY` (the
instance token), which come from the base stack's Evolution; its runbook
says where to read them.

## 4. Users (review UI logins)

Reviewers and admins sign in on the review UI's own page
(`https://PIPELINE_DOMAIN/review/login`). Users live in the orchestrator's
database; admins manage them on **Admin → Usuários** (add, change role,
disable, set a new password). Caddy no longer asks for a password, so
nothing is edited or reloaded on the server to add or remove someone.
A session ends after 12 h without activity; disabling a user or changing
their password ends their open sessions at once.

**Upgrading a VPS that had `reviewers.txt`.** On the first start with an
empty users table the orchestrator imports `/srv/pipeline/reviewers.txt`
(`BVP_REVIEWERS_FILE`): every line becomes a reviewer with the **same
password** (the bcrypt hashes are reused), and the user named in
`BVP_BOOTSTRAP_ADMIN` (`.env`) becomes an admin. Set it before that start:

```bash
sudo nano .env           # BVP_BOOTSTRAP_ADMIN=joao
./up.sh
```

After that the file is **ignored** (the orchestrator logs "reviewers file …
is ignored: users live in the database" on every start); keep or delete it.
A file that does not parse at that first start stops the orchestrator with
the line number (format: one `username bcrypt-hash` pair per line, as
before).

**A new VPS without `reviewers.txt`.** Create the first admin once with the
admin token, then do everything else in the browser:

```bash
source .env
curl -sS -X POST "http://$TAILSCALE_IP:8080/admin/users" \
  -H "Authorization: Bearer $BVP_ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"username": "joao", "password": "a-long-password", "role": "admin"}'
```

## 5. Images on ghcr.io

`.github/workflows/images.yml` pushes `ghcr.io/jbresolin/baja-orchestrator`
and `ghcr.io/jbresolin/baja-review-ui` (tags `main`, the short commit SHA,
`v*`). **GitHub creates container packages private**, so `docker compose
pull` on the VPS fails with `denied` or `unauthorized` until you pick one:

**Option A: log the VPS in with a read-only token** (images stay private).
On GitHub: *Settings → Developer settings → Personal access tokens → Tokens
(classic) → Generate new token*, scope **`read:packages` only**, an
expiry past the event. (ghcr.io has needed a classic token for this; if
GitHub's fine-grained tokens list *Packages: read* for your account by now,
that works too.) Then on the VPS:

```bash
sudo docker login ghcr.io -u jbresolin     # paste the token as the password
```

Docker keeps it in `/root/.docker/config.json` (base64, not encrypted:
that is why the token can only read packages). Renew it before it expires,
and `sudo docker logout ghcr.io` when the VPS is retired.

**Option B: make the two packages public.** On GitHub: your profile →
*Packages* → `baja-orchestrator` → *Package settings* → *Change
visibility* → Public; repeat for `baja-review-ui`. No login on the VPS. The
images hold only the code, which is the same as this repo's: no secrets are
baked in (everything comes from `.env` at run time). Choose this if the
repo itself is public or you don't mind the code being pullable.

## 6. `up.sh` and `down.sh`

```bash
cd /opt/baja/infra/vps
sudo ./up.sh      # before the event (EVENT_DAY.md, T-7)
sudo ./down.sh    # after it (EVENT_DAY.md, "After the event")
```

Both are idempotent: run them again whenever in doubt. Each step checks
first and says what it did or why it did nothing.

**`up.sh`**

1. The base stack is present: network `baja-edge`, container `caddy`
   running, `/srv/caddy/conf.d/` writable. Otherwise it stops before touching
   anything.
2. `docker compose pull` and `docker compose up -d --remove-orphans`.
3. Waits (up to 90 s) for the orchestrator's `/health` through
   `pipeline-edge` on `${TAILSCALE_IP}:8080`.
4. Renders `conf.d/pipeline.caddy` (§7), installs it as
   `/srv/caddy/conf.d/pipeline.caddy` when it differs from what is there, and
   reloads the base Caddy (always: that also picks up reviewer edits). If the
   base Caddy refuses it, the previous file is put back, or the new one
   removed, so a bad file never blocks the other stacks' reloads.
5. Lets WhatsApp messages in (§8). Gateway mode: sets the service
   `video-pipeline` **up** at the WhatsApp gateway; Evolution's webhook is
   not touched. Direct mode: asks Evolution for the instance webhook and
   sets it unless it already points at
   `http://bvp-orchestrator:8000/intake/evolution-webhook` with the right
   secret, events, and `base64` off.
6. Runs `compose-smoke.sh` (§11).

Exit 0 = up and every check passed; 1 = up, but a smoke check failed; 2 =
a step failed and `up.sh` stopped there (the message says which).

**`down.sh`**

1. Stops WhatsApp messages (§8). Gateway mode: sets the service **down** at
   the gateway, which then drops its messages (none is kept). Direct mode:
   disables the instance webhook, so Evolution stops posting to an
   orchestrator that is about to stop; a webhook that someone pointed at a
   different URL is left alone.
2. Removes `/srv/caddy/conf.d/pipeline.caddy` and reloads the base Caddy, so
   `PIPELINE_DOMAIN` stops being served (browsers get a TLS error for it
   until the next `up.sh`; fine for a staging box).
3. `docker compose down --remove-orphans`. No `-v`: the stack has no named
   volumes, and `/srv/pipeline` (jobs DB, reviewers, teams, any leftover
   raws) stays as it is for the next `up.sh`.

Every step runs even if an earlier one failed, so the containers always stop.
Exit 0 = all done; 1 = down, but a step needs a look (e.g. the gateway or
Evolution was unreachable, so messages may still be let in).

The decisions live in `stack_ctl.py` (stdlib only), tested with fake
`docker`/`curl` in `tests/infra/test_up_down.py` (direct mode) and
`tests/infra/test_whatsapp_gateway_mode.py` (gateway mode).

## 7. Listeners and routes

**`docs/api.md` is the authority** for the orchestrator's routes, auth
schemes, payloads and data layout (design §15 settles any conflict). Only
the Caddy-side facts live here. If one of them changes, update
`conf.d/pipeline.caddy` or `Caddyfile.tailnet` in the same PR.

| Listener | Reachable from | Served by | Routes |
| --- | --- | --- | --- |
| `:443` `PIPELINE_DOMAIN` | internet | base Caddy, `conf.d/pipeline.caddy` | `/review*` → `bvp-review-ui:8001` (its own login page); `/proxies/*`, `/thumbs/*` → static behind `forward_auth` to `/auth/media` (session cookie); `POST /enroll` → `bvp-orchestrator:8000` (no auth, 16 KB body cap); `/` → 302 to `/review/`; anything else 404 |
| `${TAILSCALE_IP}:8080` | tailnet only | `pipeline-edge`, `Caddyfile.tailnet` | `/inbox/*`, `/outbox/*` → static behind `forward_auth`; everything else → orchestrator |
| `bvp-orchestrator:8000` | `baja-edge` and `pipeline` networks | — | base Caddy (`/enroll`, `/auth/media`), the WhatsApp gateway forwarding Evolution's webhook (`POST /intake/evolution-webhook`; in direct mode Evolution itself), `pipeline-edge`, review UI |

**DNS and certificates.** `PIPELINE_DOMAIN` is **DNS-only at Cloudflare
(grey cloud)**: the A/AAAA record points straight at the VPS and Cloudflare
does not proxy it. So the base Caddy gets its certificate with a plain
**HTTP-01** challenge on port 80 (no DNS-provider plugin, no API token), and
the snippet has **no Cloudflare-only matcher** (no `remote_ip` allowlist of
Cloudflare ranges, no `trusted_proxies cloudflare`): the TCP peer the base
Caddy sees is the real client, which is what goes into `X-Forwarded-For`
(§9). Turning the orange cloud on later would break both assumptions: the
`/enroll` rate limit would see Cloudflare's addresses.

**Rendering `conf.d/pipeline.caddy`.** The file in the repo is a template
with two variables, both from `.env`: `${PIPELINE_DOMAIN}` (the site
address) and `${CADDY_PIPELINE_DIR}` (where the base Caddy sees
`/srv/pipeline`: the `file_server` root).
`up.sh` runs

```bash
envsubst '${PIPELINE_DOMAIN} ${CADDY_PIPELINE_DIR}' < conf.d/pipeline.caddy
```

The explicit list matters: only those two are replaced, so any Caddy
placeholder (`{…}`) added later stays untouched. Why not Caddy's
`{$PIPELINE_DOMAIN}`: Caddy would resolve that from **the base Caddy
container's** environment, which the base stack defines and this repo does
not. So after changing either value in `.env`, run `./up.sh` again; it
re-renders and reloads. Snippets in the file carry a `bvp_` prefix,
because snippet names are shared with the base Caddyfile and every other
conf.d file.

**forward_auth (`/inbox/*`, `/outbox/*`)**: `pipeline-edge` sends `GET
/auth/file` to `orchestrator:8000` with the client's original headers
(including `Authorization: Bearer …`) plus `X-Forwarded-Method` and
`X-Forwarded-Uri` (the requested path) [R23]. A 2xx lets Caddy serve the
file, and an `X-Worker-Id` response header is copied onto the request for
the access log. Any other status is returned to the worker unchanged.

**Reviewer requests**: the base Caddy proxies `/review*` to
`bvp-review-ui:8001` as is. The review UI has its own login page; it keeps
the session in the `bvp_session` cookie (httpOnly, Secure, SameSite=Lax,
path `/`) and sends it to the orchestrator as a bearer token.

**forward_auth (`/proxies/*`, `/thumbs/*`)**: the base Caddy sends `GET
/auth/media` to `bvp-orchestrator:8000` with the browser's own headers, so
the `bvp_session` cookie arrives there. 204 serves the file; 401 is shown to
the browser. The orchestrator refreshes a session's last-seen time at most
once a minute, so the video player's many Range requests stay cheap.

**Bare domain**: `handle / { redir * /review/ 302 }`. The `*` is needed: in
a Caddyfile a first argument starting with `/` is a matcher, and the old
`redir /review/ 302` meant "redirect requests for `/review/` to `302`", so
`/` matched nothing and got an empty 200 (`tests/infra/test_caddy_site.py`).

**Dot-file rule**: both Caddies' `file_server` hide `.*` (plus `*.part`,
`*.part.json`) under the data dir [R24]. Writers create files as dot-files
and rename them when complete, so Caddy never serves half a file. Range
requests (resume, seeking) are handled by `file_server`.

## 8. WhatsApp: gateway mode and direct mode

The pipeline reaches WhatsApp in one of two ways (design §49). `.env`
decides, and the orchestrator, `up.sh`, `down.sh` and the smoke test all
follow the same switch:

| | **Gateway mode** | **Direct mode** (kept for one release) |
| --- | --- | --- |
| Selected by | `BVP_WHATSAPP_GATEWAY_URL` (with `BVP_WHATSAPP_GATEWAY_TOKEN` and `WHATSAPP_GATEWAY_URL`) set in `.env` | none of them set |
| Who owns Evolution's webhook | the base stack's WhatsApp gateway, permanently | this stack: `up.sh` points it at the orchestrator, `down.sh` disables it |
| Videos arrive | Evolution → gateway → `bvp-orchestrator:8000/intake/evolution-webhook`, body unchanged | Evolution → the same route |
| Bot replies go | orchestrator → gateway → Evolution | orchestrator → Evolution |
| Evolution key in this `.env` | none | the instance token |
| `up.sh` step 5 | sets the service `video-pipeline` **up** at the gateway | sets Evolution's instance webhook |
| `down.sh` step 1 | sets it **down** (the gateway then drops its messages; none is kept) | disables Evolution's webhook |
| Smoke test | the gateway's `/status`: session `open`, service up, forwards to the orchestrator | Evolution: instance `open`, webhook points at the orchestrator |

The exchange with the gateway, field by field, is
[`docs/whatsapp-gateway.md`](../../docs/whatsapp-gateway.md). The gateway
itself (config, logs, adding another service) is the base stack's README §7.

### 8.1 Gateway mode

What must agree between this `.env` and the gateway's
`/srv/whatsapp-gateway/config/config.yaml` (service `video-pipeline`):

| This `.env` | Gateway `config.yaml` |
| --- | --- |
| `BVP_WEBHOOK_SECRET` | `forward_secret` |
| `BVP_WHATSAPP_GATEWAY_TOKEN` | `token` |
| `BVP_WHATSAPP_GATEWAY_SERVICE` (default `video-pipeline`) | `name` |
| — | `forward_url: http://bvp-orchestrator:8000/intake/evolution-webhook` |

Two addresses for the same gateway, because the orchestrator is a
container and the scripts run on the host:

* `BVP_WHATSAPP_GATEWAY_URL=http://whatsapp-gateway:8080`: over `baja-edge`.
* `WHATSAPP_GATEWAY_URL=http://<TAILSCALE_IP>:8082`: the base Caddy's
  tailnet listener, which lets through only `/status`, `/health`,
  `/services/*` and `/deliveries`.

The token is sent to curl through a temporary header file, so it is never
on a command line.

**Switching over** (once; the base stack's README §7.2 has the whole
sequence with the gateway's side, this is step 4 of it):

```bash
cd /opt/baja/infra/vps
git pull
sudo nano .env
```

Add these three lines. **Keep** `EVOLUTION_URL`, `BVP_EVOLUTION_INSTANCE`
and `BVP_EVOLUTION_API_KEY` as they are: they are ignored in gateway mode
and are what going back needs.

```
BVP_WHATSAPP_GATEWAY_URL=http://whatsapp-gateway:8080
BVP_WHATSAPP_GATEWAY_TOKEN=<the service's token from the gateway's config.yaml>
WHATSAPP_GATEWAY_URL=http://<TAILSCALE_IP>:8082
```

```bash
sudo docker compose config -q     # must print nothing
sudo ./up.sh                      # in season; off-season the next up.sh does it
```

`up.sh` must print `gateway: service video-pipeline is up at the gateway:
messages are delivered` and end with `ALL CHECKS PASSED`, with the rows
`whatsapp gateway /status`, `whatsapp session (via gateway)` and `gateway
service video-pipeline`. Then do step 5 of the base stack's runbook
(`./setup.sh --point-webhook-at-gateway` there) and its test video (step 6).
On the review UI, Admin → Configurações → Situação now reads `WhatsApp (pelo
gateway, …) Conectado` and `Serviço video-pipeline no gateway: Recebendo
mensagens`.

**Going back to direct mode:**

```bash
cd /opt/baja/infra/vps
sudo nano .env        # put a # in front of the three lines above
sudo ./up.sh          # recreates the orchestrator and points Evolution's webhook back at it
```

**If `up.sh` stops at the gateway step** (exit 2), its message names the
setting: the gateway did not answer (`WHATSAPP_GATEWAY_URL`; is the base
stack up?), refused the token (`BVP_WHATSAPP_GATEWAY_TOKEN` ≠ the
service's `token`), or says the token is another service's
(`BVP_WHATSAPP_GATEWAY_SERVICE` ≠ its `name`). The containers and routes
are already up at that point; fix `.env` or the gateway's config and run
`up.sh` again.

**What differs from direct mode in use:** a delivery the orchestrator
refuses is retried by the gateway for about two minutes (Evolution retried
for about twenty), which only matters for a video refused because the inbox
is full; and the Settings page's WhatsApp state can be up to a minute old.
Design §49 lists the rest.

### 8.2 Direct mode: the Evolution webhook

Only when the gateway variables are not set. To be removed after the first
event on the gateway.

From the v2.3.7 source [R8] and docs [R13][R20]:

* **Instance webhook**: one per instance, **one URL**, custom `headers`
  supported (so it can carry `X-Webhook-Secret`), its own event list, plus
  `byEvents`/`base64` flags. The orchestrator is its only consumer; the
  global webhook (no custom headers) is the base stack's to keep disabled.
* It is set with **`POST /webhook/set/{instance}`**, body **nested under
  `"webhook"`** with `byEvents`/`base64`. That is what v2.3.7 validates
  [R16]; the docs page shows a flat body [R13], which is wrong for this
  version, and there is no `PUT` route. `url` is required even when
  disabled, so `down.sh` sends ours with `"enabled": false`.
* What `up.sh` sets:
  `{"webhook":{"enabled":true,"url":"http://bvp-orchestrator:8000/intake/evolution-webhook","headers":{"X-Webhook-Secret":"<BVP_WEBHOOK_SECRET>"},"byEvents":false,"base64":false,"events":["MESSAGES_UPSERT","MESSAGES_EDITED","MESSAGES_DELETE","CONNECTION_UPDATE"]}}`.
  The body goes to curl through a temporary file, so the secret is never on
  a command line.
* Evolution posts to `bvp-orchestrator:8000` **over `baja-edge`**. The
  webhook never leaves the host and has no public route.
* Delivery is retried by Evolution (the base stack's `WEBHOOK_RETRY_*`
  settings), which rides out an orchestrator restart.

**Keep `base64` off.** With it on, Evolution downloads *every* incoming
media into a Node Buffer and embeds it in the payload [R22]. A 2 GB WhatsApp
document (design §3) would OOM-kill Evolution. `up.sh` always sends
`base64: false` and treats a webhook with it on as one to fix. The
orchestrator streams and decrypts documents from the WhatsApp CDN itself
(design §15).

**Rotating the webhook secret**: change `BVP_WEBHOOK_SECRET` in `.env`,
then `sudo ./up.sh`. It recreates the orchestrator with the new value and,
seeing the old header on the webhook, sets the new one. (In gateway mode
the same secret is the service's `forward_secret` in the gateway's
`config.yaml`: change it there too and restart the gateway, base stack
README §12.)

## 9. `/enroll` source IP and `BVP_TRUSTED_PROXY_CIDRS`

`/enroll` is rate-limited per source IP by the orchestrator (10 per 10 min,
`docs/api.md` §2.2). The orchestrator takes the source IP from the **last
`X-Forwarded-For` entry**, but only when the TCP peer is inside
`BVP_TRUSTED_PROXY_CIDRS`. Otherwise it uses the peer itself.

For a public `/enroll`, the peer is **the base Caddy's address on
`baja-edge`**, because that is the network it uses to reach
`bvp-orchestrator`. The base Caddy sets `X-Forwarded-For` to the client's
address (the TCP peer it sees: `PIPELINE_DOMAIN` is DNS-only, so that is the
real client, §7) and drops any value the client sent.

| Network | Subnet | Set by | Who comes from it |
| --- | --- | --- | --- |
| `baja-edge` | `10.201.0.0/24` | the base stack (this compose joins it as `external`, with no subnet declaration) | the base Caddy (public `/enroll`), Evolution (webhook) |
| `pipeline` | `10.202.0.0/24` | `docker-compose.yml` here (pinned so it can be named) | `pipeline-edge` (tailnet requests) |

So `.env.example` and `docker-compose.yml` set

```
BVP_TRUSTED_PROXY_CIDRS=127.0.0.1/32,10.201.0.0/24,10.202.0.0/24
```

and the orchestrator's own default (no variable at all) is
`127.0.0.1/32,10.201.0.0/24,172.16.0.0/12`. Only containers on those two
networks could spoof `X-Forwarded-For`: the base and scoring stacks and this
one.

* If `baja-edge` is not covered, every volunteer's enrollment counts against
  the base Caddy's single IP, and the 11th PC in 10 minutes gets `429`.
  `compose-smoke.sh` reads the subnets with
  `docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}} {{end}}' baja-edge`
  and reports `trusted proxies cover baja-edge` as FAIL if one is not covered,
  so a change of subnet in the base stack shows up at the next `up.sh`.
* `.env` wins over `orchestrator.env` for this variable (`docker-compose.yml`
  passes it in `environment:`).

## 10. Memory, disk, and where the caps are enforced

### 10.1 Memory (4 GB box, shared with the base stack)

| Container | Limit | Notes |
| --- | --- | --- |
| orchestrator | 768 MiB | FastAPI + SQLite. Streams downloads/uploads to disk, never holds a file in RAM |
| review-ui | 160 MiB | |
| pipeline-edge | 128 MiB | plain HTTP + static files |
| **Pipeline total** | **1056 MiB** | only while up; the base stack's budget is in its own runbook |

`docker stats --no-stream` shows actual use.

### 10.2 Disk (70 GB) and caps (design §10, §15)

Throughput assumption: 200 passes × 500 MB = 100 GB/day through the VPS,
pulled twice = 200 GB egress (about 4.5 h at 100 Mbps, spread over the day).
The VPS is **transit only**, so this volume never sits on disk at once.

| Consumer | Budget | Enforced by |
| --- | --- | --- |
| Pipeline images | ~1 GB | `docker image prune` after an event |
| Container logs | ≤ 30 MB per container | json-file rotation (`x-logging` in compose) |
| **Inbox** `/srv/pipeline/inbox` (raws waiting for a 2nd holder) | **hard cap 25 GiB**, normally near-empty | **Kernel:** 25 GiB loop filesystem (§2.3), the same size as `BVP_INBOX_CAP_GB=25`, which the orchestrator also enforces. **Soft cap: orchestrator** at `BVP_INBOX_HOLD_GB=22`, where the bot tells senders to hold. Only fills if all workers are offline. |
| **Proxies + thumbs** | **~6 GB per 200-pass event** | **Orchestrator:** evicts the oldest *completed* jobs first when root free space < `BVP_PROXY_EVICT_MIN_FREE_GB=10`. Any holder regenerates on request. |
| **Outbox** | fallback only | **Orchestrator:** deleted after the streaming PC's ACK |
| Jobs DB `/srv/pipeline/db/` | small (SQLite WAL) | — |
| Backups `/var/backups/baja/` | a few MB each, 14 kept | `backup.sh` retention |
| Free headroom | ≥ 10 GB | same threshold as proxy eviction |

Watch: `df -h / /srv/pipeline/inbox` and `sudo du -sh /srv/pipeline/*`.

## 11. Smoke test

`up.sh` runs it last. By hand:

```bash
cd /opt/baja/infra/vps
sudo ./compose-smoke.sh
```

Read-only. It prints one row per check and ends with `ALL CHECKS PASSED`
(exit 0) or `N CHECK(S) FAILED` (exit 1); exit 2 means it could not read
`.env`. What it checks:

| Check | Passes when | If it fails |
| --- | --- | --- |
| `base network baja-edge` | the network exists | start the base stack |
| `trusted proxies cover baja-edge` | every subnet of it is inside `BVP_TRUSTED_PROXY_CIDRS` | §9 |
| `base container caddy` | running | the base stack's logs |
| `caddy routes installed` | `/srv/caddy/conf.d/pipeline.caddy` exists, for `PIPELINE_DOMAIN` | `./up.sh` |
| `container <service>` | orchestrator, review-ui, pipeline-edge `running`, and `healthy` where they have a healthcheck (pipeline-edge has none) | `docker compose logs <service>` |
| `caddy 443 <PIPELINE_DOMAIN>` | `/review/login` answers 200 over TLS | DNS, the base Caddy's certificate and logs |
| `proxies need a session (forward_auth)` | `/proxies/smoke-check.mp4` without a cookie answers 401 (from the orchestrator's `/auth/media`) | a 404/200 means `conf.d/pipeline.caddy` lost its `forward_auth`: `./up.sh` |
| `bare domain redirects to /review/` | `/` answers 302 | `./up.sh` (an old snippet answers 200) |
| `orchestrator /health via <TAILSCALE_IP>:8080` | 200 `{"status":"ok"}` | `ip_nonlocal_bind` (§2.2), `tailscale ip -4` = `TAILSCALE_IP`, `docker compose logs pipeline-edge` |
| `orchestrator via 443 (POST /enroll)` | an empty body comes back 400 from the orchestrator | orchestrator down or not on `baja-edge`. The public site has no `/health` (design §8), so this is the 443 probe. It uses one of the VPS IP's 10 `/enroll` tries per 10 min |
| `orchestrator /metrics` | 200 with the admin token, `bvp_jobs` present | `BVP_ADMIN_TOKEN` |
| `whatsapp gateway /status` (gateway mode) | the gateway answers at `WHATSAPP_GATEWAY_URL` | the base stack is up? its README §7 |
| `whatsapp session (via gateway)` (gateway mode) | the gateway reports the session `open` | the base stack's runbook. **Do not scan a QR** as a first reaction. Right after the gateway started it can say `unknown` for up to a minute |
| `gateway service video-pipeline` (gateway mode) | the service is `up` at the gateway and forwards to `bvp-orchestrator` | `./up.sh` (§8.1); a wrong forward address is the gateway's `config.yaml` |
| `evolution instance state` (direct mode) | `open` | the base stack's runbook. **Do not scan a QR** as a first reaction |
| `evolution webhook` (direct mode) | enabled, pointing at `bvp-orchestrator` | `./up.sh` (§8.2) |
| `reviewers file` | missing, or parses with the orchestrator's rules (it is only imported on a first start, §4) | §4 (`user hash`, one space, no colon) |
| `owner <path>` | `/srv/pipeline`, its five folders, and `reviewers.txt` / `teams.csv` if present, are `10001:10001` | the `chown` the row prints |
| `inbox filesystem` | `/srv/pipeline/inbox` is its own mount, no bigger than `BVP_INBOX_CAP_GB` GiB | §2.3 |

The decisions live in `smoke_checks.py` (stdlib only, plus the repo's
`shared/reviewers_file.py`), tested in `tests/infra/test_compose_smoke.py`
with fake `docker`/`curl`/`findmnt`.

## 12. Backups and restore

The DB is copied and checked inside a throwaway container from the
orchestrator's image (`sqlite_in_orchestrator.sh`): the VPS's own SQLite
3.45.1 reported false damage on the orchestrator's DB (2026-11-07).

`backup.sh` runs nightly from a systemd timer and writes one dated folder
to `/var/backups/baja/`, keeping the last 14: the orchestrator DB (SQLite
online backup: jobs, users, contacts, provas, teams, settings), and
`reviewers.txt` / `teams.csv` if they are still there. Evolution's data is
the base stack's to back up.

The unit's `ExecCondition` runs `backup.sh --pipeline-present`, which asks
Docker for this stack's orchestrator container (running or stopped). After
`down.sh` removed it, the nightly run is skipped (not failed), so nights
between events add no copies of an idle DB. Install once:

```bash
sudo install -m 644 /opt/baja/infra/vps/systemd/baja-backup.service /opt/baja/infra/vps/systemd/baja-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now baja-backup.timer
sudo systemctl start baja-backup.service      # one run now, to check (needs the stack up)
sudo journalctl -u baja-backup.service -n 30
ls -l /var/backups/baja/
```

What is in each backup, and how to bring it back: [`restore.md`](restore.md).

## 13. Moving from the old single compose

Before this layout, one `docker-compose.yml` here (project `baja`) ran
Evolution, Postgres, Redis, Caddy and the pipeline together. If a VPS
still runs it, the base stack's runbook moves Evolution and its volumes
(`baja_postgres_data`, `baja_redis_data`, `baja_evolution_instances`) and
takes over 80/443. For the pipeline part, after that:

```bash
sudo docker rm -f baja-orchestrator-1 baja-review-ui-1      # old project's pipeline containers, if still there
cd /opt/baja && sudo git pull && cd infra/vps
# .env: drop the Evolution/Postgres/Manager variables, add EVOLUTION_URL and
# CADDY_PIPELINE_DIR (compare with .env.example)
sudo ./up.sh
```

`/srv/pipeline` is reused as it is. The old `baja_caddy_data` volume only
held certificates; the base Caddy gets its own.

## 14. References

Evolution API (official docs live at docs.evolutionfoundation.com.br; doc.evolution-api.com redirects there):

* [R8] Webhook delivery (instance vs global, retries, headers only on instance): https://github.com/EvolutionAPI/evolution-api/blob/2.3.7/src/api/integrations/event/webhook/webhook.controller.ts
* [R13] Find webhook / set webhook (docs): https://docs.evolutionfoundation.com.br/evolution-api/get-webhook.md , https://docs.evolutionfoundation.com.br/evolution-api/set-webhook.md
* [R16] Set-webhook body schema actually validated in v2.3.7: https://github.com/EvolutionAPI/evolution-api/blob/2.3.7/src/api/integrations/event/webhook/webhook.schema.ts
* [R20] Webhooks overview (instance vs global): https://docs.evolutionfoundation.com.br/evolution-api/configuration/webhooks.md
* [R22] Media buffered when `webhookBase64` is on (`messages.upsert`): https://github.com/EvolutionAPI/evolution-api/blob/2.3.7/src/api/integrations/channel/whatsapp/whatsapp.baileys.service.ts

Other:

* [R14] Docker and ufw: https://docs.docker.com/engine/network/packet-filtering-firewalls/
* [R23] Caddy `forward_auth`: https://caddyserver.com/docs/caddyfile/directives/forward_auth
* [R24] Caddy `file_server` (`hide`, Range → 206): https://caddyserver.com/docs/caddyfile/directives/file_server ; `basic_auth` (hash cache enabled from the Caddyfile: https://github.com/caddyserver/caddy/blob/v2.11.7/modules/caddyhttp/caddyauth/caddyfile.go): https://caddyserver.com/docs/caddyfile/directives/basic_auth ; `import`: https://caddyserver.com/docs/caddyfile/directives/import
* GitHub container registry, visibility and authentication: https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry

## 15. Starting an event from scratch

Deletes every video and everything about it (jobs, their history, the
senders' messages, cached results, and the files in `inbox/`, `proxies/`,
`thumbs/`, `outbox/`, `originals/`, `previews/`, `requested_clips/`) and
keeps the setup: users, contacts with their default prova, provas, teams,
Settings (including the pass-results config), enrolled workers, enrollment
tokens and the admin history. The DB is copied to
`/var/backups/baja/before-clear-<UTC time>/` first; `restore.md` brings it
back.

On the VPS:

```bash
cd /opt/baja && git pull && cd infra/vps
sudo ./down.sh
sudo ./clear_event_data.sh      # type APAGAR when asked
sudo ./up.sh
```

On each PC the worker keeps its own copies. Find its working folder on the
worker page (http://localhost:8700, Detalhes → "Pasta de trabalho"), then,
in an admin PowerShell (here `E:\BajaWorker`):

```powershell
Stop-Service BajaWorker
$workingFolder = "E:\BajaWorker"
foreach ($folder in "raws", "clips", "tmp") {
    Get-ChildItem -Force -LiteralPath "$workingFolder\$folder" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force
}
Start-Service BajaWorker
```

On the studio PC, close OBS's VLC source (or OBS) first so no clip is open,
then do the same and also empty the clip folder (here `D:\BajaClips`; the
worker page shows it), including `latest.m3u` and the hidden
`.playlist-index.json`:

```powershell
Stop-Service BajaWorker
Get-ChildItem -Force -LiteralPath "D:\BajaClips" | Remove-Item -Recurse -Force
Start-Service BajaWorker
```

A PC that keeps old raws is harmless (the VPS never asks for them again and
never tells a PC to delete raws of jobs it does not know), but the space is
only freed by hand.
