""" "Restaurar" on a video that was discarded after processing (LIVESTACK-90, §51).

What this is for: a discard can be undone (LIVESTACK-38). For a video
discarded before the render, "Restaurar" puts it back where it was. For
one discarded after the render that is not possible: its clip left the
outbox and was withdrawn from the studio, so there is no delivery to go
back to.

What these tests prove:

* such a video is restored to `ready` (reviewed, waiting for a render),
  with the review data it had, and no current clip;
* it is then rendered and delivered again, as a new version;
* the request to the studio is dropped at the restore: nothing is
  withdrawn any more;
* the old rule about the raw still holds: after the grace period, with
  no copy of the raw left, the restore is refused (409 raw_unavailable).

What they do not cover: restore from the earlier states, unchanged
(test_discard_restore.py).
"""

import pytest

from orchestrator.background.sweepers import clean_inbox_once
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    FIRST_CLIP_PATH,
    SECOND_CLIP,
    confirm_withdrawn,
    deliver_to_studio,
    discard_delivered,
    enroll_master_and_studio,
    review_action,
    reviewed_job,
    start_render,
    studio_heartbeat,
    upload_to_outbox,
)

DAY_SECONDS = 24 * 3600
OFFLINE_SECONDS = 60  # past the 45 s window: a worker that said nothing is offline


@pytest.fixture
def fleet(harness):
    """The master PC and an up-to-date studio PC, both online."""
    return enroll_master_and_studio(harness)


# Each row: the state the video is discarded from. All four are "after
# processing started", and all four must be restored to `ready`.
PROCESSED_STAGES = [
    # The render was running: it was stopped, so it must start again.
    pytest.param("claimed", id="discarded while rendering"),
    # The clip was in the outbox: that file was removed at the discard.
    pytest.param("uploaded", id="discarded while in the outbox"),
    # The clip was in the studio: the studio was asked to withdraw it.
    pytest.param("done", id="discarded after delivery"),
]


@pytest.mark.parametrize("stage", PROCESSED_STAGES)
def test_a_video_discarded_after_processing_is_restored_to_ready(harness, fleet, stage):
    # Arrange: take the video to the row's stage and discard it there.
    job_id = reviewed_job(harness, fleet)
    if stage == "claimed":
        start_render(harness, fleet, job_id)
    elif stage == "uploaded":
        upload_to_outbox(harness, fleet, job_id)
    else:
        deliver_to_studio(harness, fleet, job_id)
    review_action(harness, job_id, "discard", acknowledge_delivered_clip=True)
    assert harness.job(job_id)["discarded_from"] == stage, (
        "the test needs a discard from that stage"
    )

    # Act: the reviewer clicks "Restaurar".
    response = review_action(harness, job_id, "restore")

    # Assert: back in the render queue with the same review, no current
    # clip, and nothing left of the discard.
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["state"] == "ready", "a processed video must be restored to ready"
    assert (job["prova"], job["car_number"], job["passagem"]) == ("Enduro", 42, 3), (
        "the review data must be kept"
    )
    assert job["clip"] is None, "the old clip is gone: the job must have no current clip"
    assert job["discarded_from"] is None and job["discard_grace_ends_at"] is None
    assert job["studio_withdrawal"] is None, "the request to the studio must be dropped"


def test_a_restored_video_is_rendered_and_delivered_again(harness, fleet):
    # Arrange: delivered, discarded, withdrawn by the studio, restored.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id, FIRST_CLIP)
    discard_delivered(harness, job_id)
    confirm_withdrawn(harness, fleet.studio, job_id, [FIRST_CLIP_PATH])
    review_action(harness, job_id, "restore")

    # Act: the master renders it again and the studio receives it.
    delivered_as = deliver_to_studio(harness, fleet, job_id, SECOND_CLIP)

    # Assert: finished again, as version 2 under its own name, and the
    # studio is asked to withdraw nothing.
    job = harness.job(job_id)
    assert job["state"] == "done", "the restored video must go through the whole line again"
    assert job["clip"]["version"] == 2, "the new render is a new version"
    assert delivered_as == "enduro/42/enduro-042-p3-v2.mp4", "delivered under the version's name"
    assert studio_heartbeat(harness, fleet)["clips_to_withdraw"] == [], (
        "a restored and delivered video must not be withdrawn"
    )


def test_restoring_before_the_studio_withdrew_drops_the_request(harness, fleet):
    # Arrange: delivered and discarded; the studio has not confirmed yet,
    # so the clip is still listed for withdrawal.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    discard_delivered(harness, job_id)
    assert len(studio_heartbeat(harness, fleet)["clips_to_withdraw"]) == 1

    # Act: the reviewer changes their mind and restores the video.
    review_action(harness, job_id, "restore")

    # Assert: the studio is no longer told to withdraw it. (The clip it
    # still has is replaced by the next delivery, like after a reprocess.)
    assert studio_heartbeat(harness, fleet)["clips_to_withdraw"] == [], (
        "a restored video must not be withdrawn"
    )


def test_a_restored_video_says_when_no_pc_can_render_it(harness, fleet):
    # Arrange: delivered and discarded; then the master, the only PC that
    # holds the raw, goes offline.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    discard_delivered(harness, job_id)
    harness.clock.advance(OFFLINE_SECONDS)

    # Act: the reviewer restores it.
    job = review_action(harness, job_id, "restore").json()

    # Assert: accepted, and the job says at once what it waits for (the
    # sentence the job page already shows in pt-BR).
    assert job["state"] == "ready"
    assert job["waiting_reason"] == (
        "waiting for a holder of the raw to come back online (or be resumed)"
    ), "the reviewer must see why the render is not starting"


def test_restore_is_refused_once_no_copy_of_the_raw_is_left(harness, fleet):
    # Arrange: delivered and discarded; the grace period passes, the VPS
    # drops its copy, and the master deleted its raw (its heartbeat no
    # longer lists it). Nobody can render the video again.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    discard_delivered(harness, job_id)
    harness.clock.advance(DAY_SECONDS + 1)
    clean_inbox_once(harness.context)
    harness.heartbeat(fleet.master, held_job_ids=[])

    # Act: the reviewer tries to restore it.
    response = review_action(harness, job_id, "restore")

    # Assert: refused with the existing error, and the job stays discarded.
    assert response.status_code == 409, "without the raw there is nothing to render"
    assert response.json()["error"]["code"] == "raw_unavailable"
    assert harness.job(job_id)["state"] == "discarded"
