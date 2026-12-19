""" "Marcar para revisão antes de publicar": a version kept for review (LIVESTACK-92, §55).

What this is for: sometimes a reviewer wants to see the finished clip
before it goes on air. With the toggle on, the video is rendered as usual
but its clip is only kept (in the VPS "outbox" folder and in the master
PC's archive), never offered to the studio PC, until a reviewer clicks
"Publicar". "Descartar esta versão" throws that rendering away instead.

What these tests prove:

* with the toggle on, the render is told to go to the outbox (never
  straight to the studio), the clip is recorded as a version and held,
  and the studio is not offered it;
* "Publicar" lets the studio take it exactly like any other clip;
* "Descartar esta versão" leaves the version on air before it untouched
  (and puts its review back), or sends a first rendering back to review;
* the toggle is off by default, is saved with "Pronto" and "Salvar e
  reprocessar", and a reprocess keeps it;
* the queue can list only the videos waiting for "Publicar";
* a held version whose kept copy is gone gives a clear error and changes
  nothing.

What they do not cover: roll backs (test_roll_back.py) and what the job
page shows (tests/review_ui/test_versions_page.py).
"""

import pytest

from orchestrator.testing.scenarios import ask_next, claim
from shared.models import TaskKind
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    SECOND_CLIP,
    enroll_master_and_studio,
    review_action,
    reviewed_job,
    sha256_of,
)
from tests.orchestrator.hold_and_roll_back_helpers import (
    FIRST_NAME,
    SECOND_NAME,
    deliver_version,
    outbox_file,
    ready_with_hold,
    render_and_upload,
    reprocess,
    studio_pulls_from_outbox,
    version_action,
    versions_by_number,
)


@pytest.fixture
def fleet(harness):
    """The master PC and an up-to-date studio PC, both online."""
    return enroll_master_and_studio(harness)


@pytest.fixture
def held_job(harness, fleet):
    """Car 42's video, "Pronto" with the toggle on, rendered and kept for review."""
    job_id = ready_with_hold(harness, fleet)
    render_and_upload(harness, fleet, job_id, FIRST_CLIP)
    return job_id


# --- Rendered, recorded, never offered to the studio ---


def test_a_held_render_is_told_to_use_the_outbox_even_with_the_studio_online(harness, fleet):
    # Arrange: the studio is online (it just sent a heartbeat), so a normal
    # render would be pushed straight to it.
    job_id = ready_with_hold(harness, fleet)

    # Act: the master takes the render.
    task = render_and_upload(harness, fleet, job_id, FIRST_CLIP)

    # Assert: its delivery instruction is "outbox", with no studio address.
    assert task["delivery"] == {"mode": "outbox", "studio_url": None}, (
        "a held render must never be pushed to the studio"
    )


def test_a_held_clip_is_recorded_kept_and_waits_for_publication(harness, fleet, held_job):
    # Act: look at the job after the upload.
    job = harness.job(held_job)

    # Assert: the clip is version 1, held; the job waits for "Publicar";
    # the VPS outbox keeps the file.
    assert job["state"] == "uploaded", "the clip is in the outbox"
    assert job["held_version"] == 1, "version 1 waits for Publicar"
    assert versions_by_number(job)[1]["state"] == "held", "the version is marked held"
    assert versions_by_number(job)[1]["requested_by"] == "ana", "who clicked Pronto is kept"
    assert outbox_file(harness, held_job).is_file(), "the VPS keeps the held clip"
    assert job["clip_may_be_in_studio"] is False, "a held clip never went near the studio"


def test_the_studio_is_never_offered_a_held_clip(harness, fleet, held_job):
    # Act: the studio asks for work, and then tries to claim the delivery anyway.
    offer = ask_next(harness, fleet.studio, [TaskKind.DELIVER])
    refused = claim(harness, fleet.studio, held_job, TaskKind.DELIVER)

    # Assert: nothing offered, the claim refused with the reason.
    assert offer is None, "the studio must not be offered a held clip"
    assert refused.status_code == 409, "claiming it must be refused"
    assert "held for review" in refused.json()["error"]["message"]


# --- Publicar ---


