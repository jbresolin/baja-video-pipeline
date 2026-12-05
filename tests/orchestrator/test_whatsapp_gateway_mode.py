"""Tests for gateway mode: the orchestrator reaching WhatsApp through the WhatsApp gateway.

Until now the orchestrator talked to Evolution itself. The Baja Bot account
is now owned by a separate always-on service, the WhatsApp gateway (design
§49, docs/whatsapp-gateway.md): Evolution posts every message to the
gateway, the gateway forwards it here unchanged, and this orchestrator sends
its replies through the gateway with a token of its own. For one release
both ways work, chosen by two environment variables.

What these tests prove:

* the switch: both gateway variables set means gateway mode (and then no
  Evolution key is needed), one alone is refused at startup;
* in gateway mode a video still comes in, is downloaded and answered, and
  nothing goes to Evolution except through the gateway;
* every way the gateway can fail is told to the admin in words;
* the Settings page's WhatsApp block reads the gateway's status.

The everyday behaviour (each reply text, each reaction, notes, duplicates)
is not repeated here: tests/orchestrator/conftest.py runs those test files
once per mode with the same assertions. The gateway here is a fake
(orchestrator/testing/fake_whatsapp_gateway.py) standing in front of the
fake Evolution; nothing in this repository can test the real one.
"""

import os

import pytest

from orchestrator.config import ConfigError, load_settings
from orchestrator.testing.fake_whatsapp_gateway import FAKE_WHATSAPP_GATEWAY_URL
from orchestrator.testing.harness import (
    GATEWAY_MODE,
    WEBHOOK_SECRET,
    OrchestratorHarness,
    build_harness,
)
from orchestrator.testing.scenarios import job_id_for_message, send_video
from shared.protocol import WEBHOOK_SECRET_HEADER
from shared.testing.credentials import (
    PLACEHOLDER_ADMIN_TOKEN,
    PLACEHOLDER_EVOLUTION_API_KEY,
    PLACEHOLDER_TAILSCALE_CLIENT_SECRET,
    PLACEHOLDER_WEBHOOK_SECRET,
    PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN,
    PLACEHOLDER_WRONG_PASSWORD,
)
from shared.testing.evolution_payloads import document_message_payload

# An invented filmmaker. The subscriber part starts with 0, which no real
# Brazilian line does.
FILMMAKER_PHONE = "5511000004321"

# Every setting the orchestrator needs apart from the WhatsApp ones.
SETTINGS_WITHOUT_WHATSAPP = {
    "admin_token": PLACEHOLDER_ADMIN_TOKEN,
    "webhook_secret": PLACEHOLDER_WEBHOOK_SECRET,
    "public_base_url": "https://review.example.test",
    "tailnet_base_url": "http://100.64.0.1:8080",
    "tailscale_oauth_client_id": "fake-client-id",
    "tailscale_oauth_client_secret": PLACEHOLDER_TAILSCALE_CLIENT_SECRET,
}


@pytest.fixture
def clean_environment(monkeypatch):
    # Remove any BVP_*/TAILSCALE_* variable of the developer's own shell, so
    # a settings test sees only what it sets itself. monkeypatch undoes it.
    for name in list(os.environ):
        if name.startswith(("BVP_", "TAILSCALE_")):
            monkeypatch.delenv(name)


@pytest.fixture
def gateway_harness(tmp_path) -> OrchestratorHarness:
    # A whole orchestrator in gateway mode: its WhatsApp calls go to the fake
    # gateway (harness.gateway), which passes them to the fake Evolution
    # (harness.evolution).
    built = build_harness(tmp_path / "data", whatsapp_mode=GATEWAY_MODE)
    yield built
    built.client.close()
    built.context.database.close()


