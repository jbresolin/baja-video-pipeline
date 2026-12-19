""" "Voltar para a versão anterior": the previous version back on air (LIVESTACK-92, §55).

What this is for: a reviewer reprocessed a video, the new version reached
the studio, and it turns out worse than the one before. "Voltar" removes
the current version (the studio is asked to delete it, by its content
fingerprint, as for a discarded video) and delivers the previous version
again: the very same file, fetched from where it is kept (the master's
archive), never rendered again.

What these tests prove:

* a roll back from version 2 to 1: version 2 is marked removed (who,
  when), the review goes back to what made version 1, the master is asked
  to bring version 1 back to the VPS, and the studio then gets version 1
  under its own name, with the same SHA-256 as before;
* the request must carry the reviewer's confirmation;
* several roll backs in a row (v3 → v2 → v1) work, and a later reprocess
  makes version 4 (numbers are never reused);
* with one version left, the action is not offered and is refused;
* a version kept nowhere is refused, and nothing changes;
* a version rendered before review data was kept per version: the roll
  back still works and says the review could not be restored;
* a copy that arrives for a version no longer wanted never reaches the outbox.

What they do not cover: what the studio is told to delete
(test_roll_back_withdrawal.py) and the job page (tests/review_ui).
"""

import pytest

from orchestrator.testing.scenarios import ask_next, claim, claim_ok, path_of, upload_in_chunks
from shared.models import TaskKind
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    SECOND_CLIP,
    enroll_master_and_studio,
    reviewed_job,
    sha256_of,
)
from tests.orchestrator.hold_and_roll_back_helpers import (
    FIRST_NAME,
    SECOND_NAME,
    THIRD_CLIP,
    archive_every_version,
    bring_back_kept_copy,
    deliver_version,
    master_heartbeat,
    outbox_file,
    reprocess,
    roll_back,
    studio_pulls_from_outbox,
    version_action,
    versions_by_number,
)


@pytest.fixture
def fleet(harness):
    """The master PC (able to upload the clips it keeps) and an up-to-date studio PC."""
    fleet = enroll_master_and_studio(harness)
    master_heartbeat(harness, fleet, [])
    return fleet


@pytest.fixture
def two_versions_on_air(harness, fleet):
    """Car 42's video: version 1 (cut in 1 s) delivered, then version 2 (cut in 2 s)
    delivered after a reprocess; the master archived both. Returns the job id."""
    job_id = reviewed_job(harness, fleet)
    master_heartbeat(harness, fleet, [job_id])
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0)
    deliver_version(harness, fleet, job_id, SECOND_CLIP)
    archive_every_version(harness, fleet, job_id)
    return job_id


# --- The roll back itself ---


def test_the_job_offers_to_go_back_to_the_previous_version(harness, fleet, two_versions_on_air):
    # Act: read the job.
    job = harness.job(two_versions_on_air)

    # Assert: version 2 is current, and "Voltar" would bring back version 1.
    assert job["clip"]["version"] == 2
    assert job["roll_back_to_version"] == 1, "Voltar must be offered, towards version 1"


def test_rolling_back_removes_version_two_and_restores_the_review(
    harness, fleet, two_versions_on_air
):
    job_id = two_versions_on_air

    # Act: "Voltar para a versão anterior", confirmed.
    job = roll_back(harness, job_id)

    # Assert: version 2 removed by the reviewer and asked back from the
    # studio; version 1 current again, waiting to be delivered from a kept
    # copy; the cut is back at 1 s, as when version 1 was made.
    removed = versions_by_number(job)[2]
    assert (removed["state"], removed["removal"], removed["removed_by"]) == (
        "removed",
        "rolled_back",
        "ana",
    )
    assert removed["studio_withdrawal"]["state"] == "pending", "the studio must delete it"
    assert job["state"] == "uploaded", "version 1 is on its way to the studio again"
    assert job["clip"]["sha256"] == sha256_of(FIRST_CLIP), "version 1 is the clip again"
    assert job["clip"]["relative_path"] == FIRST_NAME, "under its own name"
    assert job["kept_copy_return"]["version"] == 1, "it comes back from a kept copy"
    assert job["cut_in_s"] == 1.0, "the review that made version 1 is back"
    assert job["roll_back_to_version"] is None, "only version 1 is left: nothing before it"


