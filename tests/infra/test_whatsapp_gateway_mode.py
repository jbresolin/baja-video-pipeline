"""Tests for up.sh, down.sh and compose-smoke.sh in gateway mode (README §8, design §49).

Until now up.sh pointed Evolution's webhook at the orchestrator and down.sh
switched it off. With the WhatsApp gateway, Evolution's webhook belongs to
the gateway for good. In gateway mode (BVP_WHATSAPP_GATEWAY_URL set in
.env) the scripts instead tell the gateway that this pipeline's service is
"up" or "down", and the smoke test reads the gateway's status. They must
never talk to Evolution at all.

We cannot run Docker or the gateway here, so, like tests/infra/test_up_down.py:

* the first group calls the decision functions in stack_ctl.py and
  smoke_checks.py directly, with the answers the gateway would give;
* the second group runs the real shell scripts with fake `docker` and
  `curl` programs first on PATH. The fake curl plays the gateway: it keeps
  the service's state in a file, checks the token, and logs every call.

Direct mode (no gateway variables) is still covered by test_up_down.py and
test_compose_smoke.py, unchanged.
"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shared.testing.credentials import (
    PLACEHOLDER_WEBHOOK_SECRET,
    PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN,
    PLACEHOLDER_WRONG_PASSWORD,
)
from tests.infra.test_compose_smoke import healthy_vps, run_smoke
from tests.infra.test_compose_smoke import linux_only as smoke_script_runs_here
from tests.infra.test_up_down import FAKE_DOCKER, FAKE_SMOKE, VPS_FOLDER, linux_only

ORCHESTRATOR_WEBHOOK_URL = "http://bvp-orchestrator:8000/intake/evolution-webhook"
# Where the scripts reach the gateway from the VPS host (the base stack's
# tailnet listener; an invented tailnet address).
GATEWAY_URL_FROM_HOST = "http://100.64.0.1:8082"
SERVICE = "video-pipeline"


def load_script(name: str):
    """stack_ctl.py and smoke_checks.py are scripts, not packages: load one from its file."""
    spec = importlib.util.spec_from_file_location(name, VPS_FOLDER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stack = load_script("stack_ctl")
smoke = load_script("smoke_checks")


def gateway_status(
    *,
    session_state: str = "open",
    session_error: str | None = None,
    service_state: str = "up",
    forward_url: str = ORCHESTRATOR_WEBHOOK_URL,
    service_name: str = SERVICE,
) -> str:
    """The gateway's GET /status body (docs/whatsapp-gateway.md), as text."""
    return json.dumps(
        {
            "gateway": "whatsapp-gateway",
            "started_at": "2026-12-05T10:00:00Z",
            "session": {
                "instance": "bajabot",
                "state": session_state,
                "state_since": "2026-12-05T10:00:05Z",
                "checked_at": "2026-12-05T14:00:00Z",
                "error": session_error,
            },
            "last_event_received_at": None,
            "deliveries_waiting_to_retry": 0,
            "services": [
                {
                    "name": service_name,
                    "state": service_state,
                    "forward_url": forward_url,
                    "state_since": "2026-12-05T13:55:00Z",
                    "last_successful_delivery_at": None,
                    "last_delivery_at": None,
                    "last_delivery_outcome": None,
                }
            ],
        }
    )


def statuses(lines: list[str]) -> list[str]:
    """PASS or FAIL of each result line, in order."""
    return [line.split("\t", 1)[0] for line in lines]


# --- Decisions: the answer to "set my service up/down" ----------------------------

