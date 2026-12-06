"""The orchestrator asks the studio to withdraw a discarded video's clip (LIVESTACK-90, §51).

What this is for: when a delivered video is discarded, its clip must
leave the studio PC too: its line in latest.m3u and its file. Only the
studio can do that, so the orchestrator tells it in the answer to its
heartbeat (the "I am alive" message every worker sends every 15 s), and
the studio confirms when it is done.

What these tests prove:

* the heartbeat answer lists the clip to withdraw, with where it was
  delivered and the SHA-256 (the fingerprint of the file's content) of
  every version, and only the studio gets that list;
* the list stops once the studio confirmed, and the job says "withdrawn";
* a studio PC whose worker is too old to understand the list gets none,
  and the job says that PC needs the update;
* a hash that is also the clip of a video that is NOT discarded is never
  listed, so the studio cannot delete a clip that is still wanted;
* a clip that reaches the studio just after the discard (pushed by a
  worker, or pulled from the outbox) is asked back too;
* only the studio may confirm.

What they do not cover: what the studio does on its disk
(tests/worker/test_studio_withdrawal.py) and what the job page shows
(tests/review_ui/test_discard_after_processing_page.py).
"""

import pytest

from orchestrator.testing.scenarios import claim_ok
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    FIRST_CLIP_PATH,
    SECOND_CLIP,
    SECOND_CLIP_PATH,
    Fleet,
    confirm_withdrawn,
    deliver_to_studio,
    discard_delivered,
    enroll_master_and_studio,
    review_action,
    reviewed_job,
    sha256_of,
    start_render,
    studio_ack,
    studio_heartbeat,
    upload_to_outbox,
)


@pytest.fixture
def fleet(harness):
    """The master PC and an up-to-date studio PC, both online."""
    return enroll_master_and_studio(harness)


@pytest.fixture
def discarded_after_delivery(harness, fleet):
    """Car 42's video, delivered to the studio and then discarded. Returns its job id."""
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id, FIRST_CLIP)
    discard_delivered(harness, job_id)
    return job_id


# --- What the studio is told ---


def test_the_studio_is_told_which_clip_to_withdraw(harness, fleet, discarded_after_delivery):
    # Act: the studio's next heartbeat.
    answer = studio_heartbeat(harness, fleet)

    # Assert: one clip to withdraw: the job, where its clip was delivered,
    # and the fingerprint of the delivered file.
    assert answer["clips_to_withdraw"] == [
        {
            "job_id": discarded_after_delivery,
            "relative_paths": [FIRST_CLIP_PATH],
            "sha256s": [sha256_of(FIRST_CLIP)],
        }
    ], "the studio must be told the job, the path and the hash of the delivered clip"


def test_every_delivered_version_is_listed(harness, fleet):
    # Arrange: version 1 delivered, a reprocess delivered version 2 (as
    # "…-v2.mp4", beside the first), then the video is discarded.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id, FIRST_CLIP)
    review_action(harness, job_id, "reprocess", cut_in_s=2.0)
    deliver_to_studio(harness, fleet, job_id, SECOND_CLIP)
    discard_delivered(harness, job_id)

    # Act: the studio's next heartbeat.
    listed = studio_heartbeat(harness, fleet)["clips_to_withdraw"][0]

    # Assert: both names and both fingerprints, so neither version stays.
    assert listed["relative_paths"] == [FIRST_CLIP_PATH, SECOND_CLIP_PATH], (
        "the first name and the -v2 name must both be listed"
    )
    assert listed["sha256s"] == [sha256_of(FIRST_CLIP), sha256_of(SECOND_CLIP)], (
        "the hash of every delivered version must be listed"
    )


def test_only_the_studio_is_told(harness, fleet, discarded_after_delivery):
    # Act: the master's heartbeat (it rendered the clip, but it is not the studio).
    answer = harness.heartbeat(fleet.master, held_job_ids=[discarded_after_delivery])

    # Assert: the field is not in its answer at all.
    assert "clips_to_withdraw" not in answer, "only the studio withdraws clips"


def test_a_video_discarded_before_any_delivery_is_not_listed(harness, fleet):
    # Arrange: a reviewed video nobody rendered, discarded.
    job_id = reviewed_job(harness, fleet)
    review_action(harness, job_id, "discard")

    # Act: the studio's next heartbeat.
    answer = studio_heartbeat(harness, fleet)

    # Assert: an empty list: the studio has nothing of that video.
    assert answer["clips_to_withdraw"] == [], "no clip was delivered, so none is withdrawn"


# --- The confirmation ---


def test_the_list_stops_after_the_studio_confirms(harness, fleet, discarded_after_delivery):
    job_id = discarded_after_delivery
    # Arrange: before the confirmation the job waits for the studio.
    assert harness.job(job_id)["studio_withdrawal"]["state"] == "pending"

    # Act: the studio deleted the file and says so.
    response = confirm_withdrawn(harness, fleet.studio, job_id, [FIRST_CLIP_PATH])

    # Assert: accepted; the job says "withdrawn" and when; the next
    # heartbeat no longer lists it.
    assert response.status_code == 200, response.text
    withdrawal = harness.job(job_id)["studio_withdrawal"]
    assert withdrawal["state"] == "withdrawn", "the job must say the clip left the studio"
    assert withdrawal["withdrawn_at"] is not None, "the job must say when"
    assert studio_heartbeat(harness, fleet)["clips_to_withdraw"] == [], (
        "a confirmed clip must not be listed again"
    )