def add_contact_with_welcome(harness) -> dict:
    """Add the filmmaker on Admin → Contatos with "send the welcome message" ticked."""
    response = harness.client.post(
        "/admin/contacts",
        json={"phone": FILMMAKER_PHONE, "send_welcome": True},
        auth=harness.admin_auth,
    )
    assert response.status_code == 201, response.text
    return response.json()["welcome"]


def whatsapp_status_block(harness) -> dict:
    """The read-only status block of GET /admin/settings."""
    response = harness.client.get("/admin/settings", auth=harness.admin_auth)
    assert response.status_code == 200, response.text
    return response.json()["status"]


# --- the switch between the two modes ---


def test_both_gateway_variables_select_gateway_mode_without_an_evolution_key(clean_environment):
    # Set up: the gateway's address and token, and no Evolution key at all.
    settings = load_settings(
        **SETTINGS_WITHOUT_WHATSAPP,
        whatsapp_gateway_url="http://whatsapp-gateway:8080",
        whatsapp_gateway_token=PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN,
    )

    # Check: gateway mode, under the service name the gateway's example config uses.
    assert settings.uses_whatsapp_gateway, "both variables set must mean gateway mode"
    assert settings.whatsapp_gateway_service == "video-pipeline", (
        "the default service name must match the gateway's example config"
    )
    assert settings.evolution_api_key.get_secret_value() == "", (
        "in gateway mode the orchestrator starts without any Evolution key"
    )


def test_without_the_gateway_variables_it_is_direct_mode_as_before(clean_environment):
    # Set up: an .env from before the gateway existed (only the Evolution key).
    settings = load_settings(
        **SETTINGS_WITHOUT_WHATSAPP, evolution_api_key=PLACEHOLDER_EVOLUTION_API_KEY
    )

    # Check: nothing changed for such an install.
    assert not settings.uses_whatsapp_gateway, "no gateway variables must mean direct mode"


def test_empty_gateway_variables_count_as_not_set(clean_environment):
    # Set up: docker compose passes a variable that is not in .env as an
    # empty string, so "empty" must behave exactly like "absent".
    settings = load_settings(
        **SETTINGS_WITHOUT_WHATSAPP,
        evolution_api_key=PLACEHOLDER_EVOLUTION_API_KEY,
        whatsapp_gateway_url="",
        whatsapp_gateway_token="",
    )

    # Check: still direct mode.
    assert not settings.uses_whatsapp_gateway, "empty gateway variables must mean direct mode"


HALF_CONFIGURED_CASES = [
    # Why: the token was forgotten. Without it every reply would get a 401.
    pytest.param(
        {"whatsapp_gateway_url": "http://whatsapp-gateway:8080"},
        "BVP_WHATSAPP_GATEWAY_TOKEN is not set",
        id="the URL without the token",
    ),
    # Why: the URL was forgotten. Silently falling back to Evolution would
    # hide the mistake until someone noticed the gateway got no replies.
    pytest.param(
        {"whatsapp_gateway_token": PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN},
        "BVP_WHATSAPP_GATEWAY_URL is not set",
        id="the token without the URL",
    ),
    # Why: neither way is configured, so the bot could not answer anybody.
    pytest.param(
        {},
        "BVP_EVOLUTION_API_KEY",
        id="no gateway variables and no Evolution key",
    ),
]


@pytest.mark.parametrize(("whatsapp_settings", "expected_message"), HALF_CONFIGURED_CASES)
def test_a_half_configured_whatsapp_mode_stops_the_start(
    clean_environment, whatsapp_settings, expected_message
):
    # Set up and do: start with these WhatsApp settings. In the first two
    # cases an Evolution key is present too, to show it does not rescue a
    # half-set gateway.
    if whatsapp_settings:
        whatsapp_settings = {
            **whatsapp_settings,
            "evolution_api_key": PLACEHOLDER_EVOLUTION_API_KEY,
        }
    with pytest.raises(ConfigError) as refused:
        load_settings(**SETTINGS_WITHOUT_WHATSAPP, **whatsapp_settings)

    # Check: the error names the variable to set.
    assert expected_message in str(refused.value), "the error must say which variable is missing"


