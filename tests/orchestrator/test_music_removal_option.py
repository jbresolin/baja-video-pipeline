"""The "Música: manter / reduzir / remover" option of a video (LIVESTACK-87).

What this module is for: a reviewer may ask that a clip's background music
be turned down ("reduzir") or taken out ("remover"). Only worker PCs that
installed the optional music pack can do that, and they say so with the
render feature "music_removal".

What these tests prove, through the HTTP API as the review UI and the
workers use it:
  * the choice is saved with the review and defaults to "keep";
  * the render task carries the choice and the Settings' reduce level;
  * such a render is offered only to a PC with the pack, and with none the
    job says what it waits for;
  * setting the choice back to "keep" lets any PC render it at once
    ("processar sem remover a música");
  * "Sem áudio" wins, and a video without sound never needs the pack.

What they do not cover: the separation itself (tests/worker/music_pack),
and what a delivered clip was rendered from (test_music_removal_inputs.py).
"""

from orchestrator.background.sweepers import expire_leases_once
from orchestrator.domain.music_removal import NO_HOLDER_HAS_MUSIC_PACK
from orchestrator.testing.scenarios import ask_next, claim, review_to_ready
from shared.models import TaskKind
from tests.orchestrator.music_removal_helpers import (
    FEATURES_WITH_THE_PACK,
    FEATURES_WITHOUT_THE_PACK,
    VIDEO_WITHOUT_SOUND,
    enroll_master_declaring,
    job_held_by,
    save_review,
)


def test_a_new_video_keeps_its_music_until_a_reviewer_says_otherwise(harness):
    # Arrange: a video just received and probed; nobody touched the option.
    master = enroll_master_declaring(harness, FEATURES_WITHOUT_THE_PACK)
    job_id = job_held_by(harness, master)

    # Act: read the job, as the job page does.
    job = harness.job(job_id)

    # Assert: the music is kept. Removing it is never automatic.
    assert job["music"] == "keep", "a new video must keep its music by default"


def test_the_choice_is_saved_with_the_review(harness):
    # Arrange: a probed video.
    master = enroll_master_declaring(harness, FEATURES_WITH_THE_PACK)
    job_id = job_held_by(harness, master)

    # Act: the reviewer picks "remover" and saves.
    saved = save_review(harness, job_id, music="remove")

    # Assert: the answer and a fresh read both say "remove".
    assert saved["music"] == "remove", "the saved job must carry the choice"
    assert harness.job(job_id)["music"] == "remove", "the choice must still be there on reload"


def test_a_choice_that_does_not_exist_is_refused(harness):
    # Arrange: a probed video.
    master = enroll_master_declaring(harness, FEATURES_WITH_THE_PACK)
    job_id = job_held_by(harness, master)
    version = harness.job(job_id)["version"]

    # Act: something sends a word that is not one of the three choices.
    response = harness.client.patch(
        f"/jobs/{job_id}/review",
        json={"expected_version": version, "action": "save", "music": "louder"},
        auth=harness.reviewer_auth,
    )

    # Assert: refused, and the job still keeps its music.
    assert response.status_code == 400, "an unknown choice must be a validation error"
    assert harness.job(job_id)["music"] == "keep", "a refused save must change nothing"


def test_the_render_task_carries_the_choice_and_the_reduce_level(harness):
    # Arrange: a PC with the pack holds a video set to "reduzir"; the
    # Settings still have the default level, -18 dB.
    master = enroll_master_declaring(harness, FEATURES_WITH_THE_PACK)
    job_id = job_held_by(harness, master)
    save_review(harness, job_id, music="reduce")
    review_to_ready(harness, job_id)

    # Act: the PC asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: the task says what to do with the music, by how much, and
    # that it needs the music pack.
    assert task["job_id"] == job_id, "the ready video must be offered"
    assert task["music"] == "reduce", "the task must carry the reviewer's choice"
    assert task["music_reduce_db"] == -18.0, "the default reduce level is -18 dB"
    assert task["required_render_features"] == ["music_removal"], (
        "a render that touches the music needs the music pack and nothing else here"
    )


def test_the_reduce_level_comes_from_the_settings_page(harness):
    # Arrange: an admin sets "Reduzir" to -12 dB; a video is set to "reduzir".
    changed = harness.client.patch(
        "/admin/settings", json={"music_reduce_db": -12}, auth=harness.admin_auth
    )
    assert changed.status_code == 200, changed.text
    master = enroll_master_declaring(harness, FEATURES_WITH_THE_PACK)
    job_id = job_held_by(harness, master)
    save_review(harness, job_id, music="reduce")
    review_to_ready(harness, job_id)

    # Act: the PC asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: the task carries the new level.
    assert task["music_reduce_db"] == -12.0, "the task must use the Settings' level"


def test_a_reduce_level_that_would_not_reduce_is_refused(harness):
    # Arrange: nothing but the Settings page.

    # Act: an admin types +6 dB, which would make the music louder.
    response = harness.client.patch(
        "/admin/settings", json={"music_reduce_db": 6}, auth=harness.admin_auth
    )

    # Assert: refused; the level must be between -40 and -3 dB.
    assert response.status_code == 400, "a level above -3 dB must be refused"