def test_the_clip_stays_listed_until_the_studio_confirms(harness, fleet, discarded_after_delivery):
    # Arrange: the file is on air, so the studio could not delete it and
    # sent no confirmation. Three heartbeats pass.
    answers = [studio_heartbeat(harness, fleet) for _ in range(3)]

    # Assert: every one of them still lists the clip, so it is tried again.
    for answer in answers:
        listed_jobs = [clip["job_id"] for clip in answer["clips_to_withdraw"]]
        assert listed_jobs == [discarded_after_delivery], "an unconfirmed clip must be asked again"


def test_the_confirmation_is_written_in_the_jobs_history(harness, fleet, discarded_after_delivery):
    job_id = discarded_after_delivery

    # Act: the studio confirms, naming the file it deleted.
    confirm_withdrawn(harness, fleet.studio, job_id, [FIRST_CLIP_PATH])

    # Assert: the job's event log has a line for it, with the file name.
    events = harness.client.get(f"/jobs/{job_id}/events", auth=harness.reviewer_auth).json()
    withdrawn = [event for event in events["events"] if event["kind"] == "clip_withdrawn"]
    assert len(withdrawn) == 1, "the withdrawal must be in the job's history"
    assert FIRST_CLIP_PATH in withdrawn[0]["reason"], "the history must name the deleted file"


def test_only_the_studio_may_confirm(harness, fleet, discarded_after_delivery):
    # Act: the master tries to confirm in the studio's place.
    response = confirm_withdrawn(harness, fleet.master, discarded_after_delivery, [])

    # Assert: refused, and the job still waits for the studio.
    assert response.status_code == 403, "only the studio knows what is in its folder"
    assert harness.job(discarded_after_delivery)["studio_withdrawal"]["state"] == "pending"


def test_a_repeated_or_stray_confirmation_changes_nothing(harness, fleet):
    # Arrange: a finished video that was never discarded.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)

    # Act: the studio sends a confirmation for it (a late retry, say).
    response = confirm_withdrawn(harness, fleet.studio, job_id, [])

    # Assert: answered politely with the job's state, and nothing changed.
    assert response.status_code == 200, response.text
    assert response.json() == {"job_id": job_id, "state": "done"}
    assert harness.job(job_id)["studio_withdrawal"] is None, "a kept video has no withdrawal"


# --- A studio PC that was not updated ---


def test_an_old_studio_is_not_told_and_the_job_says_it_needs_the_update(harness):
    # Arrange: a studio PC on an installer from before this feature: its
    # heartbeats declare nothing about withdrawing clips.
    harness.add_team(42, "Equipe Baja Exemplo")
    master = harness.enroll(WorkerRole.MASTER, "master", tailnet_address="100.70.0.1")
    old_studio = harness.enroll(WorkerRole.STUDIO, "estudio", tailnet_address="100.70.0.3")
    fleet = Fleet(master, old_studio)
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    discard_delivered(harness, job_id)

    # Act: the old studio's heartbeat, and a look at the job.
    answer = harness.heartbeat(old_studio)
    withdrawal = harness.job(job_id)["studio_withdrawal"]

    # Assert: the old worker gets an answer exactly like before (no new
    # field), and the job page can say why the clip is still there.
    assert "clips_to_withdraw" not in answer, "an old worker must get the answer it knows"
    assert withdrawal["state"] == "pending"
    assert withdrawal["studio_needs_update"] is True, "the job must say the studio PC is too old"


def test_once_the_studio_is_updated_it_is_told(harness):
    # Arrange: the same old studio, with a discarded delivered video waiting.
    master = harness.enroll(WorkerRole.MASTER, "master", tailnet_address="100.70.0.1")
    studio = harness.enroll(WorkerRole.STUDIO, "estudio", tailnet_address="100.70.0.3")
    fleet = Fleet(master, studio)
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id)
    discard_delivered(harness, job_id)

    # Act: the studio PC is updated: its next heartbeat declares the ability.
    answer = studio_heartbeat(harness, fleet)

    # Assert: the waiting clip is listed at once, and the note is gone.
    assert [clip["job_id"] for clip in answer["clips_to_withdraw"]] == [job_id]
    assert harness.job(job_id)["studio_withdrawal"]["studio_needs_update"] is False


# --- Safety: never list a clip that is still wanted ---