def test_version_one_comes_back_from_the_archive_and_reaches_the_studio_unchanged(
    harness, fleet, two_versions_on_air
):
    job_id = two_versions_on_air
    roll_back(harness, job_id)
    # Arrange: before the copy is back, the studio has nothing to take.
    assert ask_next(harness, fleet.studio, [TaskKind.DELIVER]) is None

    # Act: the master uploads its archived copy; then the studio pulls it.
    upload_task = bring_back_kept_copy(harness, fleet, job_id, FIRST_CLIP)
    deliver_task = studio_pulls_from_outbox(harness, fleet, job_id)

    # Assert: the master was asked for exactly version 1 from its archive;
    # the studio got the same bytes (same SHA-256), under version 1's name.
    assert (upload_task["version"], upload_task["sha256"]) == (1, sha256_of(FIRST_CLIP))
    assert upload_task["archive_relative_path"] == FIRST_NAME
    assert path_of(upload_task["upload_url"]) == f"/jobs/{job_id}/kept-clip-upload"
    assert deliver_task["sha256"] == sha256_of(FIRST_CLIP), "never a new rendering"
    assert deliver_task["clip_relative_path"] == FIRST_NAME
    job = harness.job(job_id)
    assert job["state"] == "done", "version 1 is on air again"
    assert job["kept_copy_return"] is None, "nothing is waiting any more"


def test_the_roll_back_needs_the_reviewers_confirmation(harness, fleet, two_versions_on_air):
    # Act: the request without the confirmation (an old page, a script).
    response = version_action(harness, two_versions_on_air, "roll-back-version")

    # Assert: refused with 422, naming the field to send; nothing changed.
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"]["field"] == "acknowledge_delivered_clip"
    assert harness.job(two_versions_on_air)["clip"]["version"] == 2, "nothing changed"


def test_with_one_version_left_going_back_is_not_offered(harness, fleet):
    # Arrange: a video with a single delivered version.
    job_id = reviewed_job(harness, fleet)
    deliver_version(harness, fleet, job_id, FIRST_CLIP)

    # Act: read the job, and send "Voltar" anyway.
    job = harness.job(job_id)
    response = version_action(harness, job_id, "roll-back-version", acknowledge_delivered_clip=True)

    # Assert: not offered, and refused (that would be "Descartar").
    assert job["roll_back_to_version"] is None
    assert response.status_code == 409, response.text


def test_three_roll_backs_in_a_row_and_numbers_are_never_reused(harness, fleet):
    # Arrange: three delivered versions, all archived by the master.
    job_id = reviewed_job(harness, fleet)
    master_heartbeat(harness, fleet, [job_id])
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0)
    deliver_version(harness, fleet, job_id, SECOND_CLIP)
    reprocess(harness, job_id, cut_in_s=3.0)
    deliver_version(harness, fleet, job_id, THIRD_CLIP)
    archive_every_version(harness, fleet, job_id)

    # Act: back to version 2, delivered; then back to version 1, delivered.
    roll_back(harness, job_id)
    bring_back_kept_copy(harness, fleet, job_id, SECOND_CLIP)
    second = studio_pulls_from_outbox(harness, fleet, job_id)
    roll_back(harness, job_id)
    bring_back_kept_copy(harness, fleet, job_id, FIRST_CLIP)
    first = studio_pulls_from_outbox(harness, fleet, job_id)

    # Assert: each came back under its own name; versions 2 and 3 are
    # removed; a reprocess now makes version 4, never a reused number.
    assert second["clip_relative_path"] == SECOND_NAME
    assert first["clip_relative_path"] == FIRST_NAME
    job = harness.job(job_id)
    states = {number: version["state"] for number, version in versions_by_number(job).items()}
    assert states == {1: "published", 2: "removed", 3: "removed"}
    assert job["cut_in_s"] == 1.0, "the review of version 1"
    reprocess(harness, job_id, cut_in_s=4.0)
    _, task = claim_ok(harness, fleet.master, job_id, TaskKind.PROCESS)
    assert task["clip_relative_path"].endswith("-v4.mp4"), "the next rendering is version 4"