def test_a_pc_without_the_pack_is_not_offered_the_render_and_the_job_says_why(harness):
    # Arrange: the only PC holding the video has no music pack; the
    # reviewer chose "remover" and marked the video ready.
    master = enroll_master_declaring(harness, FEATURES_WITHOUT_THE_PACK)
    job_id = job_held_by(harness, master)
    save_review(harness, job_id, music="remove")
    review_to_ready(harness, job_id)

    # Act: the PC asks for work, then tries to take the job anyway; the
    # orchestrator's periodic sweep writes what the job waits for.
    offered = ask_next(harness, master, [TaskKind.PROCESS])
    refused = claim(harness, master, job_id, TaskKind.PROCESS)
    expire_leases_once(harness.context)

    # Assert: no offer, the claim is refused naming the feature, and the
    # job says it waits for a PC with the pack. A PC without it would have
    # delivered the clip with the music still in.
    assert offered is None, "a PC without the pack must not be offered this render"
    assert refused.status_code == 409, "claiming it anyway must be refused"
    assert "music_removal" in refused.json()["error"]["message"], (
        "the refusal must name what the PC is missing"
    )
    assert harness.job(job_id)["waiting_reason"] == NO_HOLDER_HAS_MUSIC_PACK, (
        "the job must say it waits for a PC with the music pack"
    )


def test_installing_the_pack_on_that_pc_lets_it_take_the_render(harness):
    # Arrange: the job of the test above, waiting for a PC with the pack.
    master = enroll_master_declaring(harness, FEATURES_WITHOUT_THE_PACK)
    job_id = job_held_by(harness, master)
    save_review(harness, job_id, music="remove")
    review_to_ready(harness, job_id)
    expire_leases_once(harness.context)

    # Act: the pack finishes installing; the PC's next heartbeat declares
    # the feature (and, as every heartbeat does, the raws it holds).
    harness.heartbeat(master, render_features=FEATURES_WITH_THE_PACK, held_job_ids=[job_id])
    task = ask_next(harness, master, [TaskKind.PROCESS])
    expire_leases_once(harness.context)

    # Assert: the render is offered now and the waiting sentence is gone.
    assert task is not None and task["job_id"] == job_id, "the PC with the pack must get the job"
    assert harness.job(job_id)["waiting_reason"] is None, "nothing is waited for any more"


def test_choosing_keep_again_lets_any_pc_render_at_once(harness):
    # Arrange: a job waiting for a PC with the pack, and none has it.
    master = enroll_master_declaring(harness, FEATURES_WITHOUT_THE_PACK)
    job_id = job_held_by(harness, master)
    save_review(harness, job_id, music="remove")
    review_to_ready(harness, job_id)
    expire_leases_once(harness.context)

    # Act: the reviewer presses "Processar sem remover a música", which
    # saves "manter".
    saved = save_review(harness, job_id, music="keep")
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: the waiting sentence goes with that very save (no need to
    # wait for the sweep), and the PC without the pack gets the render.
    assert saved["waiting_reason"] is None, "the save itself must clear the waiting reason"
    assert task is not None and task["music"] == "keep", "the render must go out with its music"
    assert task["required_render_features"] == [], "keeping the music needs no pack"


def test_sem_audio_wins_over_the_music_choice(harness):
    # Arrange: the reviewer ticked "Sem áudio" and also chose "remover".
    # A clip without sound has nothing to separate. The PC can drop the
    # sound but has no music pack.
    master = enroll_master_declaring(harness, FEATURES_WITHOUT_THE_PACK)
    job_id = job_held_by(harness, master)
    save_review(harness, job_id, music="remove", no_audio=True)
    review_to_ready(harness, job_id)

    # Act: the PC asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: the render is offered without needing the pack, and tells
    # the worker to leave the music alone (there will be no sound at all).
    assert task is not None, "a silent clip must not wait for the music pack"
    assert task["no_audio"] is True, "the clip still goes out without sound"
    assert task["music"] == "keep", "with no sound the task must not ask for a separation"
    assert task["required_render_features"] == ["no_audio"], "only 'Sem áudio' is needed"


def test_a_video_recorded_without_sound_never_needs_the_pack(harness):
    # Arrange: a camera with its microphone off; the reviewer chose
    # "remover" all the same. The PC that holds the raw found no sound in
    # it (workers say so when they confirm a download; written straight to
    # the database here because the shared helper always says "has sound").
    master = enroll_master_declaring(harness, FEATURES_WITHOUT_THE_PACK)
    job_id = job_held_by(harness, master, VIDEO_WITHOUT_SOUND)
    with harness.context.database.transaction() as connection:
        connection.execute("UPDATE jobs SET has_audio = 0 WHERE id = ?", (job_id,))
    save_review(harness, job_id, music="remove")
    review_to_ready(harness, job_id)

    # Act: the PC asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: offered to the PC without the pack, with nothing to separate.
    assert task is not None, "a video without sound must not wait for the music pack"
    assert task["music"] == "keep", "there is no sound to separate"
    assert task["required_render_features"] == [], "nothing new is needed"