def test_publish_lets_the_studio_take_it_like_any_clip(harness, fleet, held_job):
    # Act: the reviewer watched it and clicks "Publicar"; the studio pulls it.
    response = version_action(harness, held_job, "publish-held-version")
    task = studio_pulls_from_outbox(harness, fleet, held_job)

    # Assert: published by the reviewer, delivered under its usual name, done.
    assert response.status_code == 200, response.text
    assert response.json()["held_version"] is None, "nothing waits any more"
    assert task["sha256"] == sha256_of(FIRST_CLIP), "the very clip that was reviewed"
    assert task["clip_relative_path"] == FIRST_NAME, "under the usual name"
    job = harness.job(held_job)
    assert job["state"] == "done", "delivered as a normal version would have been"
    version = versions_by_number(job)[1]
    assert (version["state"], version["published_by"]) == ("published", "ana")
    assert version["delivered_at"] is not None, "the delivery is recorded on the version"


def test_publish_refuses_a_job_with_nothing_held(harness, fleet):
    # Arrange: a normal video, delivered without the toggle.
    job_id = reviewed_job(harness, fleet)
    deliver_version(harness, fleet, job_id, FIRST_CLIP)

    # Act: someone sends "Publicar" anyway (an old page, a script).
    response = version_action(harness, job_id, "publish-held-version")

    # Assert: refused, with a sentence that says why.
    assert response.status_code == 409
    assert "no clip version held" in response.json()["error"]["message"]


def test_a_held_version_whose_kept_copy_is_gone_is_refused_and_nothing_changes(
    harness, fleet, held_job
):
    # Arrange: the outbox file disappeared (a disk cleaned by hand), and the
    # master never archived the version, so it is kept nowhere.
    outbox_file(harness, held_job).unlink()
    before = harness.job(held_job)

    # Act: "Publicar".
    response = version_action(harness, held_job, "publish-held-version")

    # Assert: a clear error naming the version; the job is exactly as before.
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "kept_copy_missing"
    assert "version 1" in response.json()["error"]["message"]
    after = harness.job(held_job)
    assert after["version"] == before["version"], "nothing was saved"
    assert after["held_version"] == 1, "the version still waits for review"


# --- Descartar esta versão ---


def test_dropping_a_first_rendering_sends_the_video_back_to_review(harness, fleet, held_job):
    # Act: "Descartar esta versão".
    response = version_action(harness, held_job, "drop-held-version")

    # Assert: back in the review queue with no clip; the version stays in
    # the history as removed ("dropped"), and its outbox copy is gone.
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["state"] == "awaiting_review", "the first rendering is gone: review again"
    assert job["clip"] is None, "no current clip"
    version = versions_by_number(job)[1]
    assert (version["state"], version["removal"], version["removed_by"]) == (
        "removed",
        "dropped",
        "ana",
    )
    assert not outbox_file(harness, held_job).exists(), "the held copy left the VPS"


def test_dropping_a_held_reprocess_leaves_the_version_on_air_untouched(harness, fleet):
    # Arrange: version 1 was delivered normally (cut in at 1 s). The
    # reviewer then ticks the toggle, moves the cut in to 2 s and
    # reprocesses: version 2 is rendered and held.
    job_id = reviewed_job(harness, fleet)
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0, hold_for_review=True)
    render_and_upload(harness, fleet, job_id, SECOND_CLIP)
    assert harness.job(job_id)["held_version"] == 2, "the test needs version 2 held"

    # Act: the reviewer does not like version 2 and drops it.
    response = version_action(harness, job_id, "drop-held-version")

    # Assert: version 1 is the clip again, still where the studio has it,
    # with nothing asked of the studio; the review is back at cut in 1 s.
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["state"] == "done", "version 1 is still on air"
    assert job["clip"]["sha256"] == sha256_of(FIRST_CLIP), "version 1 is current again"
    assert job["clip"]["relative_path"] == FIRST_NAME, "where the studio stored it"
    assert job["cut_in_s"] == 1.0, "the review that made version 1 is back"
    assert versions_by_number(job)[2]["state"] == "removed", "version 2 is removed"
    assert versions_by_number(job)[2]["studio_withdrawal"] is None, "nothing to withdraw"
    assert ask_next(harness, fleet.studio, [TaskKind.DELIVER]) is None, "no new delivery"


