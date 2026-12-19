"""The studio is asked to delete a rolled-back version, and only that one (LIVESTACK-92, §55).

What this is for: after "Voltar para a versão anterior", the version that
was removed must leave the studio PC (its file and its line in
latest.m3u). The studio already knows how to do that for a discarded
video (design §51): the answer to its heartbeat (the "I am alive" message
it sends every 15 s) lists the places to look and the SHA-256 (the
fingerprint of a file's content) of what to delete, and it deletes a file
only when its content has one of those fingerprints. The same list now
carries removed versions of videos that are not discarded.

What these tests prove:

* only the removed version's fingerprint is listed, never the version
  coming back, so the studio cannot delete what goes on air;
* the studio's confirmation stops the listing, and the version says
  "withdrawn";
* a confirmation only closes what the studio was told: a version removed
  in between is listed on the next heartbeat;
* a fingerprint that is also a live clip of another video is never listed;
* a studio PC whose worker is too old to understand the list is sent
  none, still gets the previous version delivered, and the job says that
  PC needs the update.

What they do not cover: what the studio does on its disk (the §51 tests in
tests/worker/test_studio_withdrawal.py, unchanged, and the end-to-end test).
"""

import pytest

from orchestrator.testing.scenarios import ask_next
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    SECOND_CLIP,
    Fleet,
    confirm_withdrawn,
    enroll_master_and_studio,
    reviewed_job,
    sha256_of,
)
from tests.orchestrator.hold_and_roll_back_helpers import (
    FIRST_NAME,
    SECOND_NAME,
    THIRD_CLIP,
    THIRD_NAME,
    archive_every_version,
    bring_back_kept_copy,
    deliver_version,
    master_heartbeat,
    reprocess,
    roll_back,
    studio_answer,
    studio_pulls_from_outbox,
    versions_by_number,
)


@pytest.fixture
def fleet(harness):
    """The master PC (able to upload the clips it keeps) and an up-to-date studio PC."""
    fleet = enroll_master_and_studio(harness)
    master_heartbeat(harness, fleet, [])
    return fleet


def delivered_versions(harness, fleet: Fleet, clips: list[bytes], *, passagem: int = 3) -> str:
    """Car 42's video with one delivered version per clip (a reprocess before each
    one after the first), all archived by the master. Returns the job id."""
    job_id = reviewed_job(harness, fleet, passagem=passagem)
    master_heartbeat(harness, fleet, [job_id])
    for number, clip in enumerate(clips, start=1):
        if number > 1:
            reprocess(harness, job_id, cut_in_s=float(number))
        deliver_version(harness, fleet, job_id, clip)
    archive_every_version(harness, fleet, job_id)
    return job_id


def test_only_the_removed_version_is_listed_for_deletion(harness, fleet):
    # Arrange: versions 1 and 2 delivered; back to version 1.
    job_id = delivered_versions(harness, fleet, [FIRST_CLIP, SECOND_CLIP])
    roll_back(harness, job_id)

    # Act: the studio's next heartbeat.
    listed = studio_answer(harness, fleet)["clips_to_withdraw"]

    # Assert: one entry for the job: where version 2 may be, and only its
    # fingerprint. Version 1's fingerprint is never there, so its file,
    # even at a listed name, can never be deleted.
    assert listed == [
        {
            "job_id": job_id,
            "relative_paths": [FIRST_NAME, SECOND_NAME],
            "sha256s": [sha256_of(SECOND_CLIP)],
        }
    ], "only version 2, by its fingerprint"


def test_the_confirmation_stops_the_list_and_the_version_says_withdrawn(harness, fleet):
    # Arrange: rolled back, and the studio was told.
    job_id = delivered_versions(harness, fleet, [FIRST_CLIP, SECOND_CLIP])
    roll_back(harness, job_id)
    studio_answer(harness, fleet)

    # Act: the studio deleted version 2 and confirms.
    response = confirm_withdrawn(harness, fleet.studio, job_id, [SECOND_NAME])

    # Assert: accepted; version 2 is "withdrawn"; nothing listed any more;
    # the job itself is not discarded and has no job-wide withdrawal.
    assert response.status_code == 200, response.text
    job = harness.job(job_id)
    assert versions_by_number(job)[2]["studio_withdrawal"]["state"] == "withdrawn"
    assert job["studio_withdrawal"] is None, "the video itself is not discarded"
    assert studio_answer(harness, fleet)["clips_to_withdraw"] == []


