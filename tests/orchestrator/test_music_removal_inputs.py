"""Is a delivered clip still what the review asks for, music-wise? (LIVESTACK-87)

What this module is for: every delivered clip remembers what it was
rendered from (its "render inputs"), and the job page warns when the
review now asks for something else. The music choice and the reduce level
are such inputs.

What these tests prove:
  * a clip delivered with its music shows as out of date once the review
    says "remover", and no longer once the review says "manter" again;
  * changing the Settings' reduce level flags clips made with "reduzir",
    and only those;
  * the clip records what the worker reports it did;
  * "Sem áudio" hides the music choice: a silent clip is never flagged
    for it.

What they do not cover: the sentences the job page shows for it
(tests/review_ui/test_music_option_page.py).
"""

import hashlib

from orchestrator.testing.scenarios import SAMPLE_CLIP, claim_ok, review_to_ready
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.music_removal_helpers import (
    FEATURES_WITH_THE_PACK,
    enroll_master_declaring,
    job_held_by,
    save_review,
)
from tests.orchestrator.test_render_inputs import report_inputs


def deliver_clip_reporting_the_music(harness, master, studio, job_id):
    """The master renders the job, reports what it did with the music, and the studio confirms.

    Returns the task the master was given.
    """
    lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)
    clip_sha256 = hashlib.sha256(SAMPLE_CLIP).hexdigest()
    reported = report_inputs(
        harness,
        master,
        job_id,
        lease_id,
        task,
        clip_sha256,
        no_audio=task["no_audio"],
        music=task["music"],
        music_reduce_db=task["music_reduce_db"],
    )
    assert reported.status_code == 204, reported.text
    acknowledged = harness.client.post(
        f"/jobs/{job_id}/delivered",
        json={
            "sha256": clip_sha256,
            "size_bytes": len(SAMPLE_CLIP),
            "relative_path": task["clip_relative_path"],
        },
        headers=studio.headers,
    )
    assert acknowledged.status_code == 200, acknowledged.text
    return task


def delivered_job(harness, **review_fields):
    """A job reviewed with `review_fields`, rendered by a PC with the pack and on the studio box."""
    harness.client.patch("/admin/settings", json={"event_id": "26BR"}, auth=harness.admin_auth)
    master = enroll_master_declaring(harness, FEATURES_WITH_THE_PACK)
    studio = harness.enroll(WorkerRole.STUDIO, "PC do estúdio", tailnet_address="100.70.0.3")
    job_id = job_held_by(harness, master)
    if review_fields:
        save_review(harness, job_id, **review_fields)
    review_to_ready(harness, job_id, car_number=42, passagem=3)
    deliver_clip_reporting_the_music(harness, master, studio, job_id)
    return job_id


def test_a_clip_delivered_with_music_is_out_of_date_once_the_review_says_remove(harness):
    # Arrange: car 42's clip went on air with its music.
    job_id = delivered_job(harness)

    # Act: the reviewer hears a pop song in it and saves "remover".
    job = save_review(harness, job_id, music="remove")

    # Assert: the clip on air no longer matches, and the reason is the music.
    assert job["clip_inputs"]["clip"]["music"] == "keep", "the clip on air kept its music"
    assert job["clip_inputs"]["now"]["music"] == "remove", "a render now would remove it"
    assert job["clip_inputs"]["changed"] == ["music"], "only the music differs"


def test_going_back_to_keep_makes_the_clip_match_again(harness):
    # Arrange: the same clip, with "remover" saved afterwards.
    job_id = delivered_job(harness)
    save_review(harness, job_id, music="remove")

    # Act: the reviewer changes their mind.
    job = save_review(harness, job_id, music="keep")

    # Assert: nothing differs any more.
    assert job["clip_inputs"]["changed"] == [], "the clip on air matches the review again"


def test_a_new_reduce_level_flags_clips_made_with_reduzir(harness):
    # Arrange: a clip delivered with the music reduced by the default 18 dB.
    job_id = delivered_job(harness, music="reduce")
    recorded = harness.job(job_id)["clip_inputs"]["clip"]
    assert recorded["music"] == "reduce", "the clip must record that it reduced the music"
    assert recorded["music_reduce_db"] == -18.0, "and by how much"

    # Act: an admin decides -18 dB is not enough and sets -24 dB.
    harness.client.patch("/admin/settings", json={"music_reduce_db": -24}, auth=harness.admin_auth)

    # Assert: the clip on air is flagged; a reprocess would use -24 dB.
    job = harness.job(job_id)
    assert job["clip_inputs"]["now"]["music_reduce_db"] == -24.0, "a render now would use -24 dB"
    assert job["clip_inputs"]["changed"] == ["music"], "the level is part of the music input"


def test_a_new_reduce_level_does_not_flag_clips_that_removed_or_kept_the_music(harness):
    # Arrange: a clip delivered with the music removed altogether.
    job_id = delivered_job(harness, music="remove")

    # Act: an admin changes the reduce level, which "remover" never uses.
    harness.client.patch("/admin/settings", json={"music_reduce_db": -24}, auth=harness.admin_auth)

    # Assert: nothing is flagged, and no level is recorded for such a clip.
    job = harness.job(job_id)
    assert job["clip_inputs"]["clip"]["music_reduce_db"] is None, "'remover' has no level"
    assert job["clip_inputs"]["changed"] == [], "the level does not matter to this clip"


def test_a_silent_clip_is_never_flagged_for_the_music_choice(harness):
    # Arrange: a clip delivered without sound ("Sem áudio").
    job_id = delivered_job(harness, no_audio=True)

    # Act: somebody also picks "remover" while "Sem áudio" stays ticked.
    job = save_review(harness, job_id, music="remove")

    # Assert: a silent clip has no music either way, so nothing changed.
    assert job["clip_inputs"]["now"]["music"] == "keep", "with no sound the choice does not show"
    assert job["clip_inputs"]["changed"] == [], "the silent clip still matches"