STATE_RESULT_CASES = [
    # Why: the normal case for up.sh.
    pytest.param("200", '{"name": "video-pipeline", "state": "up"}', "up", "ok", "is up", id="up"),
    # Why: the normal case for down.sh; the operator is reminded nothing is kept.
    pytest.param(
        "200",
        '{"name": "video-pipeline", "state": "down"}',
        "down",
        "ok",
        "none is kept",
        id="down",
    ),
    # Why: the base stack is not running, or WHATSAPP_GATEWAY_URL is wrong.
    pytest.param("000", "", "up", "error", "WHATSAPP_GATEWAY_URL", id="no answer at all"),
    # Why: the token in .env is not the one in the gateway's config.yaml.
    pytest.param(
        "401",
        '{"error": {"code": "invalid_token", "message": "this token belongs to no service"}}',
        "up",
        "error",
        "BVP_WHATSAPP_GATEWAY_TOKEN",
        id="wrong token",
    ),
    # Why: the token is valid but for a service with another name.
    pytest.param(
        "403",
        '{"error": {"code": "not_your_service", "message": "..."}}',
        "up",
        "error",
        "BVP_WHATSAPP_GATEWAY_SERVICE",
        id="wrong service name",
    ),
    # Why: a proxy's error page, say. The status and the start of the body are shown.
    pytest.param("502", "<html>Bad Gateway</html>", "up", "error", "HTTP 502", id="a proxy error"),
    # Why: a 200 that does not confirm the state must not be taken as success.
    pytest.param(
        "200",
        '{"name": "video-pipeline", "state": "down"}',
        "up",
        "error",
        "not 'up'",
        id="a 200 with the other state",
    ),
    pytest.param("200", "not json", "up", "error", "not JSON", id="a 200 that is not JSON"),
]


@pytest.mark.parametrize(
    ("http_status", "body", "wanted", "expected_verdict", "expected_words"), STATE_RESULT_CASES
)
def test_the_answer_to_setting_the_state_is_read_carefully(
    http_status, body, wanted, expected_verdict, expected_words
):
    # Set up and do: read this answer to PUT /services/video-pipeline/state.
    verdict, message = stack.decide_gateway_state_result(http_status, body, SERVICE, wanted)

    # Check: ok or error, and words that tell the operator what to look at.
    assert verdict == expected_verdict, f"HTTP {http_status} must be read as {expected_verdict}"
    assert expected_words in message, f"the message must mention {expected_words!r}: {message}"


def test_the_state_body_is_what_the_gateway_expects():
    # Set up and do: build both bodies.
    up_body = stack.gateway_state_body("up")
    down_body = stack.gateway_state_body("down")

    # Check: exactly {"state": ...}. The gateway refuses unknown fields.
    assert up_body == {"state": "up"}, "the body to come up"
    assert down_body == {"state": "down"}, "the body to go down"


# --- Decisions: the smoke test's reading of the gateway's status -----------------


def test_a_healthy_gateway_passes_all_three_rows():
    # Set up and do: the status of a connected session with our service up.
    lines = smoke.check_gateway_status("200", gateway_status(), SERVICE, ORCHESTRATOR_WEBHOOK_URL)

    # Check: the gateway answers, the session is open, the service is up and
    # forwards to the orchestrator.
    assert statuses(lines) == ["PASS", "PASS", "PASS"], "a healthy gateway must pass every row"
    assert "whatsapp session (via gateway)\topen" in lines[1], "the session row must say open"
    assert f"up, forwards to {ORCHESTRATOR_WEBHOOK_URL}" in lines[2], (
        "the service row must say where its messages go"
    )


SMOKE_PROBLEM_CASES = [
    # Why: the phone was unlinked or WhatsApp dropped the session. Videos do not arrive.
    pytest.param(
        ("200", gateway_status(session_state="close")),
        ["PASS", "FAIL", "PASS"],
        "state 'close'",
        id="the WhatsApp session is closed",
    ),
    # Why: the gateway could not ask Evolution; its reason must be in the table.
    pytest.param(
        ("200", gateway_status(session_state="unknown", session_error="Evolution did not answer")),
        ["PASS", "FAIL", "PASS"],
        "Evolution did not answer",
        id="the gateway cannot reach Evolution",
    ),
    # Why: up.sh did not run (or down.sh did): every video would be dropped.
    pytest.param(
        ("200", gateway_status(service_state="down")),
        ["PASS", "PASS", "FAIL"],
        "its messages are dropped; run ./up.sh",
        id="our service is down at the gateway",
    ),
    # Why: the gateway's config sends our messages somewhere else.
    pytest.param(
        ("200", gateway_status(forward_url="http://old-orchestrator:8000/hook")),
        ["PASS", "PASS", "FAIL"],
        "old-orchestrator",
        id="the service forwards to another address",
    ),
    # Why: the names in .env and in the gateway's config do not match.
    pytest.param(
        ("200", gateway_status(service_name="videos")),
        ["PASS", "PASS", "FAIL"],
        "not in the gateway's config.yaml",
        id="the gateway has no service with our name",
    ),
    # Why: the base stack is down. One row, not three guesses.
    pytest.param(("000", ""), ["FAIL"], "no connection", id="the gateway does not answer"),
    pytest.param(("200", "<html>"), ["FAIL"], "unexpected answer", id="the answer is not JSON"),
]


