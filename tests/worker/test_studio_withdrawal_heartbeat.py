"""The studio hears about a discarded clip in its heartbeat, and confirms (LIVESTACK-90, §51).

Background for a beginner: every worker sends the orchestrator a
"heartbeat" every 15 seconds, and the answer carries instructions. For
the studio PC one of them is `clips_to_withdraw`: clips of videos that
were discarded after delivery. The studio removes them from its folder
and answers POST /jobs/{id}/clip-withdrawn when nothing is left.

What these tests prove:

* a listed clip is removed and the studio confirms, naming what it deleted;
* while the file is on air the studio does not confirm, and it does on
  the heartbeat after the file was released;
* a confirmation that did not get through is sent again on the next beat;
* the studio tells the orchestrator it can do this ("withdraw_clip");
* an orchestrator from before this feature sends no list, and nothing
  happens.

What they do not cover: which files are deleted and which never are
(test_studio_withdrawal.py). The orchestrator here is the fake one of
tests/worker/fake_orchestrator.py.
"""

import pytest

from shared.hashing import sha256_of_bytes
from shared.models import ClipToWithdraw, WorkerRole
from tests.worker.conftest import build_harness
from tests.worker.studio_withdrawal_helpers import (
    CAR_42_PATH,
    DISCARDED_CLIP,
    FilesOnAir,
    car_job,
    deliver,
    playlist_paths,
)
from worker.studio.placement import ClipHashCache, ClipPlacer

DISCARDED_JOB_ID = "job-car-42"


@pytest.fixture
def studio(tmp_path):
    """A studio worker talking to the fake orchestrator. Returns (harness, files).

    `files` is the Windows-like deleting of studio_withdrawal_helpers.py: a
    test adds a path to `files.open_files` to put that clip "on air".
    """
    harness = build_harness(tmp_path, role=WorkerRole.STUDIO)
    files = FilesOnAir()
    library = harness.env.studio_library
    library.placer = ClipPlacer(library.root, ClipHashCache(library.root), delete=files.delete)
    return harness, files


def clip_of_car_42_in_the_studio(harness):
    """Car 42's delivered clip in the studio folder, and the orchestrator
    listing it for withdrawal. Returns the clip's file."""
    clip_file = deliver(
        harness.env.studio_library,
        CAR_42_PATH,
        DISCARDED_CLIP,
        car_job(DISCARDED_JOB_ID, 42, 3),
    )
    harness.orchestrator.clips_to_withdraw = [
        ClipToWithdraw(
            job_id=DISCARDED_JOB_ID,
            relative_paths=[CAR_42_PATH],
            sha256s=[sha256_of_bytes(DISCARDED_CLIP)],
        )
    ]
    return clip_file


def test_a_listed_clip_is_removed_and_the_studio_confirms(studio):
    # Arrange: car 42's clip is in the studio and its video was discarded.
    harness, _ = studio
    clip_file = clip_of_car_42_in_the_studio(harness)

    # Act: one heartbeat.
    harness.heartbeater.beat_once()

    # Assert: the file and its playlist line are gone, and the studio
    # confirmed once, naming the file it deleted.
    assert not clip_file.exists(), "the discarded clip must be deleted"
    assert playlist_paths(harness.env.studio_library) == [], "and taken out of the playlist"
    [(job_id, confirmation)] = harness.orchestrator.clip_withdrawn
    assert job_id == DISCARDED_JOB_ID, "the confirmation must be for the discarded job"
    assert confirmation.deleted_relative_paths == [CAR_42_PATH], "it must name the deleted file"


def test_a_clip_on_air_is_confirmed_only_after_it_was_released(studio):
    # Arrange: the clip is playing, so its file cannot be deleted.
    harness, files = studio
    clip_file = clip_of_car_42_in_the_studio(harness)
    files.open_files.add(clip_file)

    # Act: two heartbeats while it is on air.
    harness.heartbeater.beat_once()
    harness.heartbeater.beat_once()

    # Assert: out of the playlist already, but the file is there and
    # nothing was confirmed, so the orchestrator keeps listing it.
    assert playlist_paths(harness.env.studio_library) == [], "it must leave the playlist at once"
    assert clip_file.exists(), "a file on air cannot be deleted"
    assert harness.orchestrator.clip_withdrawn == [], "no confirmation while the file is there"

    # Act again: the clip finished playing; the next heartbeat comes.
    files.open_files.clear()
    harness.heartbeater.beat_once()

    # Assert: deleted and confirmed.
    assert not clip_file.exists(), "the file must be deleted on the later heartbeat"
    assert len(harness.orchestrator.clip_withdrawn) == 1, "and confirmed then"


def test_a_confirmation_that_did_not_get_through_is_sent_again(studio):
    # Arrange: the orchestrator will fail to take the first confirmation
    # (a hiccup of the server or the network).
    harness, _ = studio
    clip_file = clip_of_car_42_in_the_studio(harness)
    harness.orchestrator.clip_withdrawn_calls_to_fail = 1

    # Act: the first heartbeat deletes the file but the confirmation fails.
    harness.heartbeater.beat_once()
    assert not clip_file.exists(), "the file is deleted on the first heartbeat"
    assert harness.orchestrator.clip_withdrawn == [], "the first confirmation did not arrive"

    # Act again: the clip is still listed, so the next heartbeat confirms.
    harness.heartbeater.beat_once()

    # Assert: confirmed now. Nothing was left to delete this time.
    [(job_id, confirmation)] = harness.orchestrator.clip_withdrawn
    assert job_id == DISCARDED_JOB_ID, "the confirmation must arrive on the next heartbeat"
    assert confirmation.deleted_relative_paths == [], "nothing was left to delete the second time"


def test_the_studio_says_it_can_withdraw_clips(studio):
    # Act: one heartbeat.
    harness, _ = studio
    harness.heartbeater.beat_once()

    # Assert: the heartbeat declares the ability, so the orchestrator
    # knows this studio PC is new enough to be asked.
    [sent] = harness.orchestrator.heartbeats
    assert "withdraw_clip" in sent.render_features, "the studio must declare the ability"


def test_an_orchestrator_from_before_this_feature_changes_nothing(studio):
    # Arrange: car 42's clip is in the studio; the orchestrator is an older
    # one whose heartbeat answer has no list at all.
    harness, _ = studio
    clip_file = clip_of_car_42_in_the_studio(harness)
    harness.orchestrator.clips_to_withdraw = None

    # Act: one heartbeat.
    harness.heartbeater.beat_once()

    # Assert: nothing is deleted and nothing is sent.
    assert clip_file.exists(), "without a list the studio deletes nothing"
    assert harness.orchestrator.clip_withdrawn == []
