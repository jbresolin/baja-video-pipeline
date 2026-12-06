"""The music pack in the worker's heartbeats, and Frota's requests coming back (LIVESTACK-87).

What this module is for: every 15 seconds the worker tells the
orchestrator where its music pack is, and declares the ability
"music_removal" only while the pack is ready. The answer may carry an
admin's request from the Frota page: install it, or remove it.

What these tests prove, with the in-memory fake orchestrator:
  * each heartbeat carries the pack's state, and "music_removal" is among
    the declared render features exactly when the pack is ready;
  * a request from Frota is carried out once, and the next heartbeat tells
    the orchestrator it was taken on (so it stops repeating it); a
    repeated answer or a restart never runs the same request twice;
  * an orchestrator from before this feature, which refuses the new
    heartbeat field, still gets heartbeats (without it);
  * a worker without a pack object (a studio) sends nothing about it.

What they do not cover: what an install does (test_pack_install.py).
"""

from shared.models import MusicPackCommand, MusicPackState
from tests.worker.music_pack.pack_fakes import build_test_pack
from worker.heartbeat import RETRY_RENDER_FEATURES_AFTER_SECONDS
from worker.render_features import DECLARED_RENDER_FEATURES

# What the orchestrator answers after an admin pressed the button on Frota.
INSTALL_REQUEST = MusicPackCommand(id="pedido-da-frota-0001", action="install")
REMOVE_REQUEST = MusicPackCommand(id="pedido-da-frota-0002", action="remove")


def give_the_worker_a_pack(harness, tmp_path):
    """The harness's heartbeats now speak for a pack built on fakes."""
    test = build_test_pack(tmp_path)
    harness.heartbeater._music_pack = test.pack
    return test


def test_a_heartbeat_says_the_pack_is_absent_and_declares_no_music_removal(harness, tmp_path):
    # Arrange: a PC with a supported GPU and no pack installed.
    give_the_worker_a_pack(harness, tmp_path)

    # Act: one heartbeat.
    harness.heartbeater.beat_once()

    # Assert: the report says "absent" with the GPU's name, and the PC
    # declares only what its version can do, not music removal.
    [sent] = harness.orchestrator.heartbeats
    assert sent.music_pack.state == MusicPackState.ABSENT, "the pack is not installed"
    assert sent.music_pack.gpu_name == "NVIDIA GeForce RTX 3060", "Frota shows the GPU"
    assert sent.render_features == DECLARED_RENDER_FEATURES, "no music removal without the pack"


def test_a_ready_pack_is_declared_as_the_music_removal_feature(harness, tmp_path):
    # Arrange: the pack is installed.
    test = give_the_worker_a_pack(harness, tmp_path)
    test.pack.start_install()

    # Act: one heartbeat.
    harness.heartbeater.beat_once()

    # Assert: the report says "ready" with the measured speed, and the PC
    # now declares "music_removal" on top of its version's features.
    [sent] = harness.orchestrator.heartbeats
    assert sent.music_pack.state == MusicPackState.READY, "the pack is ready"
    assert sent.music_pack.speed_x_realtime == 8.5, "the measured speed is reported"
    assert sent.render_features == [*DECLARED_RENDER_FEATURES, "music_removal"], (
        "only a ready pack makes the PC eligible for 'remove the music' renders"
    )


def test_an_install_request_from_frota_is_carried_out_and_acknowledged(harness, tmp_path):
    # Arrange: an admin pressed "Instalar remoção de música" for this PC.
    test = give_the_worker_a_pack(harness, tmp_path)
    harness.orchestrator.music_pack_command = INSTALL_REQUEST

    # Act: the heartbeat whose answer carries the request, then the next one.
    harness.heartbeater.beat_once()
    harness.heartbeater.beat_once()

    # Assert: the pack was installed, and the second heartbeat names the
    # request's id, which is how the orchestrator knows to stop repeating it.
    assert test.pack.status().state == MusicPackState.READY, "the request must be carried out"
    last_sent = harness.orchestrator.heartbeats[-1]
    assert last_sent.music_pack.last_command_id == "pedido-da-frota-0001", (
        "the worker must say which request it took on"
    )