def test_a_confirmation_closes_only_what_the_studio_was_told(harness, fleet):
    # Arrange: three versions. Back to version 2, and the studio is told
    # to delete version 3 ...
    job_id = delivered_versions(harness, fleet, [FIRST_CLIP, SECOND_CLIP, THIRD_CLIP])
    roll_back(harness, job_id)
    bring_back_kept_copy(harness, fleet, job_id, SECOND_CLIP)
    studio_pulls_from_outbox(harness, fleet, job_id)
    studio_answer(harness, fleet)
    # ... but before it confirms, the reviewer goes back again, to version 1.
    roll_back(harness, job_id)

    # Act: the studio's confirmation (about version 3) arrives.
    confirm_withdrawn(harness, fleet.studio, job_id, [THIRD_NAME])

    # Assert: version 3 is withdrawn; version 2 still waits, and the next
    # heartbeat asks for it.
    versions = versions_by_number(harness.job(job_id))
    assert versions[3]["studio_withdrawal"]["state"] == "withdrawn"
    assert versions[2]["studio_withdrawal"]["state"] == "pending", (
        "version 2 was removed after the studio's answer: it must still be asked for"
    )
    listed = studio_answer(harness, fleet)["clips_to_withdraw"]
    assert listed[0]["sha256s"] == [sha256_of(SECOND_CLIP)]


def test_a_fingerprint_that_is_another_videos_live_clip_is_never_listed(harness, fleet):
    # Arrange: two jobs whose version 2 has the very same bytes (two copies
    # of one raw, reviewed the same way, render identical clips). Job A
    # rolls back; job B keeps that clip on air.
    job_a = delivered_versions(harness, fleet, [FIRST_CLIP, SECOND_CLIP], passagem=3)
    job_b = delivered_versions(harness, fleet, [b"other first " * 300, SECOND_CLIP], passagem=4)
    roll_back(harness, job_a)

    # Act: the studio's next heartbeat.
    listed = studio_answer(harness, fleet)["clips_to_withdraw"]

    # Assert: job A is listed with no fingerprint at all: the shared clip
    # is job B's clip on air and must stay.
    assert job_b != job_a
    assert listed == [{"job_id": job_a, "relative_paths": [FIRST_NAME, SECOND_NAME], "sha256s": []}]


def test_only_the_studio_is_told(harness, fleet):
    # Arrange: a roll back.
    job_id = delivered_versions(harness, fleet, [FIRST_CLIP, SECOND_CLIP])
    roll_back(harness, job_id)

    # Act: the master's heartbeat.
    answer = master_heartbeat(harness, fleet, [job_id])

    # Assert: the field is not in its answer.
    assert "clips_to_withdraw" not in answer


def test_an_older_studio_gets_the_previous_version_and_the_job_says_it_needs_the_update(
    harness,
):
    # Arrange: a studio PC on a worker from before 0.12.0: it declares no
    # "withdraw_clip". Versions 1 and 2 delivered, then back to version 1.
    harness.add_team(42, "Equipe Baja Exemplo")
    master = harness.enroll(WorkerRole.MASTER, "master", tailnet_address="100.70.0.1")
    old_studio = harness.enroll(WorkerRole.STUDIO, "estudio", tailnet_address="100.70.0.3")
    fleet = Fleet(master, old_studio)
    master_heartbeat(harness, fleet, [])
    job_id = delivered_versions(harness, fleet, [FIRST_CLIP, SECOND_CLIP])
    roll_back(harness, job_id)
    bring_back_kept_copy(harness, fleet, job_id, FIRST_CLIP)

    # Act: the old studio's heartbeat, and its request for work.
    answer = harness.heartbeat(old_studio)
    offer = ask_next(harness, old_studio, [TaskKind.DELIVER])

    # Assert: no list it would not understand; version 1 is still offered
    # to it (delivering is something every studio can do); version 2 says
    # the studio PC needs the update to delete it.
    assert "clips_to_withdraw" not in answer
    assert offer is not None and offer["sha256"] == sha256_of(FIRST_CLIP)
    withdrawal = versions_by_number(harness.job(job_id))[2]["studio_withdrawal"]
    assert withdrawal["state"] == "pending"
    assert withdrawal["studio_needs_update"] is True
