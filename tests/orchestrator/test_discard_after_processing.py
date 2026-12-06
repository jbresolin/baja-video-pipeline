"""Discarding a video that was already processed (LIVESTACK-90, design §51).

What this is for: João was reviewing and found that a video already
rendered and delivered was one that should have been discarded. The job
page offered no way to do it: "Descartar" existed only before the render.

What these tests prove:

* "Descartar" is accepted from each of the four processed states:
  claimed (being rendered), uploaded (waiting in the VPS outbox),
  delivered and done (in the studio);
* the discard stops the work in progress and removes the outbox file;
* the passagem number of the discarded video is free again;
* a video whose clip may be in the studio is only discarded when the
  request says so explicitly (`acknowledge_delivered_clip`), so a script
  cannot do it by accident, and the refusal names that field;
* a video that was only being rendered, with nothing delivered, needs no
  such acknowledgement.

What they do not cover: what the studio then does with the clip
(test_clip_withdrawal.py here, tests/worker/test_studio_withdrawal.py on
the studio's side) and "Restaurar" (test_restore_after_processing.py).

Everything goes through the HTTP API, like the review page and the workers.
"""

import pytest

from shared.models import TaskKind
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    SECOND_CLIP,
    deliver_to_studio,
    discard_delivered,
    enroll_master_and_studio,
    review_action,
    reviewed_job,
    start_render,
    upload_to_outbox,
)


@pytest.fixture
def fleet(harness):
    """The master PC and the studio PC, both online."""
    return enroll_master_and_studio(harness)


def put_job_in_delivered(harness, job_id):
    """Leave a delivered job in the state `delivered` instead of `done`.

    The orchestrator moves delivered → done in the same instant, so no
    request can catch a job in between. The state exists for the moment a
    crash would leave it there, so this test writes it by hand.
    """
    with harness.context.database.transaction() as connection:
        connection.execute("UPDATE jobs SET state = 'delivered' WHERE id = ?", (job_id,))


# --- Each processed state accepts the discard ---


def test_a_video_being_rendered_is_discarded_and_the_render_is_stopped(harness, fleet):
    # Arrange: the master has taken the render of car 42's video (state claimed).
    job_id = reviewed_job(harness, fleet)
    lease_id, _ = start_render(harness, fleet, job_id)

    # Act: the reviewer discards it. Nothing was delivered yet, so the plain
    # request is enough.
    response = review_action(harness, job_id, "discard")

    # Assert: discarded, remembering it was being rendered...
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["state"] == "discarded", "a video being rendered must be discardable"
    assert job["discarded_from"] == "claimed", "the job must remember where it was discarded from"
    # ...the master is told to stop ("lost" means: stop that task)...
    beat = harness.heartbeat(fleet.master, current_lease_ids=[lease_id], held_job_ids=[job_id])
    assert beat["lease_status"] == {lease_id: "lost"}, "the render must be stopped"
    # ...and no clip existed, so there is nothing to take back from the studio.
    assert job["studio_withdrawal"] is None, "nothing was delivered, so nothing is withdrawn"


def test_a_video_waiting_in_the_outbox_is_discarded_and_its_outbox_file_removed(harness, fleet):
    # Arrange: the clip was uploaded to the VPS outbox and waits for the studio.
    job_id = reviewed_job(harness, fleet)
    upload_to_outbox(harness, fleet, job_id)
    outbox_file = harness.context.layout.outbox_path(job_id)
    assert harness.job(job_id)["state"] == "uploaded", "the test needs a job in the outbox"
    assert outbox_file.exists(), "the test needs the clip in the outbox"

    # Act: the reviewer discards it, confirming the notice about the studio.
    job = discard_delivered(harness, job_id)

    # Assert: discarded, the outbox file is gone, and the studio can no
    # longer be given the task of fetching it.
    assert job["state"] == "discarded", "a video waiting in the outbox must be discardable"
    assert job["discarded_from"] == "uploaded", "the job must remember where it was discarded from"
    assert not outbox_file.exists(), "the outbox file must be removed at the discard"
    claim = harness.client.post(
        f"/jobs/{job_id}/claim",
        json={"task_kind": str(TaskKind.DELIVER)},
        headers=fleet.studio.headers,
    )
    assert claim.status_code == 409, "the studio must not be able to fetch a discarded clip"


def test_a_delivered_video_is_discarded(harness, fleet):
    # Arrange: the clip is in the studio; the job stopped at `delivered`
    # (see put_job_in_delivered for why this is written by hand).
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    put_job_in_delivered(harness, job_id)

    # Act: the reviewer discards it, confirming the notice.
    job = discard_delivered(harness, job_id)

    # Assert: discarded from `delivered`.
    assert job["state"] == "discarded", "a delivered video must be discardable"
    assert job["discarded_from"] == "delivered", "the job must remember where it was discarded from"


def test_a_finished_video_is_discarded_and_the_studio_is_asked_to_withdraw_it(harness, fleet):
    # Arrange: the whole line ran; the clip is in the studio (state done).
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    assert harness.job(job_id)["state"] == "done", "the test needs a finished job"

    # Act: the reviewer discards it, confirming the notice.
    job = discard_delivered(harness, job_id)

    # Assert: discarded, the raws kept for the grace period like any
    # discard, and the clip is now waiting to be taken out of the studio.
    assert job["state"] == "discarded", "a finished video must be discardable"
    assert job["discarded_from"] == "done", "the job must remember where it was discarded from"
    assert job["discard_grace_ends_at"] is not None, "the raws must be kept for the grace period"
    assert job["studio_withdrawal"]["state"] == "pending", "the studio must be asked for the clip"


