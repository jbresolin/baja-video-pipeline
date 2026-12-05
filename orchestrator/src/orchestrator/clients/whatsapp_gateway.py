"""Bot replies and the WhatsApp status through the WhatsApp gateway (design §52).

The gateway (jbresolin/bajabot, folder gateway/) owns the Baja Bot account
and is the only holder of the Evolution API key. This orchestrator is one of
its services: it calls the gateway with its own token, and the gateway
forwards Evolution's webhook to POST /intake/evolution-webhook unchanged.
The calls and their shapes are the contract in docs/whatsapp-gateway.md:

    POST {BVP_WHATSAPP_GATEWAY_URL}/messages/text      Authorization: Bearer <token>
         {"number": "5511000001234", "text": "...",
          "quoted": {"key": {"id", "remoteJid", "fromMe"}, "message": {...}}}
    POST {BVP_WHATSAPP_GATEWAY_URL}/messages/reaction
         {"key": {"remoteJid": "...@lid", "fromMe": false, "id": "..."}, "reaction": "✅"}
    GET  {BVP_WHATSAPP_GATEWAY_URL}/status             (no token)

A send the gateway could not complete answers 502 with
{"error": {"code", "message", "evolution_status"}}; `message` is what
reviewers and admins are shown, so it is passed on as the reason.

As with the direct client, a reply that fails is logged and dropped: it must
never break intake.
"""

import logging
from datetime import datetime
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from orchestrator.clients.whatsapp import phone_number_from_jid
from shared.models import EvolutionStatus, WhatsAppGatewayStatus

logger = logging.getLogger(__name__)

# The gateway's word for "Evolution could not be asked".
SESSION_STATE_UNKNOWN = "unknown"


class GatewayAnswerModel(BaseModel):
    # The gateway may add fields; the orchestrator reads only these.
    model_config = ConfigDict(extra="ignore")


class GatewaySession(GatewayAnswerModel):
    instance: str
    state: str
    state_since: datetime | None = None
    error: str | None = None


class GatewayService(GatewayAnswerModel):
    name: str
    state: str
    last_successful_delivery_at: datetime | None = None


class GatewayStatusAnswer(GatewayAnswerModel):
    """The part of the gateway's GET /status this orchestrator reads."""

    session: GatewaySession
    services: list[GatewayService]


def refusal_reason(response: httpx.Response) -> str:
    """Why the gateway refused, in the gateway's own words when it gave them."""
    try:
        error = response.json()["error"]
        return f"gateway: {error['message']} ({error['code']})"
    except (ValueError, KeyError, TypeError):
        # Not the gateway's error shape (a proxy's page, FastAPI's 422...).
        return f"gateway: HTTP {response.status_code} {response.text[:200]}".strip()


class WhatsAppGatewayClient:
    def __init__(
        self, http_client: httpx.Client, base_url: str, token: str, service_name: str
    ) -> None:
        self._http = http_client
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._service_name = service_name

    def send_text(
        self, recipient_jid: str, text: str, *, quoted: dict[str, Any] | None = None
    ) -> bool:
        """Send one WhatsApp text, optionally as a reply to `quoted` ({key, message}).

        True if the gateway (and Evolution behind it) accepted it.
        """
        body: dict[str, Any] = {"number": phone_number_from_jid(recipient_jid), "text": text}
        if quoted is not None:
            body["quoted"] = quoted
        return self._post("/messages/text", body, f"bot reply to {recipient_jid}") is None

    def send_text_reporting_failure(self, phone: str, text: str) -> str | None:
        """Send one WhatsApp text to `phone` (digits); None if accepted, else why not.

        For the welcome message (LIVESTACK-44), whose failure the admin sees.
        """
        body = {"number": phone, "text": text}
        return self._post("/messages/text", body, f"welcome message to {phone}")

    def send_reaction(self, key: dict[str, Any], emoji: str) -> bool:
        """React to one message (identified by its key) with `emoji`. True if accepted."""
        body = {"key": key, "reaction": emoji}
        what = f"reaction to message {key.get('id')}"
        return self._post("/messages/reaction", body, what) is None

    def _post(self, path: str, body: dict[str, Any], what: str) -> str | None:
        """POST one request; None if accepted, else the reason (also logged)."""
        try:
            response = self._http.post(self._base_url + path, json=body, headers=self._headers)
        except httpx.HTTPError as error:
            # Some httpx errors have no message (a bare timeout): name the kind then.
            reason = f"gateway did not answer: {str(error) or type(error).__name__}"
            logger.warning("%s failed: %s", what, reason)
            return reason
        if response.is_error:
            reason = refusal_reason(response)
            logger.warning("%s failed: %s", what, reason)
            return reason
        return None

    def whatsapp_status(self) -> tuple[EvolutionStatus, WhatsAppGatewayStatus | None]:
        """The Settings page's WhatsApp block, read from the gateway's GET /status.

        Never raises: what could not be read is None, with the reason in
        the first part's `error`. The webhook fields stay None: Evolution's
        webhook belongs to the gateway now, not to this orchestrator.
        """
        session_status = EvolutionStatus(instance="?")
        gateway_status = WhatsAppGatewayStatus(service=self._service_name)
        try:
            response = self._http.get(self._base_url + "/status")
            response.raise_for_status()
            answer = GatewayStatusAnswer.model_validate_json(response.content)
        except httpx.HTTPError as error:
            session_status.error = f"gateway status: {str(error) or type(error).__name__}"
            return session_status, gateway_status
        except ValidationError:
            session_status.error = "gateway status: the answer is not the gateway's status"
            return session_status, gateway_status

        session = answer.session
        session_status.instance = session.instance
        # "unknown" means the gateway could not ask Evolution: no state to show.
        session_status.state = None if session.state == SESSION_STATE_UNKNOWN else session.state
        session_status.error = session.error
        gateway_status.session_state_since = session.state_since

        ours = [service for service in answer.services if service.name == self._service_name]
        if not ours:
            session_status.error = (
                f"the gateway has no service named {self._service_name!r} "
                "(BVP_WHATSAPP_GATEWAY_SERVICE, or the gateway's config file)"
            )
            return session_status, gateway_status
        gateway_status.service_state = ours[0].state
        gateway_status.last_successful_delivery_at = ours[0].last_successful_delivery_at
        return session_status, gateway_status