# --- a video comes in and is answered, all through the gateway ---


def test_a_video_forwarded_by_the_gateway_becomes_a_job_and_gets_its_check_mark(gateway_harness):
    # Set up and do: a filmmaker sends a video. The gateway forwards
    # Evolution's webhook unchanged, adding its X-Gateway-* headers (the
    # harness posts with them in gateway mode).
    response, payload = send_video(gateway_harness, sender_phone=FILMMAKER_PHONE)

    # Check: accepted, and the encrypted file was fetched from the WhatsApp
    # CDN by the orchestrator itself, exactly as in direct mode. Media never
    # travels through the gateway.
    message_id = payload["data"]["key"]["id"]
    assert response.status_code == 202, "the forwarded webhook must be accepted like Evolution's"
    assert job_id_for_message(gateway_harness, message_id) is not None, (
        "the video must have become a job"
    )
    assert len(gateway_harness.cdn.requested_paths) == 1, (
        "the orchestrator must download the media from the CDN once"
    )

    # Check: the ✅ reached WhatsApp on that very message, and it went
    # through the gateway: Evolution saw the gateway's key, which the
    # orchestrator does not have.
    assert gateway_harness.evolution.reactions_on(message_id) == ["✅"], (
        "the video must get its check mark"
    )
    assert gateway_harness.evolution.reactions[0].api_key == PLACEHOLDER_EVOLUTION_API_KEY, (
        "the call to Evolution must carry the gateway's key"
    )
    assert gateway_harness.gateway.problems == [], (
        "the gateway must have accepted every request (right token, right shape)"
    )
    assert gateway_harness.evolution.problems == [], (
        "Evolution must have accepted every request the gateway passed on"
    )


def test_the_webhook_still_needs_the_shared_secret_in_gateway_mode(gateway_harness):
    # Set up: a well-formed event with the gateway's headers but a wrong secret.
    payload = document_message_payload(sender_phone=FILMMAKER_PHONE)
    headers = {**gateway_harness.webhook_headers, WEBHOOK_SECRET_HEADER: PLACEHOLDER_WRONG_PASSWORD}

    # Do: post it.
    response = gateway_harness.client.post(
        "/intake/evolution-webhook", json=payload, headers=headers
    )

    # Check: refused. The X-Gateway-* headers are information, not a key:
    # only the secret (the service's `forward_secret` at the gateway) opens the route.
    assert response.status_code == 401, "a post without the right secret must be refused"
    assert gateway_harness.webhook_headers[WEBHOOK_SECRET_HEADER] == WEBHOOK_SECRET, (
        "the gateway sends the same X-Webhook-Secret that Evolution used to send"
    )


def test_the_orchestrator_token_is_sent_to_the_gateway_and_to_nobody_else(gateway_harness):
    # Set up and do: one welcome message goes out.
    welcome = add_contact_with_welcome(gateway_harness)

    # Check: sent; the gateway accepted the token; and Evolution never saw
    # that token (it gets the gateway's own key).
    assert welcome["sent"] is True, "the welcome message must go out through the gateway"
    assert gateway_harness.gateway.problems == [], "the gateway must have accepted the token"
    [text] = gateway_harness.evolution.sent
    assert text.number == FILMMAKER_PHONE, "the text must go to the contact's number"
    assert text.api_key != PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN, (
        "the orchestrator's gateway token must never be passed on to Evolution"
    )


# --- every way the gateway can fail, told in words ---

