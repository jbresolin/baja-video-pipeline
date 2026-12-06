"""The workers' optional music pack, as the orchestrator and Frota see it (LIVESTACK-87).

What this module is for: a worker PC with an NVIDIA GPU can install a
"music pack" (its own Python environment and the Bandit v2 model). The PC
reports where its pack is in every heartbeat; an admin can ask a PC to
install or remove it from the Frota page, and the request travels back in
the heartbeat answer.

What these tests prove, through the HTTP API:
  * Frota shows each PC's last report (state, GPU, measured speed);
  * an admin's request reaches the PC in its next heartbeat answer, is
    repeated until the PC says it took it on, and never after that;
  * requests that cannot work are refused with the reason;
  * only an admin may ask;
  * a worker from before the pack is left alone.

What they do not cover: what the PC does with the request
(tests/worker/music_pack/).
"""

from shared.models import WorkerRole
from tests.orchestrator.music_removal_helpers import (
    PACK_ABSENT_REPORT,
    PACK_READY_REPORT,
    PACK_UNSUPPORTED_REPORT,
    worker_in_fleet,
)


def enroll_worker_pc(harness, name="PC da Marina"):
    """A volunteer's worker PC, enrolled, that has not sent a heartbeat yet."""
    return harness.enroll(WorkerRole.WORKER, name, heartbeat=False)


def ask_for_pack(harness, worker, action, auth=None):
    """What Frota's button sends: install (or repair) or remove the pack on `worker`."""
    return harness.client.post(
        f"/admin/workers/{worker.worker_id}/music-pack",
        json={"action": action},
        auth=auth or harness.admin_auth,
    )


def test_frota_shows_what_the_pc_last_reported(harness):
    # Arrange: a PC whose pack is installed.
    marina = enroll_worker_pc(harness)

    # Act: it sends a heartbeat with its report.
    harness.heartbeat(marina, music_pack=PACK_READY_REPORT)

    # Assert: Frota reads the state, the GPU and the measured speed.
    shown = worker_in_fleet(harness, marina)["music_pack"]
    assert shown["state"] == "ready", "Frota must show the pack as installed"
    assert shown["gpu_name"] == "NVIDIA GeForce RTX 3060", "and which GPU it runs on"
    assert shown["speed_x_realtime"] == 8.5, "and how fast it measured itself"
    assert shown["pending_action"] is None, "nobody asked for anything"


def test_a_worker_from_before_the_pack_shows_none_and_gets_no_command(harness):
    # Arrange: a PC still on an older Baja Worker, whose heartbeats do not
    # mention a music pack at all.
    old_pc = enroll_worker_pc(harness, "PC antigo do Rafael")

    # Act: it sends its usual heartbeat.
    answer = harness.heartbeat(old_pc)

    # Assert: Frota has nothing to show for it, and the answer carries no
    # command (an old worker would not know what to do with one).
    assert worker_in_fleet(harness, old_pc)["music_pack"] is None, "no report, nothing to show"
    assert answer.get("music_pack_command") is None, "no command for a worker that sent no report"


def test_an_install_request_reaches_the_pc_in_its_next_heartbeat_answer(harness):
    # Arrange: a PC that could have the pack and does not.
    marina = enroll_worker_pc(harness)
    harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)

    # Act: an admin presses "Instalar remoção de música" on Frota, then
    # the PC's next heartbeat comes in.
    asked = ask_for_pack(harness, marina, "install")
    answer = harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)

    # Assert: the request was accepted, Frota shows it as waiting, and the
    # heartbeat answer carries it with an id.
    assert asked.status_code == 200, asked.text
    assert asked.json()["music_pack"]["pending_action"] == "install", "Frota must show it waiting"
    command = answer["music_pack_command"]
    assert command["action"] == "install", "the PC must be told to install"
    assert command["id"], "every request has an id, so the PC can say it took it on"


