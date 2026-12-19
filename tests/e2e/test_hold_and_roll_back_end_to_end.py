"""Hold a version for review, then roll back, end to end (LIVESTACK-92, design §55).

What this is for: the one test of this feature that runs every package
together as real code: the orchestrator, a real master and a real studio
worker as background threads, and the real review UI, through which a
"reviewer" clicks (see test_pipeline_end_to_end.py for how the system is
built; nothing runs ffmpeg or opens a socket). No worker code was changed
for this feature: the test shows today's workers do their part.

What it proves, in one story:

1. a video is made "Pronto" with "Marcar para revisão antes de publicar"
   ticked: it is rendered, but nothing reaches the studio's folder;
2. "Publicar": the studio gets it, on its own;
3. the reviewer unticks the toggle and reprocesses with another cut:
   version 2 reaches the studio (and the studio drops version 1's file
   from its folder, as for any newer version);
4. the master archives both versions;
5. "Voltar para a versão anterior": on its own, within a few heartbeats,
   the master sends version 1 back from its archive, the studio stores it
   again (the very same bytes as before) and deletes version 2's file,
   and the job page lists version 2 as removed.

What it does not cover: the cases one by one (tests/orchestrator/
test_hold_for_review.py, test_roll_back.py, test_roll_back_withdrawal.py),
and a real Windows studio with a file held open by OBS.
"""

import hashlib
from pathlib import Path

import pytest

from orchestrator.testing.scenarios import SAMPLE_VIDEO_BYTES, ensure_prova, receive_job
from shared.layout import LATEST_PLAYLIST_NAME
from shared.models import WorkerRole
from tests.e2e.fleet import CopyingMediaTools, build_system, wait_until

FIRST_NAME = "enduro-042-p3.mp4"
SECOND_NAME = "enduro-042-p3-v2.mp4"


class CutDependentMediaTools(CopyingMediaTools):
    """The e2e stub ffmpeg, but a final render's bytes depend on its arguments.

    The usual stub copies the raw, so every rendering of a video would be
    the same file. Here a final render (written to "<job>.render.mp4") gets
    its ffmpeg arguments added, so a different cut makes a different clip,
    as with the real ffmpeg.
    """

    def run_ffmpeg(self, args, cancel, *, what):
        super().run_ffmpeg(args, cancel, what=what)
        output = Path(args[-1])
        if output.name.endswith(".render.mp4"):
            with output.open("ab") as clip:
                clip.write(" ".join(args).encode())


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
    """What js/review_form.js sends when the reviewer clicks a form button."""
    body = {"expected_version": job_of(system, job_id)["version"], "action": action, **fields}
    response = system.review_ui.patch(f"/review/api/jobs/{job_id}/review", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def version_button_through_the_ui(system, job_id: str, action: str, **fields) -> dict:
    """What js/versions.js sends when the reviewer clicks a version button."""
    body = {"expected_version": job_of(system, job_id)["version"], **fields}
    response = system.review_ui.post(f"/review/api/jobs/{job_id}/versions/{action}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def sha256_of_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def playlist_text(studio) -> str:
    playlist = studio.library.root / LATEST_PLAYLIST_NAME
    return playlist.read_text(encoding="utf-8") if playlist.exists() else ""


def test_held_then_published_then_rolled_back(system):
    # Arrange: the studio first (so normal renders are pushed straight to
    # it), then the master, whose stub ffmpeg makes cut-dependent clips.
    studio = system.start_worker(WorkerRole.STUDIO, "studio.test")
    system.start_worker(WorkerRole.MASTER, "master.test", media=CutDependentMediaTools())
    folder = studio.library.root / "enduro" / "42"
    job_id = receive_job(system.harness, SAMPLE_VIDEO_BYTES)
    wait_until(lambda: job_of(system, job_id)["state"] == "awaiting_review", what="review queue")
    ensure_prova(system.harness, "Enduro")

    # Act 1: "Pronto" with "Marcar para revisão antes de publicar" ticked.
    review_through_the_ui(
        system, job_id, "ready", prova="Enduro", car_number=42, passagem=3,
        cut_in_s=1.0, cut_out_s=5.0, hold_for_review=True,
    )  # fmt: skip

    # Assert 1: rendered and kept, waiting for review; the studio has nothing.
    wait_until(lambda: job_of(system, job_id)["held_version"] == 1, what="the held version")
    assert not (folder / FIRST_NAME).exists(), "a held clip must not reach the studio"
    assert "enduro-042-p3" not in playlist_text(studio), "nor its playlist"

    # Act 2: "Publicar".
    version_button_through_the_ui(system, job_id, "publish-held-version")

    # Assert 2: the studio takes it on its own.
    wait_until(lambda: job_of(system, job_id)["state"] == "done", what="published and delivered")
    wait_until(lambda: (folder / FIRST_NAME).is_file(), what="version 1 in the studio")
    first_sha = job_of(system, job_id)["clip"]["sha256"]
    assert sha256_of_file(folder / FIRST_NAME) == first_sha, "the very clip that was reviewed"

    # Act 3: untick the toggle and reprocess with a new cut.
    review_through_the_ui(system, job_id, "reprocess", cut_in_s=2.0, hold_for_review=False)

    # Assert 3: version 2 reaches the studio and replaces version 1 there.
    wait_until(
        lambda: (
            (job_of(system, job_id)["clip"] or {}).get("version") == 2
            and job_of(system, job_id)["state"] == "done"
        ),
        what="version 2 delivered",
    )
    wait_until(lambda: (folder / SECOND_NAME).is_file(), what="version 2 in the studio")
    second_sha = job_of(system, job_id)["clip"]["sha256"]
    assert second_sha != first_sha, "a new cut makes a new clip"
    wait_until(lambda: not (folder / FIRST_NAME).exists(), what="version 1 superseded")

    # Arrange 4: the master archives both versions on its own.
    wait_until(
        lambda: all(v["archived_at"] for v in job_of(system, job_id)["clip_versions"]),
        what="both versions in the master's archive",
    )

    # Act 5: "Voltar para a versão anterior", confirmed.
    answer = version_button_through_the_ui(
        system, job_id, "roll-back-version", acknowledge_delivered_clip=True
    )

    # Assert 5: version 1 comes back from the archive into the studio, the
    # same bytes; version 2's file is deleted; the playlist names version 1;
    # the history says version 2 was removed and the studio deleted it.
    assert answer["job"]["roll_back_to_version"] is None, "only version 1 is left"
    wait_until(lambda: (folder / FIRST_NAME).is_file(), what="version 1 back in the studio")
    assert sha256_of_file(folder / FIRST_NAME) == first_sha, "never a new rendering"
    wait_until(lambda: not (folder / SECOND_NAME).exists(), what="version 2 deleted")
    wait_until(lambda: job_of(system, job_id)["state"] == "done", what="version 1 on air again")
    assert f"enduro/42/{FIRST_NAME}" in playlist_text(studio), "version 1 is in latest.m3u"
    assert SECOND_NAME not in playlist_text(studio), "version 2 is not"
    wait_until(
        lambda: (
            job_of(system, job_id)["clip_versions"][1]["studio_withdrawal"]["state"] == "withdrawn"
        ),
        what="the studio's confirmation",
    )
    page = system.review_ui.get(f"/review/jobs/{job_id}").text
    assert "removida (voltou para a anterior)" in page, "the job page lists version 2 as removed"
