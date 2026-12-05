"""What the orchestrator asks of WhatsApp, whichever way it gets there (design §52).

Two clients offer exactly these calls:

* `WhatsAppGatewayClient` (clients/whatsapp_gateway.py): through the WhatsApp
  gateway, when BVP_WHATSAPP_GATEWAY_URL and BVP_WHATSAPP_GATEWAY_TOKEN are set;
* `EvolutionClient` (clients/evolution.py): straight to Evolution, as before.
  Kept for one release, to be removed after the first event on the gateway.

Everything else in the orchestrator uses `context.whatsapp` and does not
know which of the two it is.
"""

from typing import Any, Protocol

from shared.models import EvolutionStatus, WhatsAppGatewayStatus


def phone_number_from_jid(jid: str) -> str:
    """ "5511000001234@s.whatsapp.net" → "5511000001234" (what a send expects)."""
    return jid.split("@", 1)[0]


def message_key(remote_jid: str, message_id: str) -> dict[str, Any]:
    """The key of a message someone sent us, exactly as the webhook carried it."""
    return {"remoteJid": remote_jid, "fromMe": False, "id": message_id}


class WhatsAppClient(Protocol):
    """The calls both clients implement. None of them raises."""

    def send_text(
        self, recipient_jid: str, text: str, *, quoted: dict[str, Any] | None = None
    ) -> bool:
        """Send one text, optionally as a reply to `quoted` ({key, message}). True if accepted."""
        ...

    def send_text_reporting_failure(self, phone: str, text: str) -> str | None:
        """Send one text to `phone` (digits); None if accepted, else why not."""
        ...

    def send_reaction(self, key: dict[str, Any], emoji: str) -> bool:
        """React to one message (identified by its key) with `emoji`. True if accepted."""
        ...

    def whatsapp_status(self) -> tuple[EvolutionStatus, WhatsAppGatewayStatus | None]:
        """The Settings page's WhatsApp block; the second part only in gateway mode."""
        ...
