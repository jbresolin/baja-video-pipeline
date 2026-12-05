# Contract: video pipeline ↔ WhatsApp gateway

What this repository and the WhatsApp gateway promise each other. The
gateway is a separate always-on service (code: `jbresolin/bajabot`, folder
`gateway/`; deployed by the base stack, `jbresolin/baja-vps`). It owns the
Baja Bot WhatsApp account: Evolution's one webhook points at it, and it is
the only holder of the Evolution API key. This pipeline is one of its
**services**, named `video-pipeline`.

Version 1 (LIVESTACK-83, 2026-12-05; gateway 0.1.0, orchestrator contract
2.19.0). Decisions and reasons: `docs/design.md` §49. A change on either
side that touches anything below is made in both repositories together and
recorded here.

```
 WhatsApp ── Evolution ──► gateway ──(1) forwarded webhook──► orchestrator
                 ▲            ▲  └──────────────────────────────┘
                 └────────────┘ (2) send text / reaction, (3) status, (4) service state
```

Where each side finds the other, on the VPS's `baja-edge` network:

| Who calls | Address | Setting |
| --- | --- | --- |
| gateway → orchestrator | `http://bvp-orchestrator:8000/intake/evolution-webhook` | the service's `forward_url` in the gateway's `config.yaml` |
| orchestrator → gateway | `http://whatsapp-gateway:8080` | `BVP_WHATSAPP_GATEWAY_URL` |
| `up.sh`, `down.sh`, smoke test (on the host) → gateway | `http://<TAILSCALE_IP>:8082` (the base Caddy's tailnet listener; only `/status`, `/health`, `/services/*`, `/deliveries`) | `WHATSAPP_GATEWAY_URL` |

Two secrets, each written in two places that must agree:

| Secret | Gateway `config.yaml`, service `video-pipeline` | Pipeline `.env` |
| --- | --- | --- |
| what the gateway sends with every forwarded webhook | `forward_secret` (header `forward_secret_header`, default `X-Webhook-Secret`) | `BVP_WEBHOOK_SECRET` |
| what the pipeline sends with every call to the gateway | `token` | `BVP_WHATSAPP_GATEWAY_TOKEN` |

## 1. Gateway → orchestrator: the forwarded webhook

`POST /intake/evolution-webhook` (`orchestrator/openapi.yaml`; `docs/api.md` §7.1).

* **Body: exactly what Evolution posted to the gateway**, byte for byte,
  with Evolution's `Content-Type`. The gateway does not parse it for the
  pipeline, wrap it or drop fields. `shared/models/evolution.py` keeps
  describing it.
* Headers the gateway adds:

  | Header | Value | The orchestrator |
  | --- | --- | --- |
  | `X-Webhook-Secret` | the service's `forward_secret` | requires it (401 otherwise), as it did from Evolution |
  | `X-Gateway-Name` | `whatsapp-gateway` | ignores |
  | `X-Gateway-Delivery-Id` | the delivery's id, the same on every retry | logs it (to match the gateway's `GET /deliveries`) |
  | `X-Gateway-Route` | the route that chose this service | logs it |
  | `X-Gateway-Attempt` | `1`, `2`, ... | ignores |

* **Events.** Whatever Evolution's webhook is configured to send (the base
  stack sets `MESSAGES_UPSERT`, `MESSAGES_EDITED`, `MESSAGES_DELETE`,
  `CONNECTION_UPDATE`) and the gateway's routes give to this service: today
  everything. The orchestrator answers 200 `ignored: true` to what it has
  no use for.