@pytest.mark.parametrize(("answer", "expected_statuses", "expected_words"), SMOKE_PROBLEM_CASES)
def test_each_gateway_problem_fails_its_own_row(answer, expected_statuses, expected_words):
    # Set up and do: read this answer to GET /status.
    http_status, body = answer
    lines = smoke.check_gateway_status(http_status, body, SERVICE, ORCHESTRATOR_WEBHOOK_URL)

    # Check: the right row fails, and it says what to do about it.
    assert statuses(lines) == expected_statuses, "the wrong rows passed or failed"
    assert expected_words in "\n".join(lines), f"the table must mention {expected_words!r}"


# --- The scripts, end to end, with fake commands --------------------------------------

# Fake curl playing the orchestrator's /health and the WhatsApp gateway. The
# service's state lives in the file FAKE_GATEWAY_STATE ("up" or "down").
# FAKE_GATEWAY_DOWN=1 makes the gateway unreachable. Every call is logged
# with its full argument list (so a test can prove no secret was on the
# command line) and, apart from that, with the token the header file held.
FAKE_GATEWAY_CURL = """#!{python}
import json, os, sys
args = sys.argv[1:]
output = args[args.index("-o") + 1]
url = [arg for arg in args if arg.startswith("http")][-1]
method = args[args.index("-X") + 1] if "-X" in args else "GET"
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("curl " + " ".join(args) + "\\n")
headers = ""
for position, arg in enumerate(args):
    if arg == "-H" and args[position + 1].startswith("@"):
        headers += open(args[position + 1][1:]).read()
state_file = os.environ["FAKE_GATEWAY_STATE"]
status, body = "000", ""
if url.endswith("/health"):
    status, body = "200", '{"status":"ok"}'
elif "evo.test" in url:
    sys.exit("fake curl: Evolution must never be called in gateway mode: " + url)
elif os.environ.get("FAKE_GATEWAY_DOWN") == "1":
    pass
elif url.endswith("/services/video-pipeline/state") and method == "PUT":
    if "Authorization: Bearer " + os.environ["FAKE_GATEWAY_TOKEN"] not in headers:
        status = "401"
        body = '{"error": {"code": "invalid_token", "message": "this token belongs to no service"}}'
    else:
        sent = json.load(open(args[args.index("--data-binary") + 1].lstrip("@")))
        open(state_file, "w").write(sent["state"])
        with open(os.environ["FAKE_LOG"], "a") as log:
            log.write("gateway set " + sent["state"] + "\\n")
        status, body = "200", json.dumps({"name": "video-pipeline", "state": sent["state"]})
open(output, "w").write(body)
sys.stdout.write(status)
"""


