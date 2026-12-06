"""Discarding a delivered video, end to end (LIVESTACK-90, design §51).

What this is for: the one test of this feature that runs every package
together as real code: the orchestrator, a real master and a real studio
worker as background threads, and the real review UI, through which a
"reviewer" discards and restores (see test_pipeline_end_to_end.py for how
the system is built; nothing runs ffmpeg or opens a socket).

What it proves, in one story: a video is delivered to the studio; the
reviewer discards it, confirming the notice; on its own, within a
heartbeat or two, the studio takes the clip out of latest.m3u and deletes
the file, and the job page says "retirado do estúdio"; the reviewer
restores the video; it is rendered and delivered again, and the studio
does not delete the new clip.

What it does not cover: the cases one by one (tests/orchestrator/
test_clip_withdrawal.py, tests/worker/test_studio_withdrawal.py), and a
real Windows studio with a file held open by OBS.
"""

import pytest

from orchestrator.testing.scenarios import SAMPLE_VIDEO_BYTES, receive_job, review_to_ready
from shared.layout import LATEST_PLAYLIST_NAME
from shared.models import WorkerRole
from tests.e2e.fleet import build_system, wait_until


@pytest.fixture
def system(tmp_path):
    # Build everything, and always stop the daemon threads afterwards, even
    # when an assertion fails half-way (otherwise threads would keep running).
    built = build_system(tmp_path)
    yield built
    built.stop()


def job_of(system, job_id: str) -> dict:
    return system.harness.job(job_id)


def review_through_the_ui(system, job_id: str, action: str, **fields) -> dict:
    """What the job page's script sends when the reviewer clicks a button."""
    body = {"expected_version": job_of(system, job_id)["version"], "action": action, **fields}
    response = system.review_ui.patch(f"/review/api/jobs/{job_id}/review", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def playlist_text(studio) -> str:
    return (studio.library.root / LATEST_PLAYLIST_NAME).read_text(encoding="utf-8")


def test_a_delivered_video_is_discarded_withdrawn_from_the_studio_and_restored(system):
    # Arrange: the studio first (so the render is pushed straight to it),
    # then the master. Car 42's video is reviewed, rendered and delivered.
    studio = system.start_worker(WorkerRole.STUDIO, "studio.test")
    system.start_worker(WorkerRole.MASTER, "master.test")
    job_id = receive_job(system.harness, SAMPLE_VIDEO_BYTES)
    wait_until(lambda: job_of(system, job_id)["state"] == "awaiting_review", what="review queue")
    review_to_ready(system.harness, job_id, prova="Enduro", car_number=42, passagem=3)
    wait_until(lambda: job_of(system, job_id)["state"] == "done", what="job done")
    clip_file = studio.library.root / "enduro" / "42" / "enduro-042-p3.mp4"
    assert clip_file.is_file(), "the test needs the clip in the studio's folder"
    assert "enduro/42/enduro-042-p3.mp4" in playlist_text(studio), "and in latest.m3u"
    # The job page knows a clip was delivered, so its button asks with the notice.
    page = system.review_ui.get(f"/review/jobs/{job_id}").text
    assert 'data-clip-may-be-in-studio="true"' in page, "the page must ask with the notice"

    # Act: the reviewer clicks "Descartar" and confirms the notice.
    answer = review_through_the_ui(system, job_id, "discard", acknowledge_delivered_clip=True)

    # Assert: discarded at once; the studio, on its own, removes the clip
    # from its playlist and folder and confirms.
    assert answer["job"]["state"] == "discarded", "the delivered video must be discarded"
    wait_until(lambda: not clip_file.exists(), what="the studio deleting the clip")
    wait_until(
        lambda: job_of(system, job_id)["studio_withdrawal"]["state"] == "withdrawn",
        what="the studio's confirmation",
    )
    assert "enduro-042-p3" not in playlist_text(studio), "the clip must be out of latest.m3u"
    page = system.review_ui.get(f"/review/jobs/{job_id}").text
    assert "Clipe retirado do estúdio" in page, "the job page must say the clip left the studio"

    # Act again: the reviewer changes their mind and clicks "Restaurar".
    restored = review_through_the_ui(system, job_id, "restore")

    # Assert: back in the render queue, then rendered and delivered again
    # with nobody touching anything, and the new clip stays in the studio.
    assert restored["job"]["state"] in ("ready", "claimed", "done"), (
        "a video discarded after delivery must be restored into the render queue"
    )
    wait_until(lambda: job_of(system, job_id)["state"] == "done", what="delivered again")
    new_clip_path = job_of(system, job_id)["clip"]["relative_path"]
    new_clip_file = studio.library.root.joinpath(*new_clip_path.split("/"))
    assert new_clip_file.is_file(), "the clip must be back in the studio's folder"
    assert new_clip_path in playlist_text(studio), "and back in latest.m3u"
    assert job_of(system, job_id)["studio_withdrawal"] is None, "nothing is withdrawn any more"