def test_the_same_request_repeated_is_not_run_twice(harness, tmp_path):
    # Arrange: a remove request that the orchestrator keeps repeating
    # (it has not seen our acknowledgement yet), on a PC with the pack.
    test = give_the_worker_a_pack(harness, tmp_path)
    test.pack.start_install()
    harness.orchestrator.music_pack_command = REMOVE_REQUEST

    # Act: the first answer removes the pack; the volunteer then installs
    # it again by hand; the repeated answer arrives once more.
    harness.heartbeater.beat_once()
    assert test.pack.status().state == MusicPackState.ABSENT, "the first answer removes it"
    test.pack.start_install()
    harness.heartbeater.beat_once()

    # Assert: still installed. An old request must not undo what a person
    # did afterwards.
    assert test.pack.status().state == MusicPackState.READY, "a request is acted on only once"


def test_a_request_already_taken_on_survives_a_restart(harness, tmp_path):
    # Arrange: a remove request was carried out; then the worker restarts
    # (a new pack object reading the same folder) and the answer repeats.
    first = give_the_worker_a_pack(harness, tmp_path)
    first.pack.start_install()
    harness.orchestrator.music_pack_command = REMOVE_REQUEST
    harness.heartbeater.beat_once()
    after_restart = give_the_worker_a_pack(harness, tmp_path)
    after_restart.pack.start_install()

    # Act: the first heartbeat after the restart gets the same request again.
    harness.heartbeater.beat_once()

    # Assert: the id was remembered on disk, so nothing is removed.
    assert after_restart.pack.status().state == MusicPackState.READY, (
        "the taken-on request must be remembered across a restart"
    )


def test_an_older_orchestrator_refusing_the_field_still_gets_heartbeats(harness, tmp_path):
    # Arrange: the VPS runs an orchestrator from before contract 2.21.0,
    # which answers 400 to the unknown `music_pack` field.
    give_the_worker_a_pack(harness, tmp_path)
    harness.orchestrator.knows_music_pack = False

    # Act: one heartbeat.
    answer = harness.heartbeater.beat_once()

    # Assert: it got through (sent again without the field), still with the
    # render features, so leases are renewed and work goes on.
    [accepted] = harness.orchestrator.heartbeats
    assert answer is not None, "the heartbeat must not be lost"
    assert accepted.music_pack is None, "the field the old orchestrator refuses is left out"
    assert accepted.render_features == DECLARED_RENDER_FEATURES, "the rest is still sent"


def test_the_refused_field_is_tried_again_five_minutes_later(harness, tmp_path):
    # Arrange: an old orchestrator refused the field a moment ago...
    give_the_worker_a_pack(harness, tmp_path)
    harness.orchestrator.knows_music_pack = False
    harness.heartbeater.beat_once()

    # Act: ...then the VPS is updated, and five minutes pass.
    harness.orchestrator.knows_music_pack = True
    harness.heartbeater.beat_once()
    sent_right_after = harness.orchestrator.heartbeats[-1]
    harness.steady_clock.advance(RETRY_RENDER_FEATURES_AFTER_SECONDS + 1)
    harness.heartbeater.beat_once()
    sent_five_minutes_later = harness.orchestrator.heartbeats[-1]

    # Assert: left out at first (no refused round trip every 15 s), then
    # sent again.
    assert sent_right_after.music_pack is None, "left out while the refusal is fresh"
    assert sent_five_minutes_later.music_pack is not None, "tried again after five minutes"


def test_a_worker_without_a_pack_object_says_nothing_about_it(harness):
    # Arrange: the plain harness, as a studio PC is (it renders nothing).

    # Act: one heartbeat.
    harness.heartbeater.beat_once()

    # Assert: no report at all, so Frota shows nothing for it.
    [sent] = harness.orchestrator.heartbeats
    assert sent.music_pack is None, "no pack object, no report"