FAILURE_CASES = [
    # Why: the gateway's container is stopped. The admin must be told it is
    # the gateway that did not answer, not WhatsApp.
    pytest.param(
        lambda harness: setattr(harness.gateway, "down", True),
        "gateway did not answer",
        id="the gateway is not running",
    ),
    # Why: the gateway is fine but Evolution behind it is stopped.
    pytest.param(
        lambda harness: setattr(harness.evolution, "down", True),
        "Evolution did not answer",
        id="Evolution is not running behind the gateway",
    ),
    # Why: Evolution answers but refuses (the WhatsApp session dropped). Its
    # own words must reach the admin, as they did in direct mode.
    pytest.param(
        lambda harness: setattr(harness.evolution, "refuse_texts_with", 500),
        "Connection Closed",
        id="Evolution refuses the text",
    ),
]


@pytest.mark.parametrize(("break_something", "expected_reason"), FAILURE_CASES)
def test_a_failed_send_tells_the_admin_why(gateway_harness, break_something, expected_reason):
    # Set up: one part of the chain is broken.
    break_something(gateway_harness)

    # Do: the admin adds a contact with the welcome message.
    welcome = add_contact_with_welcome(gateway_harness)

    # Check: the contact was still added (the helper insisted on 201), the
    # message was not sent, and the reason names what failed.
    assert welcome["sent"] is False, "a send that failed must be reported as not sent"
    assert expected_reason in welcome["error"], (
        f"the reason must say what failed, got: {welcome['error']}"
    )


def test_a_wrong_gateway_token_is_reported_as_the_gateway_s_refusal(tmp_path):
    # Set up: gateway mode, but .env holds a token the gateway does not know.
    harness = build_harness(
        tmp_path / "data",
        whatsapp_mode=GATEWAY_MODE,
        whatsapp_gateway_token=PLACEHOLDER_WRONG_PASSWORD,
    )

    # Do: try to send a welcome message.
    welcome = add_contact_with_welcome(harness)

    # Check: not sent, the reason is the gateway's refusal, and nothing
    # reached WhatsApp.
    assert welcome["sent"] is False, "a refused request is not a sent message"
    assert "this token belongs to no service" in welcome["error"], (
        "the admin must see that the gateway refused the token"
    )
    assert harness.evolution.sent == [], "a request the gateway refused must not reach WhatsApp"


def test_a_gateway_that_is_down_does_not_stop_a_video_from_coming_in(gateway_harness):
    # Set up: the gateway stops right after forwarding a webhook (so the
    # orchestrator's replies cannot go out).
    gateway_harness.gateway.down = True

    # Do: the forwarded video arrives.
    response, payload = send_video(gateway_harness, sender_phone=FILMMAKER_PHONE)

    # Check: the job exists all the same. A reply that cannot be sent is
    # logged and dropped; it must never cost a video.
    assert response.status_code == 202, "the webhook must still be accepted"
    assert job_id_for_message(gateway_harness, payload["data"]["key"]["id"]) is not None, (
        "the video must still become a job"
    )
    assert gateway_harness.evolution.reactions == [], "no reaction could be sent, and none was"


# --- the Settings page's WhatsApp block ---


def test_the_status_block_reads_the_gateway(gateway_harness):
    # Set up: the WhatsApp session is connected and the pipeline's service is up.

    # Do: read the Settings page's status block.
    status = whatsapp_status_block(gateway_harness)

    # Check: the session state and instance are the gateway's view.
    assert status["evolution"]["state"] == "open", "the session state comes from the gateway"
    assert status["evolution"]["instance"] == "baja-bot", "and so does the instance's name"
    assert status["evolution"]["error"] is None, "nothing is wrong"

    # Check: the webhook fields are empty. Evolution's webhook points at the
    # gateway now and is the gateway's business, not this page's.
    assert status["evolution"]["webhook_url"] is None, "no webhook URL in gateway mode"
    assert status["evolution"]["webhook_enabled"] is None, "no webhook state in gateway mode"

    # Check: the gateway block says how this pipeline stands at the gateway.
    assert status["whatsapp_gateway"] == {
        "service": "video-pipeline",
        "service_state": "up",
        "session_state_since": "2026-10-25T09:30:00Z",
        "last_successful_delivery_at": "2026-10-25T11:58:00Z",
    }, "the block must show the service's state and the gateway's two times"


