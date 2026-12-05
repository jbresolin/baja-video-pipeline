"""The WhatsApp lines of Admin → Configurações → Situação, in both WhatsApp modes.

The Settings page ends with a read-only status block. Its WhatsApp lines
tell the admin whether the bot can work at all:

* in direct mode (the orchestrator talks to Evolution itself): the session
  state and Evolution's webhook, as before;
* in gateway mode (design §52): the session state as the WhatsApp gateway
  sees it and since when, then how this pipeline stands at the gateway:
  receiving messages or stopped, and when the last message was delivered.

These tests open the real page (review UI in front of the real orchestrator,
in memory) and read its text the way the admin would. The gateway is the
harness's fake one; its numbers below are fixed in
orchestrator/testing/fake_whatsapp_gateway.py.
"""

import re

import pytest

from orchestrator.testing.harness import ADMIN_NAME, ADMIN_PASSWORD, GATEWAY_MODE, build_harness
from shared.testing.credentials import PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN
from tests.review_ui.admin_browser import signed_in_browser
from tests.review_ui.english_guard import english_words_in, visible_text

SETTINGS = "/review/admin/settings"


@pytest.fixture
def gateway_harness(tmp_path):
    # A real in-memory orchestrator in gateway mode (users: joao admin, ana reviewer).
    built = build_harness(tmp_path / "data", whatsapp_mode=GATEWAY_MODE)
    yield built
    built.context.database.close()


@pytest.fixture
def gateway_admin(gateway_harness):
    # A browser signed in as the admin, on a review UI wired to that orchestrator.
    return signed_in_browser(gateway_harness, ADMIN_NAME, ADMIN_PASSWORD)


def status_block_html(browser) -> str:
    """The HTML of the "Situação" block of the Settings page."""
    html = browser.get(SETTINGS).text
    return html[html.index('<dl class="status-list">') : html.index("</dl>")]


def status_text(browser) -> str:
    """What a person reads in that block: tags removed, spaces collapsed."""
    without_tags = re.sub(r"<[^>]+>", " ", status_block_html(browser))
    return " ".join(without_tags.split())


def test_gateway_mode_shows_the_session_and_the_service_at_the_gateway(gateway_admin):
    # Set up: WhatsApp is connected and the pipeline's service is up (the fake's defaults).

    # Do: open the page.
    html = status_block_html(gateway_admin)
    text = status_text(gateway_admin)

    # Check: the first line says the account is reached through the gateway
    # and is connected, and since when. (A time is drawn by the page's own
    # <time> element, which the browser keeps current; the test reads the
    # moment it was given: the fake gateway's 09:30 UTC.)
    assert "WhatsApp (pelo gateway, instância baja-bot ) Conectado desde" in text, (
        "the session line must say gateway, the instance and the state"
    )
    assert '<time datetime="2026-10-25T09:30:00' in html, (
        "the session line must carry when the state last changed"
    )

    # Check: the second line says messages are arriving, and when the last
    # one was delivered (the fake gateway's 11:58 UTC).
    assert "Serviço video-pipeline no gateway Recebendo mensagens" in text, (
        "the service line must say the pipeline is receiving messages"
    )
    assert "última mensagem entregue:" in text and '<time datetime="2026-10-25T11:58:00' in html, (
        "the service line must say when the gateway last delivered a message"
    )

    # Check: the webhook line of direct mode is gone. The webhook is the
    # gateway's now, and showing "unknown" for it would only worry people.
    assert "Webhook" not in text, "gateway mode must not show Evolution's webhook line"


def test_gateway_mode_says_clearly_when_the_service_is_stopped(gateway_admin, gateway_harness):
    # Set up: down.sh was run, so the gateway drops this pipeline's messages.
    gateway_harness.gateway.service_state = "down"
    gateway_harness.gateway.last_successful_delivery_at = None

    # Do: open the page.
    text = status_text(gateway_admin)

    # Check: said in words, and no invented delivery time.
    assert "Parado: as mensagens não chegam" in text, (
        "a stopped service must be spelled out: videos sent now are lost"
    )
    assert "última mensagem entregue: nenhuma ainda" in text, (
        "with no delivery yet the page must say so instead of showing a time"
    )


def test_gateway_mode_shows_why_when_the_gateway_does_not_answer(gateway_admin, gateway_harness):
    # Set up: the gateway's container is stopped.
    gateway_harness.gateway.down = True

    # Do: open the page.
    response = gateway_admin.get(SETTINGS)
    text = status_text(gateway_admin)

    # Check: the page still opens, says there is no answer, and shows the
    # technical reason (kept in English, marked as such by the page).
    assert response.status_code == 200, "a stopped gateway must not break the Settings page"
    assert "Sem resposta" in text, "the session line must say nothing answered"
    assert "connection refused" in text, "the reason must be there for whoever fixes it"


def test_gateway_mode_lists_the_gateway_token_as_a_secret_without_its_value(gateway_admin):
    # Set up and do: open the page.
    html = gateway_admin.get(SETTINGS).text

    # Check: the token is named as configured, its value is nowhere, and the
    # Evolution key (which this orchestrator no longer holds) is not listed.
    assert "<code>BVP_WHATSAPP_GATEWAY_TOKEN</code>: configurado" in html, (
        "the gateway token must be listed as configured"
    )
    assert PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN not in html, "a secret's value is never shown"
    assert "BVP_EVOLUTION_API_KEY" not in html, "gateway mode has no Evolution key to list"


def test_the_gateway_lines_are_in_portuguese(gateway_admin):
    # Set up and do: read the status block as the guard does (it leaves out
    # <code> names and the technical reasons the page marks as English).
    text = visible_text(status_block_html(gateway_admin))

    # Check: no common English interface word slipped in (the same guard the
    # other pages use; "gateway" and "WhatsApp" are names and stay).
    assert english_words_in(text) == set(), "the new lines must be pt-BR like the rest"


def test_direct_mode_still_shows_evolution_and_its_webhook(admin):
    # Set up: `admin` is the usual browser, on an orchestrator in direct mode.

    # Do: open the page.
    text = status_text(admin)

    # Check: exactly the lines from before the gateway existed.
    assert "WhatsApp (Evolution, instância baja-bot ) Conectado" in text, (
        "direct mode must keep its Evolution line"
    )
    assert "Webhook ligado" in text, "direct mode must keep the webhook line"
    assert "gateway" not in text, "direct mode must not mention the gateway at all"