def test_a_hash_shared_with_a_video_that_is_kept_is_not_listed(harness, fleet):
    # Arrange: two jobs whose clips are the very same bytes. It can happen
    # when the same video arrived twice and both copies were reviewed the
    # same way: the two renders come out identical. Both were delivered;
    # the first is then discarded, the second stays on air.
    discarded_copy = reviewed_job(harness, fleet)
    kept_copy = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, discarded_copy, FIRST_CLIP)
    deliver_to_studio(harness, fleet, kept_copy, FIRST_CLIP)
    discard_delivered(harness, discarded_copy)

    # Act: the studio's next heartbeat.
    listed = studio_heartbeat(harness, fleet)["clips_to_withdraw"][0]

    # Assert: the discarded job is listed, but without that hash: a file
    # with those bytes is the kept video's clip, and must not be deleted.
    assert listed["job_id"] == discarded_copy
    assert listed["sha256s"] == [], "a hash still in use by a kept video must never be listed"


# --- A clip that arrives after the discard ---


def test_a_clip_that_reaches_the_studio_after_the_discard_is_asked_back(harness, fleet):
    # Arrange: the master is rendering; the reviewer discards the video at
    # that moment (nothing delivered yet, so nothing to withdraw)...
    job_id = reviewed_job(harness, fleet)
    _, task = start_render(harness, fleet, job_id)
    review_action(harness, job_id, "discard")
    assert harness.job(job_id)["studio_withdrawal"] is None
    # ...but the master had already started pushing the clip to the studio.

    # Act: the studio stored it and sends its usual "delivered" message.
    ack = studio_ack(harness, fleet, job_id, FIRST_CLIP, task["clip_relative_path"])

    # Assert: the message is refused (the video stays discarded), and the
    # clip that just landed is listed for withdrawal with its hash.
    assert ack.status_code == 409, "a discarded video must not become delivered"
    assert harness.job(job_id)["state"] == "discarded"
    listed = studio_heartbeat(harness, fleet)["clips_to_withdraw"]
    assert listed == [
        {
            "job_id": job_id,
            "relative_paths": [FIRST_CLIP_PATH],
            "sha256s": [sha256_of(FIRST_CLIP)],
        }
    ], "the late clip must be asked back"


def test_a_late_clip_reopens_a_withdrawal_the_studio_had_confirmed(harness, fleet):
    # Arrange: version 1 delivered; a reprocess is being rendered when the
    # video is discarded; the studio withdraws version 1 and confirms.
    job_id = reviewed_job(harness, fleet)
    deliver_to_studio(harness, fleet, job_id, FIRST_CLIP)
    review_action(harness, job_id, "reprocess", cut_in_s=2.0)
    _, task = start_render(harness, fleet, job_id)
    discard_delivered(harness, job_id)
    confirm_withdrawn(harness, fleet.studio, job_id, [FIRST_CLIP_PATH])
    assert harness.job(job_id)["studio_withdrawal"]["state"] == "withdrawn"

    # Act: version 2, pushed just before the discard, lands in the studio.
    studio_ack(harness, fleet, job_id, SECOND_CLIP, task["clip_relative_path"])

    # Assert: the job waits for the studio again, and version 2 is listed.
    assert harness.job(job_id)["studio_withdrawal"]["state"] == "pending", (
        "a clip that arrived after the confirmation must be withdrawn too"
    )
    listed = studio_heartbeat(harness, fleet)["clips_to_withdraw"][0]
    assert sha256_of(SECOND_CLIP) in listed["sha256s"], "the late version's hash must be listed"
    assert SECOND_CLIP_PATH in listed["relative_paths"], "the late version's name must be listed"


def test_a_clip_pulled_from_the_outbox_during_the_discard_is_asked_back(harness, fleet):
    # Arrange: the clip waits in the VPS outbox and the studio has started
    # fetching it (it holds the "deliver" task) when the reviewer discards
    # the video. The studio, which had nothing of it a moment ago, already
    # confirmed "nothing left".
    job_id = reviewed_job(harness, fleet)
    upload_to_outbox(harness, fleet, job_id, FIRST_CLIP)
    lease_id, task = claim_ok(harness, fleet.studio, job_id, TaskKind.DELIVER)
    discard_delivered(harness, job_id)
    confirm_withdrawn(harness, fleet.studio, job_id, [])
    assert harness.job(job_id)["studio_withdrawal"]["state"] == "withdrawn"

    # Act: the download finishes after all, and the studio sends its usual
    # "I stored the clip from the outbox" message.
    ack = harness.client.post(
        f"/outbox/{job_id}/ack",
        json={
            "lease_id": lease_id,
            "sha256": sha256_of(FIRST_CLIP),
            "relative_path": task["clip_relative_path"],
        },
        headers=fleet.studio.headers,
    )

    # Assert: refused (the video stays discarded), and the copy the studio
    # now has is listed for withdrawal again.
    assert ack.status_code == 409, "a discarded video must not become delivered"
    assert harness.job(job_id)["studio_withdrawal"]["state"] == "pending", (
        "the clip that just landed must be withdrawn"
    )
    listed = studio_heartbeat(harness, fleet)["clips_to_withdraw"]
    assert [clip["sha256s"] for clip in listed] == [[sha256_of(FIRST_CLIP)]]