def test_a_version_kept_nowhere_is_refused_and_nothing_changes(harness, fleet):
    # Arrange: two delivered versions, but the master never archived them
    # and no PC reports keeping them.
    job_id = reviewed_job(harness, fleet)
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0)
    deliver_version(harness, fleet, job_id, SECOND_CLIP)
    before = harness.job(job_id)

    # Act: "Voltar", confirmed.
    response = version_action(harness, job_id, "roll-back-version", acknowledge_delivered_clip=True)

    # Assert: a clear error; version 2 is still current and nothing is removed.
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "kept_copy_missing"
    after = harness.job(job_id)
    assert after["version"] == before["version"], "nothing was saved"
    assert [v["state"] for v in after["clip_versions"]] == ["published", "published"]


def test_a_copy_of_a_version_no_longer_wanted_never_reaches_the_outbox(harness, fleet):
    # Arrange: three versions; back to version 2; the master claims the
    # upload of version 2 ... and meanwhile the reviewer goes back to 1.
    job_id = reviewed_job(harness, fleet)
    master_heartbeat(harness, fleet, [job_id])
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0)
    deliver_version(harness, fleet, job_id, SECOND_CLIP)
    reprocess(harness, job_id, cut_in_s=3.0)
    deliver_version(harness, fleet, job_id, THIRD_CLIP)
    archive_every_version(harness, fleet, job_id)
    roll_back(harness, job_id)
    lease_id, task = claim_ok(harness, fleet.master, job_id, TaskKind.UPLOAD_CLIP)
    roll_back(harness, job_id)

    # Act: the master's upload of version 2 arrives late.
    late = upload_in_chunks(
        harness, fleet.master, path_of(task["upload_url"]), lease_id, SECOND_CLIP
    )

    # Assert: refused; the outbox is empty, and version 1 is what is wanted.
    assert late.status_code in (404, 409), late.text
    assert not outbox_file(harness, job_id).exists(), "the wrong clip must never be in the outbox"
    assert harness.job(job_id)["kept_copy_return"]["version"] == 1


def test_the_studio_is_never_offered_to_bring_a_clip_back(harness, fleet, two_versions_on_air):
    # Arrange: a roll back waiting for version 1's kept copy.
    roll_back(harness, two_versions_on_air)

    # Act: the studio asks whether it should upload anything.
    response = claim(harness, fleet.studio, two_versions_on_air, TaskKind.UPLOAD_CLIP)

    # Assert: no: it is where the clip is going, not where it comes from.
    assert response.status_code == 409


def test_older_versions_without_review_data_still_roll_back(harness, fleet, two_versions_on_air):
    # Arrange: pretend version 1 was rendered before review data was kept
    # per version (as for every clip made before this change).
    with harness.context.database.transaction() as connection:
        connection.execute(
            "UPDATE clip_versions SET review_json = NULL WHERE job_id = ? AND version = 1",
            (two_versions_on_air,),
        )

    # Act: roll back to it.
    job = roll_back(harness, two_versions_on_air)

    # Assert: done, version 1 says its review data was not kept, and the
    # review stays as it was (cut in 2 s, version 2's).
    assert job["clip"]["version"] == 1
    assert versions_by_number(job)[1]["review_data_kept"] is False
    assert job["cut_in_s"] == 2.0, "the review cannot be restored, so it is left alone"