def test_the_request_is_repeated_until_the_pc_says_it_took_it_on(harness):
    # Arrange: an install request waiting for Marina's PC.
    marina = enroll_worker_pc(harness)
    harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)
    ask_for_pack(harness, marina, "install")

    # Act: three heartbeats. The answer to the first is lost on the way
    # (the PC reports nothing new), so the second gets the request again.
    # The third heartbeat names the request's id: the PC has started.
    first_answer = harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)
    second_answer = harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)
    command_id = second_answer["music_pack_command"]["id"]
    started = {"state": "installing", "step": "python", "last_command_id": command_id}
    third_answer = harness.heartbeat(marina, music_pack=started)
    fourth_answer = harness.heartbeat(marina, music_pack=started)

    # Assert: the same request both times, then never again; Frota shows
    # the install running and nothing waiting.
    assert first_answer["music_pack_command"]["id"] == command_id, "a lost answer loses nothing"
    assert third_answer.get("music_pack_command") is None, "taken on: stop repeating it"
    assert fourth_answer.get("music_pack_command") is None, "and it must not come back"
    shown = worker_in_fleet(harness, marina)["music_pack"]
    assert shown["state"] == "installing", "Frota must show the install running"
    assert shown["step"] == "python", "and which step it is on"
    assert shown["pending_action"] is None, "nothing is waiting any more"


def test_a_newer_request_replaces_one_still_waiting(harness):
    # Arrange: an install request the PC has not picked up yet.
    marina = enroll_worker_pc(harness)
    harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)
    ask_for_pack(harness, marina, "install")

    # Act: the admin changes their mind and presses "Remover".
    ask_for_pack(harness, marina, "remove")
    answer = harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)

    # Assert: only the newest request is delivered.
    assert answer["music_pack_command"]["action"] == "remove", "the last request wins"


def test_an_install_is_refused_for_a_pc_that_cannot_have_the_pack(harness):
    # Arrange: an office laptop that reported it has no NVIDIA GPU.
    laptop = enroll_worker_pc(harness, "Notebook da secretaria")
    harness.heartbeat(laptop, music_pack=PACK_UNSUPPORTED_REPORT)

    # Act: an admin asks it to install the pack anyway.
    asked = ask_for_pack(harness, laptop, "install")

    # Assert: refused with the reason, and nothing is left waiting.
    assert asked.status_code == 409, "an install that cannot work must be refused"
    assert "NVIDIA" in asked.json()["error"]["message"], "the refusal must say why"
    assert worker_in_fleet(harness, laptop)["music_pack"]["pending_action"] is None


def test_a_request_is_refused_for_a_worker_that_never_reported_a_pack(harness):
    # Arrange: a PC on an older Baja Worker.
    old_pc = enroll_worker_pc(harness, "PC antigo do Rafael")
    harness.heartbeat(old_pc)

    # Act: an admin asks it to install the pack.
    asked = ask_for_pack(harness, old_pc, "install")

    # Assert: refused, naming the version it needs.
    assert asked.status_code == 409, "an old worker cannot install the pack"
    assert "0.13.0" in asked.json()["error"]["message"], "the refusal must name the version"


def test_only_an_admin_may_ask_and_unknown_workers_are_404(harness):
    # Arrange: a PC that could have the pack.
    marina = enroll_worker_pc(harness)
    harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)

    # Act: a reviewer (not an admin) tries; then an admin names a PC that
    # does not exist.
    by_reviewer = ask_for_pack(harness, marina, "install", auth=harness.reviewer_auth)
    unknown = harness.client.post(
        "/admin/workers/no-such-worker/music-pack",
        json={"action": "install"},
        auth=harness.admin_auth,
    )

    # Assert: the reviewer is refused and the unknown PC is "not found".
    assert by_reviewer.status_code == 403, "installing software on a PC is an admin's decision"
    assert unknown.status_code == 404, "an unknown worker id must be 'not found'"


def test_the_request_is_written_to_the_admin_audit(harness):
    # Arrange: a PC that could have the pack.
    marina = enroll_worker_pc(harness)
    harness.heartbeat(marina, music_pack=PACK_ABSENT_REPORT)

    # Act: an admin asks for the install.
    ask_for_pack(harness, marina, "install")

    # Assert: the Workers area of the audit has a line naming the PC and
    # what was asked.
    audit = harness.client.get("/admin/audit?area=workers", auth=harness.admin_auth).json()
    lines = [event for event in audit["events"] if event["kind"] == "music_pack_requested"]
    assert len(lines) == 1, "one request, one audit line"
    assert "PC da Marina" in lines[0]["reason"], "the line must name the PC"
    assert "install" in lines[0]["reason"], "and what was asked of it"