* **Answers and retries.** The gateway counts any 2xx as delivered. It
  retries everything else **except 400, 401, 403, 404 and 422**, waiting
  2 s, 4 s, 8 s, ... up to 30 s between attempts, for about two minutes in
  all (the service's `retry` settings), then gives up and logs the delivery
  as `failed`. So:
  * the orchestrator's 202 (video accepted) and 200 (ignored or duplicate)
    end a delivery;
  * its **413 `inbox_full` is retried for about two minutes**, not the 20
    minutes Evolution used to retry it for (design §49);
  * the same message may arrive more than once (a retry after a lost
    answer). The orchestrator already ignores a `data.key.id` it has seen.
* **Order.** The first attempt is made while Evolution waits on the gateway,
  so events normally arrive in order. A retried delivery can arrive after a
  later event.
* **Down means nothing arrives.** While the service is `down` at the gateway
  (§4), its events are dropped there and never delivered later.

## 2. Orchestrator → gateway: sending

Every call carries `Authorization: Bearer <BVP_WHATSAPP_GATEWAY_TOKEN>`.
Client: `orchestrator/clients/whatsapp_gateway.py`.

| Call | Request body | 200 answer |
| --- | --- | --- |
| `POST /messages/text` | `{"number": "<digits>", "text": "...", "quoted": {"key": {"id", "remoteJid", "fromMe"}, "message": {...}}}`; `quoted` optional | `{"sent": true, "message_id": "<id or null>"}` |
| `POST /messages/reaction` | `{"key": {"remoteJid", "fromMe", "id"}, "reaction": "✅"}` | `{"sent": true, "message_id": "<id or null>"}` |

The bodies are Evolution 2.3.7's `sendText` and `sendReaction` bodies
(`docs/api.md` §7.1, "Bot replies"), which the gateway passes on with its own
key. Unknown fields are refused (422).

**Failures** have one shape, and `message` is written for a person (the
orchestrator shows it to admins and keeps it in the `welcome_failed` event):

```json
{"error": {"code": "evolution_refused", "message": "Evolution answered HTTP 500: ...", "evolution_status": 500}}
```

| HTTP | `code` | Meaning |
| --- | --- | --- |
| 502 | `evolution_refused` | Evolution answered with an error; its status is in `evolution_status`, its words in `message` |
| 502 | `evolution_unreachable` | Evolution did not answer (stopped, timeout) |
| 502 | `evolution_unexpected_answer` | Evolution answered 2xx with something unreadable (status calls only; an accepted send is always `sent: true`) |
| 401 | `missing_token`, `invalid_token` | no `Authorization: Bearer`, or a token that is no service's |
| 422 | (FastAPI's own body) | the request body is not valid |

Neither side retries a send: a retry after a timeout could put the same
text on someone's phone twice. The orchestrator logs a failed reply and
carries on, as before.

**No media call.** The orchestrator downloads a video from the WhatsApp CDN
itself, with the address and keys in the webhook body (`docs/api.md` §6.3),
exactly as before. Nothing about media goes through the gateway, and
Evolution's webhook must keep `base64` off.

## 3. Orchestrator → gateway: status

`GET /status`, no token. Read live for the Settings page's status block
(`GET /admin/settings`) and by the smoke test. The orchestrator reads only:

```json
{
  "session": {"instance": "bajabot", "state": "open", "state_since": "2026-12-05T10:00:05Z", "error": null},
  "services": [{"name": "video-pipeline", "state": "up", "forward_url": "http://bvp-orchestrator:8000/intake/evolution-webhook", "last_successful_delivery_at": "2026-12-05T13:58:00Z"}]
}
```

* `session.state`: `open`, `connecting`, `close`, or `unknown` when the
  gateway could not ask Evolution (then `error` says why). The gateway asks
  Evolution once a minute, so this can be up to a minute old.
* `services[]`: this pipeline finds itself by `name` =
  `BVP_WHATSAPP_GATEWAY_SERVICE` (default `video-pipeline`). `state` is `up`
  or `down`. The smoke test also checks `forward_url`.
* The gateway may add fields at any time; this side ignores what it does
  not know. The gateway also offers `GET /session` (the state asked from
  Evolution at that moment, with the token); the pipeline does not use it.

## 4. `up.sh` / `down.sh` → gateway: the service state

`PUT /services/video-pipeline/state`, `Authorization: Bearer <token>`, body
`{"state": "up"}` or `{"state": "down"}` → 200 `{"name": "video-pipeline",
"state": "up", ...}`. 401 for a wrong token, 403 (`not_your_service`) when
the token belongs to a service with another name. Setting the state it
already has changes nothing. The state is stored by the gateway and
survives its restarts.

`up.sh` sets `up` after the public routes are installed; `down.sh` sets
`down` first. Neither touches Evolution's webhook in gateway mode.

## 5. What the pipeline no longer does in gateway mode

* It holds no Evolution key and makes no call to Evolution.
* It does not read, set or disable Evolution's webhook.
* It does not know the Evolution instance's name (the Settings page shows
  the one the gateway reports).

## 6. Direct mode (to be removed)

Without `BVP_WHATSAPP_GATEWAY_URL` and `BVP_WHATSAPP_GATEWAY_TOKEN` the
orchestrator and the scripts talk to Evolution as before
(`orchestrator/clients/evolution.py`, `infra/vps/README.md` §8). Kept for
one release; to be removed after the first event run on the gateway.