def test_the_passagem_of_a_discarded_video_is_free_again(harness, fleet):
    # Arrange: car 42's passagem 3 in Enduro was delivered.
    job_id = reviewed_job(harness, fleet, passagem=3)
    deliver_to_studio(harness, fleet, job_id)

    def passagens_taken_by_car_42():
        """What the job page's "other videos of this car" panel lists."""
        response = harness.client.get(
            "/review/car-videos",
            params={"prova": "Enduro", "car_number": 42},
            auth=harness.reviewer_auth,
        )
        assert response.status_code == 200, response.text
        return [item["passagem"] for item in response.json()["items"]]

    assert passagens_taken_by_car_42() == [3], "before the discard, passagem 3 is taken"

    # Act: the reviewer discards that video.
    discard_delivered(harness, job_id)

    # Assert: the car has no video with passagem 3 any more, so the number
    # can be given to the right video.
    assert passagens_taken_by_car_42() == [], "a discarded video must not hold its passagem"


# --- The explicit acknowledgement ---


# Each row: how far the video got before the reviewer tries to discard it
# without the acknowledgement. In all three a clip exists that is in the
# studio, or on its way there.
DELIVERED_OR_ON_ITS_WAY = [
    # The clip waits in the VPS outbox: the studio may be fetching it right now.
    pytest.param("uploaded", id="waiting in the outbox"),
    # The clip is in the studio folder and in latest.m3u.
    pytest.param("done", id="delivered to the studio"),
    # Version 1 is in the studio, version 2 is being rendered: still a
    # delivered clip, although the job itself is back at `claimed`.
    pytest.param("claimed again after a reprocess", id="reprocessing a delivered clip"),
]


@pytest.mark.parametrize("stage", DELIVERED_OR_ON_ITS_WAY)
def test_a_delivered_clip_is_not_discarded_without_the_acknowledgement(harness, fleet, stage):
    # Arrange: take the video as far as this row says.
    job_id = reviewed_job(harness, fleet)
    if stage == "uploaded":
        upload_to_outbox(harness, fleet, job_id)
    else:
        deliver_to_studio(harness, fleet, job_id)
    if stage == "claimed again after a reprocess":
        reprocess = review_action(harness, job_id, "reprocess", cut_in_s=2.0)
        assert reprocess.status_code == 200, reprocess.text
        start_render(harness, fleet, job_id)
    state_before = harness.job(job_id)["state"]

    # Act: a plain discard, as a script that does not know the rule would send.
    response = review_action(harness, job_id, "discard")

    # Assert: refused, the error names the field to send, and nothing changed.
    assert response.status_code == 422, "a delivered clip must not be discarded by accident"
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"] == {"field": "acknowledge_delivered_clip"}, (
        "the error must name the field"
    )
    assert "acknowledge_delivered_clip" in error["message"], "the sentence must name the field too"
    assert harness.job(job_id)["state"] == state_before, "a refused discard must change nothing"


def test_the_job_says_whether_a_discard_needs_the_acknowledgement(harness, fleet):
    # Arrange: one video still being rendered, one already in the studio.
    being_rendered = reviewed_job(harness, fleet, passagem=1)
    start_render(harness, fleet, being_rendered)
    in_studio = reviewed_job(harness, fleet, passagem=2)
    deliver_to_studio(harness, fleet, in_studio)

    # Act: read both jobs, as the job page does.
    first, second = harness.job(being_rendered), harness.job(in_studio)

    # Assert: only the delivered one makes the page show the notice.
    assert first["clip_may_be_in_studio"] is False, "nothing was delivered: no notice"
    assert second["clip_may_be_in_studio"] is True, "a delivered clip: the page must ask first"


def test_discarding_an_older_delivered_version_also_needs_the_acknowledgement(harness, fleet):
    # Arrange: version 1 was delivered, then the reviewer asked for a new
    # render, which has not started: the job is back at `ready`, and the
    # studio still plays version 1.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id, FIRST_CLIP)
    review_action(harness, job_id, "reprocess", cut_in_s=2.0)
    assert harness.job(job_id)["state"] == "ready", "the test needs a job waiting for a new render"

    # Act: a plain discard, then one with the acknowledgement.
    refused = review_action(harness, job_id, "discard")
    accepted = review_action(harness, job_id, "discard", acknowledge_delivered_clip=True)

    # Assert: `ready` alone would not need it, but version 1 is in the
    # studio, so it does; and the studio is asked to withdraw that version.
    assert refused.status_code == 422, "the clip still in the studio must be acknowledged"
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["studio_withdrawal"]["state"] == "pending"


def test_the_acknowledgement_is_harmless_when_nothing_was_delivered(harness, fleet):
    # Arrange: a reviewed video nobody rendered yet.
    job_id = reviewed_job(harness, fleet)

    # Act: discard it with the acknowledgement anyway.
    response = review_action(harness, job_id, "discard", acknowledge_delivered_clip=True)

    # Assert: accepted like a plain discard, with nothing to withdraw.
    assert response.status_code == 200, response.text
    assert response.json()["studio_withdrawal"] is None, "no clip, so no withdrawal"


def test_both_versions_of_a_reprocessed_clip_are_discarded_together(harness, fleet):
    # Arrange: version 1 delivered, then a reprocess delivered version 2.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id, FIRST_CLIP)
    review_action(harness, job_id, "reprocess", cut_in_s=2.0)
    deliver_to_studio(harness, fleet, job_id, SECOND_CLIP)

    # Act: the reviewer discards the video.
    job = discard_delivered(harness, job_id)

    # Assert: one discard covers every version; the job keeps the list of
    # them (the master's archive copies are left alone).
    assert job["state"] == "discarded"
    assert [version["version"] for version in job["clip_versions"]] == [1, 2], (
        "the discard must keep the record of both versions"
    )
