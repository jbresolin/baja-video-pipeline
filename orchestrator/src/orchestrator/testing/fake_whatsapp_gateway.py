"""The fake Evolution's gateway twin: the WhatsApp gateway's API, in memory (design §52).

In gateway mode the orchestrator never talks to Evolution; it calls the
WhatsApp gateway, and the gateway calls Evolution. This fake is that
gateway, as docs/whatsapp-gateway.md describes it, standing in front of the
same FakeEvolutionApi the direct-mode tests use:

    orchestrator ──► FakeWhatsAppGateway ──► FakeEvolutionApi

So a test checks `harness.evolution.sent` / `.reactions` in either mode, and
makes Evolution misbehave the same way (`harness.evolution.down = True`);
this fake turns that into the gateway's own answers (502 with an `error`).
It checks the orchestrator's token like the real gateway and notes anything
the real one would refuse in `problems`.
"""

import json
import re
from typing import Any

import httpx

from orchestrator.testing.fakes import FAKE_EVOLUTION_URL, FakeEvolutionApi
from shared.testing.credentials import PLACEHOLDER_EVOLUTION_API_KEY

FAKE_WHATSAPP_GATEWAY_URL = "http://fake-whatsapp-gateway.test"
FAKE_GATEWAY_SERVICE = "video-pipeline"
# The instance the gateway is configured with (the orchestrator does not know it).
FAKE_GATEWAY_INSTANCE = "baja-bot"

# The headers the gateway adds to every event it forwards to the orchestrator.
FAKE_GATEWAY_FORWARD_HEADERS = {
    "X-Gateway-Name": "whatsapp-gateway",
    "X-Gateway-Delivery-Id": "fake-delivery-0001",
    "X-Gateway-Route": "everything-to-video-pipeline",
    "X-Gateway-Attempt": "1",
}


def gateway_error(status: int, code: str, message: str, evolution_status: int | None = None):
    """The gateway's one error shape (docs/whatsapp-gateway.md)."""
    body = {"error": {"code": code, "message": message, "evolution_status": evolution_status}}
    return httpx.Response(status, json=body)


class FakeWhatsAppGateway:
    def __init__(self, evolution: FakeEvolutionApi, token: str) -> None:
        self.evolution = evolution
        self._token = token
        # True: nothing answers, as if the gateway's container were stopped.
        self.down = False
        # What GET /status says about this pipeline's service.
        self.service_state = "up"
        self.session_state_since = "2026-10-25T09:30:00Z"
        self.last_successful_delivery_at: str | None = "2026-10-25T11:58:00Z"
        # False: the gateway's config has no service with the pipeline's name.
        self.lists_the_service = True
        # Requests the real gateway would have refused, in words.
        self.problems: list[str] = []
        # Every state the orchestrator's side set with PUT /services/{name}/state.
        self.states_set: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused (fake gateway is down)", request=request)
        path = request.url.path
        if request.method == "GET" and path == "/status":
            # No token needed, as on the real gateway.
            return httpx.Response(200, json=self._status())

        if request.headers.get("Authorization") != f"Bearer {self._token}":
            self.problems.append(f"{request.method} {path} without the service's token")
            return gateway_error(401, "invalid_token", "this token belongs to no service")
        if request.method == "POST" and path == "/messages/text":
            return self._send("sendText", json.loads(request.content))
        if request.method == "POST" and path == "/messages/reaction":
            return self._send("sendReaction", json.loads(request.content))
        state_path = re.fullmatch(r"/services/([^/]+)/state", path)
        if request.method == "PUT" and state_path is not None:
            return self._set_state(state_path.group(1), json.loads(request.content))
        return httpx.Response(404, json={"detail": "Not Found"})

    def _status(self) -> dict[str, Any]:
        session: dict[str, Any] = {
            "instance": FAKE_GATEWAY_INSTANCE,
            "state": self.evolution.connection_state,
            "state_since": self.session_state_since,
            "checked_at": "2026-10-25T11:59:30Z",
            "error": None,
        }
        if self.evolution.down:
            # The real gateway could not ask Evolution on its last check.
            session["state"] = "unknown"
            session["error"] = "Evolution did not answer: connection refused"
        services = []
        if self.lists_the_service:
            services.append(
                {
                    "name": FAKE_GATEWAY_SERVICE,
                    "state": self.service_state,
                    "forward_url": "http://bvp-orchestrator:8000/intake/evolution-webhook",
                    "state_since": "2026-10-25T08:00:00Z",
                    "last_successful_delivery_at": self.last_successful_delivery_at,
                    "last_delivery_at": self.last_successful_delivery_at,
                    "last_delivery_outcome": "delivered",
                }
            )
        return {
            "gateway": "whatsapp-gateway",
            "started_at": "2026-10-25T08:00:00Z",
            "session": session,
            "last_event_received_at": self.last_successful_delivery_at,
            "deliveries_waiting_to_retry": 0,
            "services": services,
        }

    def _send(self, endpoint: str, body: dict[str, Any]) -> httpx.Response:
        """Pass one send on to the fake Evolution, with the key only the gateway holds."""
        evolution_request = httpx.Request(
            "POST",
            f"{FAKE_EVOLUTION_URL}/message/{endpoint}/{FAKE_GATEWAY_INSTANCE}",
            json=body,
            headers={"apikey": PLACEHOLDER_EVOLUTION_API_KEY},
        )
        try:
            answer = self.evolution.handle(evolution_request)
        except httpx.HTTPError as error:
            return gateway_error(502, "evolution_unreachable", f"Evolution did not answer: {error}")
        if answer.is_error:
            return gateway_error(
                502,
                "evolution_refused",
                f"Evolution answered HTTP {answer.status_code}: {answer.text[:300]}",
                answer.status_code,
            )
        return httpx.Response(200, json={"sent": True, "message_id": answer.json()["key"]["id"]})

    def _set_state(self, name: str, body: dict[str, Any]) -> httpx.Response:
        if name != FAKE_GATEWAY_SERVICE:
            return gateway_error(403, "not_your_service", f"this token cannot act as {name!r}")
        if body.get("state") not in ("up", "down"):
            self.problems.append(f"state {body.get('state')!r} is neither up nor down")
            return httpx.Response(422, json={"detail": "state must be up or down"})
        self.service_state = body["state"]
        self.states_set.append(body["state"])
        return httpx.Response(200, json={"name": name, "state": self.service_state})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)