def make_vps_in_gateway_mode(tmp_path: Path) -> dict[str, str]:
    """A VPS with the base stack (and its gateway) up and the pipeline down.

    Returns the environment to run the scripts with. The .env is a gateway
    mode one: it has NO Evolution variable at all.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in {
        "docker": FAKE_DOCKER.replace("{python}", sys.executable),
        "curl": FAKE_GATEWAY_CURL.replace("{python}", sys.executable),
        "smoke": FAKE_SMOKE,
    }.items():
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "PIPELINE_DOMAIN=review.test\nTAILSCALE_IP=100.64.0.1\n"
        f"BVP_WEBHOOK_SECRET={PLACEHOLDER_WEBHOOK_SECRET}\nBVP_ADMIN_TOKEN=admin\n"
        "CADDY_PIPELINE_DIR=/mnt/pipeline\n"
        "BVP_WHATSAPP_GATEWAY_URL=http://whatsapp-gateway:8080\n"
        f"BVP_WHATSAPP_GATEWAY_TOKEN={PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN}\n"
        f"WHATSAPP_GATEWAY_URL={GATEWAY_URL_FROM_HOST}\n"
    )
    confd = tmp_path / "conf.d"
    confd.mkdir()
    gateway_state = tmp_path / "gateway-service-state.txt"
    gateway_state.write_text("down")
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STACK_ENV_FILE": str(env_file),
        "STACK_CONFD_DIR": str(confd),
        "STACK_PYTHON": sys.executable,
        "STACK_SMOKE": str(bin_dir / "smoke"),
        "STACK_WAIT_SECONDS": "3",
        "STACK_POLL_SECONDS": "0",
        "FAKE_LOG": str(tmp_path / "calls.log"),
        "FAKE_GATEWAY_STATE": str(gateway_state),
        "FAKE_GATEWAY_TOKEN": PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN,
    }


def run(script: str, environment: dict[str, str]) -> subprocess.CompletedProcess:
    Path(environment["FAKE_LOG"]).write_text("")  # one run's calls at a time
    return subprocess.run(
        ["bash", str(VPS_FOLDER / script)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )


def calls(environment: dict[str, str]) -> str:
    return Path(environment["FAKE_LOG"]).read_text()


def service_state_at_gateway(environment: dict[str, str]) -> str:
    return Path(environment["FAKE_GATEWAY_STATE"]).read_text()


def change_env_line(environment: dict[str, str], old: str, new: str) -> None:
    env_file = Path(environment["STACK_ENV_FILE"])
    assert old in env_file.read_text(), f"{old!r} is not in the test .env"
    env_file.write_text(env_file.read_text().replace(old, new))


@linux_only
def test_up_sets_the_service_up_at_the_gateway_and_never_calls_evolution(tmp_path):
    # Set up: gateway mode, the pipeline's service still down at the gateway.
    environment = make_vps_in_gateway_mode(tmp_path)

    # Do: bring the stack up.
    completed = run("up.sh", environment)

    # Check: it finished, said what it did, and the gateway now has us "up".
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "gateway: service video-pipeline is up at the gateway" in completed.stdout, (
        "up.sh must say the service is up at the gateway"
    )
    assert service_state_at_gateway(environment) == "up", "the gateway must have been told"

    # Check: the request went to the gateway's address as seen from the host,
    # and no call at all went to Evolution: no webhook/find, no webhook/set.
    # (The fake curl also exits with an error on any Evolution URL.)
    log = calls(environment)
    assert "-X PUT" in log and f"{GATEWAY_URL_FROM_HOST}/services/video-pipeline/state" in log, (
        "the state must be set with PUT on the gateway"
    )
    assert "webhook" not in log, "Evolution's webhook must not be read or set in gateway mode"

    # Check: the order. Messages are let in only after the public routes are
    # installed, like the webhook in direct mode, and the smoke test runs last.
    assert log.index("caddy reload") < log.index("gateway set up"), (
        "the service goes up only once the routes are in place"
    )
    assert "SMOKE TABLE" in completed.stdout, "the smoke test must still run"


@linux_only
def test_the_gateway_token_never_appears_on_a_command_line(tmp_path):
    # Set up and do: a full up and a full down.
    environment = make_vps_in_gateway_mode(tmp_path)
    run("up.sh", environment)
    up_log = calls(environment)
    run("down.sh", environment)
    down_log = calls(environment)

    # Check: the token was sent (the fake gateway accepted it, or the state
    # would not have changed) but is in no argument of any command: other
    # users of the machine can read command lines with `ps`.
    assert "gateway set up" in up_log and "gateway set down" in down_log, (
        "both requests must have been accepted, which needs the token"
    )
    assert PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN not in up_log + down_log, (
        "the token must reach curl through a file, never as an argument"
    )


@linux_only
def test_up_twice_is_harmless(tmp_path):
    # Set up: the stack is already up.
    environment = make_vps_in_gateway_mode(tmp_path)
    run("up.sh", environment)

    # Do: run up.sh again.
    again = run("up.sh", environment)

    # Check: it succeeds and the service is simply still up.
    assert again.returncode == 0, again.stdout + again.stderr
    assert service_state_at_gateway(environment) == "up", "a second up.sh must leave it up"


@linux_only
def test_down_sets_the_service_down_before_stopping_anything(tmp_path):
    # Set up: the stack is up.
    environment = make_vps_in_gateway_mode(tmp_path)
    run("up.sh", environment)

    # Do: take it down.
    completed = run("down.sh", environment)

    # Check: done, the gateway has us "down", and the operator is told that
    # messages are now dropped, not kept.
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert service_state_at_gateway(environment) == "down", "the gateway must have been told"
    assert "messages are dropped, none is kept" in completed.stdout, (
        "down.sh must say what happens to messages from now on"
    )

    # Check: the order: first no more messages, then no more public routes,
    # then the containers stop. And again nothing went to Evolution.
    log = calls(environment)
    assert (
        log.index("gateway set down")
        < log.index("caddy reload")
        < log.index("down --remove-orphans")
    ), "messages must be stopped before the routes go and the containers stop"
    assert "webhook" not in log, "Evolution's webhook must not be touched in gateway mode"


UP_FAILURE_CASES = [
    # Why: the base stack (which runs the gateway) is not up.
    pytest.param(
        {"FAKE_GATEWAY_DOWN": "1"}, None, "did not answer at WHATSAPP_GATEWAY_URL", id="no gateway"
    ),
    # Why: .env and the gateway's config.yaml hold different tokens.
    pytest.param(
        {"FAKE_GATEWAY_TOKEN": PLACEHOLDER_WRONG_PASSWORD},
        None,
        "the gateway refused the token",
        id="wrong token",
    ),
    # Why: the token line was forgotten in .env. Caught before anything starts.
    pytest.param(
        {},
        (f"BVP_WHATSAPP_GATEWAY_TOKEN={PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN}\n", ""),
        "BVP_WHATSAPP_GATEWAY_TOKEN is not set",
        id="token missing from .env",
    ),
    # Why: the host-side address was forgotten (the container-side one is set).
    pytest.param(
        {},
        (f"WHATSAPP_GATEWAY_URL={GATEWAY_URL_FROM_HOST}\n", ""),
        "WHATSAPP_GATEWAY_URL is not set",
        id="host-side URL missing from .env",
    ),
]


@linux_only
@pytest.mark.parametrize(("fake_settings", "env_change", "expected_words"), UP_FAILURE_CASES)
def test_up_stops_with_a_clear_reason_when_the_gateway_step_cannot_work(
    tmp_path, fake_settings, env_change, expected_words
):
    # Set up: gateway mode with one thing wrong.
    environment = {**make_vps_in_gateway_mode(tmp_path), **fake_settings}
    if env_change is not None:
        change_env_line(environment, *env_change)

    # Do: try to bring the stack up.
    completed = run("up.sh", environment)

    # Check: exit code 2 (a step failed and up.sh stopped there), the reason
    # in words, and the service is not up at the gateway.
    assert completed.returncode == 2, completed.stdout + completed.stderr
    assert expected_words in completed.stderr, f"up.sh must say why: {completed.stderr}"
    assert service_state_at_gateway(environment) == "down", "the service must not be up"
    assert "SMOKE TABLE" not in completed.stdout, "the smoke test must not run after a failed step"


@linux_only
def test_down_still_stops_everything_when_the_gateway_does_not_answer(tmp_path):
    # Set up: the stack is up, then the gateway becomes unreachable.
    environment = make_vps_in_gateway_mode(tmp_path)
    run("up.sh", environment)
    environment["FAKE_GATEWAY_DOWN"] = "1"

    # Do: take the stack down.
    completed = run("down.sh", environment)

    # Check: exit code 1 (down, but a step needs a look), a warning that the
    # service may still be up at the gateway, and the containers were stopped
    # all the same.
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert "WARNING: gateway:" in completed.stdout, "the failed step must be a visible warning"
    assert "the service may still be up there" in completed.stdout, (
        "the warning must say what state things may be in"
    )
    assert "down --remove-orphans" in calls(environment), "the containers must stop regardless"


# --- compose-smoke.sh itself, in gateway mode --------------------------------------


def healthy_vps_in_gateway_mode(tmp_path: Path) -> dict[str, str]:
    """test_compose_smoke.py's healthy VPS, switched to gateway mode.

    Its .env loses every Evolution variable and gains the gateway ones, and
    the fake curl forgets Evolution's answers and learns the gateway's status.
    """
    environment = healthy_vps(tmp_path)
    env_file = Path(environment["SMOKE_ENV_FILE"])
    without_evolution = [
        line for line in env_file.read_text().splitlines() if "EVOLUTION" not in line
    ]
    env_file.write_text(
        "\n".join(without_evolution)
        + "\nBVP_WHATSAPP_GATEWAY_URL=http://whatsapp-gateway:8080\n"
        + f"BVP_WHATSAPP_GATEWAY_TOKEN={PLACEHOLDER_WHATSAPP_GATEWAY_TOKEN}\n"
        + f"WHATSAPP_GATEWAY_URL={GATEWAY_URL_FROM_HOST}\n"
    )
    answers_file = Path(environment["FAKE_CURL_ANSWERS"])
    answers = {
        url: answer
        for url, answer in json.loads(answers_file.read_text()).items()
        if "evo.test" not in url
    }
    answers[f"{GATEWAY_URL_FROM_HOST}/status"] = ["200", gateway_status()]
    answers_file.write_text(json.dumps(answers))
    return environment


def set_gateway_answer(environment: dict[str, str], status: str, body: str) -> None:
    answers_file = Path(environment["FAKE_CURL_ANSWERS"])
    answers = json.loads(answers_file.read_text())
    answers[f"{GATEWAY_URL_FROM_HOST}/status"] = [status, body]
    answers_file.write_text(json.dumps(answers))


@smoke_script_runs_here
def test_the_smoke_script_passes_in_gateway_mode_without_asking_evolution(tmp_path):
    # Set up: a healthy VPS in gateway mode. Its .env has no Evolution
    # variable, and the fake curl has no answer for any Evolution address
    # (a call there would come back "no connection" and fail a row).
    environment = healthy_vps_in_gateway_mode(tmp_path)

    # Do: run the smoke test.
    completed = run_smoke(environment)

    # Check: everything passes, with the three gateway rows in the table and
    # the two Evolution rows of direct mode gone.
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "ALL CHECKS PASSED" in completed.stdout, "a healthy gateway-mode VPS must pass"
    for row in (
        "whatsapp gateway /status",
        "whatsapp session (via gateway)",
        "gateway service video-pipeline",
    ):
        assert row in completed.stdout, f"the table must have the row {row!r}"
    assert "evolution instance state" not in completed.stdout, (
        "gateway mode must not check Evolution's instance itself"
    )
    assert "evolution webhook" not in completed.stdout, (
        "gateway mode must not check Evolution's webhook: it is the gateway's"
    )


@smoke_script_runs_here
def test_the_smoke_script_fails_when_the_service_is_down_at_the_gateway(tmp_path):
    # Set up: everything healthy, except that the gateway has our service
    # "down" (down.sh ran, or up.sh's gateway step failed).
    environment = healthy_vps_in_gateway_mode(tmp_path)
    set_gateway_answer(environment, "200", gateway_status(service_state="down"))

    # Do: run the smoke test.
    completed = run_smoke(environment)

    # Check: exit code 1 and one failed row that says what it means and what to do.
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert "1 CHECK(S) FAILED" in completed.stdout, "only the service row must fail"
    assert "its messages are dropped; run ./up.sh" in completed.stdout, (
        "the row must say videos are being dropped and how to fix it"
    )


@smoke_script_runs_here
def test_the_smoke_script_needs_the_host_side_gateway_address(tmp_path):
    # Set up: gateway mode, but the address the HOST uses to reach the
    # gateway is missing from .env (only the container-side one is there).
    environment = healthy_vps_in_gateway_mode(tmp_path)
    env_file = Path(environment["SMOKE_ENV_FILE"])
    kept_lines = [
        line
        for line in env_file.read_text().splitlines()
        if not line.startswith("WHATSAPP_GATEWAY_URL=")
    ]
    env_file.write_text("\n".join(kept_lines) + "\n")

    # Do: run the smoke test.
    completed = run_smoke(environment)

    # Check: it stops at once with exit code 2 and names the variable.
    assert completed.returncode == 2, completed.stdout + completed.stderr
    assert "WHATSAPP_GATEWAY_URL is not set" in completed.stderr, (
        "the missing variable must be named"
    )