def test_direct_mode_has_no_gateway_block(harness):
    # Set up and do: read the status block of an orchestrator in direct mode.
    status = whatsapp_status_block(harness)

    # Check: no gateway block, and the webhook is shown as before.
    assert status["whatsapp_gateway"] is None, "direct mode has no gateway to report on"
    assert status["evolution"]["webhook_enabled"] is True, "direct mode still shows the webhook"


STATUS_PROBLEM_CASES = [
    # Why: down.sh was run (or up.sh never was): messages are being dropped.
    pytest.param(
        lambda harness: setattr(harness.gateway, "service_state", "down"),
        {"state": "open", "service_state": "down", "error_has": None},
        id="the service is down at the gateway",
    ),
    # Why: the phone was unlinked. The page must show the real state.
    pytest.param(
        lambda harness: setattr(harness.evolution, "connection_state", "close"),
        {"state": "close", "service_state": "up", "error_has": None},
        id="the WhatsApp session is closed",
    ),
    # Why: the gateway could not ask Evolution. "unknown" is shown as no
    # state at all, with the gateway's reason.
    pytest.param(
        lambda harness: setattr(harness.evolution, "down", True),
        {"state": None, "service_state": "up", "error_has": "Evolution did not answer"},
        id="the gateway cannot reach Evolution",
    ),
    # Why: BVP_WHATSAPP_GATEWAY_SERVICE and the gateway's config disagree.
    pytest.param(
        lambda harness: setattr(harness.gateway, "lists_the_service", False),
        {"state": "open", "service_state": None, "error_has": "no service named 'video-pipeline'"},
        id="the gateway does not list this pipeline's service",
    ),
    # Why: the gateway itself is stopped. The page must still load.
    pytest.param(
        lambda harness: setattr(harness.gateway, "down", True),
        {"state": None, "service_state": None, "error_has": "connection refused"},
        id="the gateway is not running",
    ),
]


@pytest.mark.parametrize(("break_something", "expected"), STATUS_PROBLEM_CASES)
def test_the_status_block_shows_each_problem(gateway_harness, break_something, expected):
    # Set up: one thing is wrong.
    break_something(gateway_harness)

    # Do: read the status block (the helper insists the page answers 200).
    status = whatsapp_status_block(gateway_harness)

    # Check: the state, the service's state and the reason are what the admin needs to see.
    assert status["evolution"]["state"] == expected["state"], "the session state shown is wrong"
    assert status["whatsapp_gateway"]["service_state"] == expected["service_state"], (
        "the service state shown is wrong"
    )
    if expected["error_has"] is None:
        assert status["evolution"]["error"] is None, "there is no error to show"
    else:
        assert expected["error_has"] in status["evolution"]["error"], (
            f"the error must say what is wrong, got: {status['evolution']['error']}"
        )


def test_the_secrets_list_names_the_gateway_token_and_shows_no_value(gateway_harness):
    # Set up and do: read the whole Settings answer in gateway mode.
    response = gateway_harness.client.get("/admin/settings", auth=gateway_harness.admin_auth)
    secrets = response.json()["status"]["secrets"]

    # Check: the WhatsApp secret listed is the gateway token; the Evolution
    # key is not listed at all, because this orchestrator no longer has one.
    assert secrets["BVP_WHATSAPP_GATEWAY_TOKEN"] == "configured", (
        "the gateway token must be reported as configured"
    )
    assert "BVP_EVOLUTION_API_KEY" not in secrets, (
        "an Evolution key the orchestrator does not hold must not be listed"
    )
    assert PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN not in response.text, (
        "the token's value must never be in the answer"
    )
    assert FAKE_WHATSAPP_GATEWAY_URL not in response.text, (
        "the page reports the gateway's state, not its internal address"
    )