def test_dropping_refuses_a_job_with_nothing_held(harness, fleet):
    # Arrange: a reviewed video nobody rendered yet.
    job_id = reviewed_job(harness, fleet)

    # Act: "Descartar esta versão" sent anyway.
    response = version_action(harness, job_id, "drop-held-version")

    # Assert: refused.
    assert response.status_code == 409


# --- The toggle ---


def test_the_toggle_is_off_by_default(harness, fleet):
    # Arrange + act: a video reviewed without touching the toggle, rendered.
    job_id = reviewed_job(harness, fleet)
    task = render_and_upload(harness, fleet, job_id, FIRST_CLIP)

    # Assert: delivered the usual way (straight to the online studio), and
    # the studio may pull the outbox copy too.
    assert harness.job(job_id)["hold_for_review"] is False, "off unless ticked"
    assert task["delivery"]["mode"] == "direct", "the studio is online: pushed straight"
    assert harness.job(job_id)["held_version"] is None, "nothing is held"


def test_a_reprocess_keeps_the_choice_and_a_new_rendering_is_held_again(harness, fleet):
    # Arrange: a held first rendering, published and delivered.
    job_id = ready_with_hold(harness, fleet)
    render_and_upload(harness, fleet, job_id, FIRST_CLIP)
    version_action(harness, job_id, "publish-held-version")
    studio_pulls_from_outbox(harness, fleet, job_id)

    # Act: "Salvar e reprocessar" without saying anything about the toggle.
    reprocess(harness, job_id, cut_in_s=2.0)
    task = render_and_upload(harness, fleet, job_id, SECOND_CLIP)

    # Assert: still on; version 2 waits for "Publicar" too.
    assert task["delivery"]["mode"] == "outbox"
    job = harness.job(job_id)
    assert job["hold_for_review"] is True, "the choice is kept"
    assert job["held_version"] == 2, "version 2 is held as well"


def test_a_reprocess_can_turn_the_toggle_off(harness, fleet, held_job):
    # Act: the reviewer unticks the toggle and reprocesses the held video.
    reprocess(harness, held_job, cut_in_s=2.0, hold_for_review=False)

    # Assert: saved off; the held version was replaced without being published.
    job = harness.job(held_job)
    assert job["hold_for_review"] is False
    assert versions_by_number(job)[1]["removal"] == "dropped", (
        "a held version replaced by a reprocess is dropped, never published"
    )


def test_a_plain_save_does_not_change_the_toggle(harness, fleet, held_job):
    # Act: a "Salvar" that sends the toggle off.
    response = review_action(harness, held_job, "save", hold_for_review=False)

    # Assert: saved, but the toggle only changes with the render actions.
    assert response.status_code == 200, response.text
    assert harness.job(held_job)["hold_for_review"] is True


def test_a_held_video_can_be_discarded_without_the_studio_notice(harness, fleet, held_job):
    # Act: "Descartar" (the whole video) with no acknowledgement.
    response = review_action(harness, held_job, "discard")

    # Assert: accepted (nothing of it ever reached the studio), nothing to withdraw.
    assert response.status_code == 200, response.text
    assert response.json()["studio_withdrawal"] is None


# --- The list filter ---


def test_the_queue_can_list_only_videos_waiting_for_publication(harness, fleet, held_job):
    # Arrange: a second video delivered the usual way.
    normal_job = reviewed_job(harness, fleet, passagem=4)
    deliver_version(harness, fleet, normal_job, SECOND_CLIP)

    # Act: the queue for "uploaded" and "done", only the held ones.
    response = harness.client.get(
        "/review/queue",
        params={"state": ["uploaded", "done"], "held": "true"},
        auth=harness.reviewer_auth,
    )

    # Assert: only the held video, marked as such.
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["id"] for item in items] == [held_job], "only the held video is listed"
    assert items[0]["held_for_review"] is True


def test_a_held_clip_never_takes_the_studio_name_of_the_version_on_air(harness, fleet):
    # Arrange: version 1 delivered; version 2 held.
    job_id = reviewed_job(harness, fleet)
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0, hold_for_review=True)
    render_and_upload(harness, fleet, job_id, SECOND_CLIP)

    # Act: publish it and let the studio pull it.
    version_action(harness, job_id, "publish-held-version")
    task = studio_pulls_from_outbox(harness, fleet, job_id)

    # Assert: delivered beside version 1, as "-v2", like any reprocess.
    assert task["clip_relative_path"] == SECOND_NAME
