"""Shared pytest fixtures for the orchestrator tests.

A "fixture" is something pytest builds for a test when the test names it
as a parameter. Here, any test that takes `harness` gets a brand-new
orchestrator with an empty database in its own temporary folder, wired to
fake WhatsApp/Evolution/Tailscale/Baja-app services. Nothing is shared
between tests and nothing touches the network.

WhatsApp works in two modes for one release (design §52): straight to
Evolution, or through the WhatsApp gateway. Every test in the files listed
in BOTH_WHATSAPP_MODES below that uses `harness` runs twice, once per mode,
with the same assertions: whatever the bot does for a volunteer must not
depend on the way it reaches WhatsApp. pytest shows the mode in the test's
name, e.g. `test_a_good_document...[whatsapp-gateway]`. A test that only
makes sense in one mode asks for it with `@pytest.mark.only_whatsapp_mode(...)`.
"""

import pytest

from orchestrator.testing.harness import (
    DIRECT_MODE,
    GATEWAY_MODE,
    OrchestratorHarness,
    build_harness,
)

# The test files about what goes to and comes from WhatsApp: intake (with the
# media download), the bot's replies and reactions, the welcome and vertical
# video messages, a filmmaker's other messages, and the Settings status block.
BOTH_WHATSAPP_MODES = {
    "test_intake",
    "test_bot_replies",
    "test_duplicate_videos",
    "test_vertical_reply",
    "test_welcome_message",
    "test_whatsapp_notes",
    "test_sender_messages",
    "test_admin_operations",
    "test_end_to_end",
}


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "only_whatsapp_mode(mode): run this test in one WhatsApp mode only (design §52)",
    )


def pytest_generate_tests(metafunc):
    """Give the listed files' harness tests one run per WhatsApp mode."""
    module_name = metafunc.module.__name__.rsplit(".", 1)[-1]
    if "whatsapp_mode" not in metafunc.fixturenames or module_name not in BOTH_WHATSAPP_MODES:
        return
    only = metafunc.definition.get_closest_marker("only_whatsapp_mode")
    modes = [only.args[0]] if only is not None else [DIRECT_MODE, GATEWAY_MODE]
    metafunc.parametrize("whatsapp_mode", modes)


@pytest.fixture
def whatsapp_mode() -> str:
    # The mode for every file not listed above. In the listed files the
    # parametrization above replaces this value.
    return DIRECT_MODE


@pytest.fixture
def harness(tmp_path, whatsapp_mode) -> OrchestratorHarness:
    # tmp_path is pytest's own fixture: an empty folder unique to this test.
    built = build_harness(tmp_path / "data", whatsapp_mode=whatsapp_mode)
    yield built
    built.client.close()
    built.context.database.close()
