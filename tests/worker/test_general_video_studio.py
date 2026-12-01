"""General videos on the studio PC: the clip folder and latest.m3u (LIVESTACK-74).

Background for a beginner: the studio PC keeps every clip it receives in
its clip folder and writes "latest.m3u", the playlist OBS plays, newest
first. Each line has a title that OBS shows. A car's clip is titled
"Enduro - carro 42 Equipe - passagem 3", and a new version of the same
passagem takes the old one's place in the playlist.

A general video has no car and no passagem: it lives in "geral/" and is
titled by its own title (and its prova when it has one). What these tests
prove:

* its playlist line is "Entrevista · Diretor de prova — Enduro";
* two different general videos both stay in the playlist, even with the
  same title (they are different clips);
* a reprocessed general video replaces only its own older version in the
  playlist, and no file in "geral/" is ever deleted;
* without the job's details (the orchestrator did not answer) the line
  still says it is a general video.

What they deliberately do not cover: how a clip is moved into place
(test_studio_delivery_locks.py) and which name the orchestrator gives it
(tests/orchestrator/test_general_video_clip_path.py).
"""

from shared.models import IntakeSource, Job, JobState, ReceivedAs
from worker.studio.library import StudioLibrary

INTERVIEW_PATH = "geral/20261201-1405-entrevista-diretor-de-prova.mp4"


def general_job(job_id: str, title: str | None, prova: str | None = None) -> Job:
    """What GET /jobs/{id} answers for a general video, trimmed to what the studio reads."""
    return Job(
        id=job_id,
        state=JobState.UPLOADED,
        source=IntakeSource(message_id=f"3EB0{job_id}", received_as=ReceivedAs.DOCUMENT),
        sha256="a" * 64,
        size_bytes=1000,
        prova=prova,
        general_video=True,
        general_title=title,
    )


def car_job(job_id: str) -> Job:
    """Car 42's Enduro passagem 3, for comparison."""
    return Job(
        id=job_id,
        state=JobState.UPLOADED,
        source=IntakeSource(message_id=f"3EB0{job_id}", received_as=ReceivedAs.DOCUMENT),
        sha256="b" * 64,
        size_bytes=1000,
        prova="Enduro",
        car_number=42,
        team_name="Equipe Baja Exemplo",
        passagem=3,
    )


def put_clip(library: StudioLibrary, relative_path: str, content: bytes) -> None:
    """A clip file in the folder, as a delivery leaves it."""
    destination = library.absolute_path(relative_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)


def playlist_lines(library: StudioLibrary) -> list[str]:
    return library.playlist_path.read_text(encoding="utf-8").splitlines()


def test_a_general_clip_is_listed_by_its_title_and_prova(tmp_path):
    # Arrange: the studio's folder and an interview of the Enduro.
    library = StudioLibrary(tmp_path / "BajaClips")
    put_clip(library, INTERVIEW_PATH, b"interview")

    # Act: the delivered clip is recorded.
    library.record_clip(
        INTERVIEW_PATH, general_job("job-1", "Entrevista · Diretor de prova", "Enduro")
    )

    # Assert: OBS lists it by its title.
    assert playlist_lines(library) == [
        "#EXTM3U",
        "#EXTINF:-1,Entrevista · Diretor de prova — Enduro",
        INTERVIEW_PATH,
    ], "a general clip must be listed by its title and prova"


def test_two_general_videos_both_stay_in_the_playlist(tmp_path):
    # Arrange: two interviews with the same title, filmed in the same minute
    # (the orchestrator gave the second one "-v2"), and car 42's clip.
    library = StudioLibrary(tmp_path / "BajaClips")
    second_path = INTERVIEW_PATH.replace(".mp4", "-v2.mp4")
    put_clip(library, INTERVIEW_PATH, b"first interview")
    put_clip(library, second_path, b"second interview")
    put_clip(library, "enduro/42/enduro-042-p3.mp4", b"car 42")

    # Act: all three are recorded, the second interview last.
    library.record_clip("enduro/42/enduro-042-p3.mp4", car_job("job-car"))
    library.record_clip(INTERVIEW_PATH, general_job("job-1", "Entrevista"))
    library.record_clip(second_path, general_job("job-2", "Entrevista"))

    # Assert: three entries, newest first; no interview replaced the other.
    paths = [line for line in playlist_lines(library) if not line.startswith("#")]
    assert paths == [second_path, INTERVIEW_PATH, "enduro/42/enduro-042-p3.mp4"], (
        "two different general videos must both stay in the playlist"
    )


def test_a_reprocessed_general_video_replaces_only_its_own_entry_and_deletes_nothing(tmp_path):
    # Arrange: version 1 of the interview on the playlist, and another
    # interview of another job after it.
    library = StudioLibrary(tmp_path / "BajaClips")
    other_path = "geral/20261201-1410-largada.mp4"
    new_version = INTERVIEW_PATH.replace(".mp4", "-v2.mp4")
    for path in (INTERVIEW_PATH, other_path, new_version):
        put_clip(library, path, path.encode())
    library.record_clip(INTERVIEW_PATH, general_job("job-1", "Entrevista · Diretor de prova"))
    library.record_clip(other_path, general_job("job-2", "Largada"))

    # Act: job-1's reprocessed clip arrives under its new name.
    library.record_clip(new_version, general_job("job-1", "Entrevista · Diretor de prova"))

    # Assert: job-1's old entry is gone, job-2's stays, and every file is kept.
    paths = [line for line in playlist_lines(library) if not line.startswith("#")]
    assert paths == [new_version, other_path], "only the same job's old version leaves"
    for path in (INTERVIEW_PATH, other_path, new_version):
        assert library.absolute_path(path).exists(), f"{path} must not be deleted"


def test_without_the_jobs_details_the_line_still_says_general_video(tmp_path):
    # Arrange: the clip arrived, but GET /jobs/{id} could not be read.
    library = StudioLibrary(tmp_path / "BajaClips")
    put_clip(library, INTERVIEW_PATH, b"interview")

    # Act: recorded without the job.
    library.record_clip(INTERVIEW_PATH, None)

    # Assert: a readable title made from the file name.
    assert playlist_lines(library)[1] == (
        "#EXTINF:-1,Vídeo geral (20261201-1405-entrevista-diretor-de-prova)"
    ), "the line must still say it is a general video"


def test_the_playlist_index_keeps_general_entries_across_a_restart(tmp_path):
    # Arrange: an interview recorded, then the studio app restarts (a new
    # library object reads the hidden index file).
    root = tmp_path / "BajaClips"
    first = StudioLibrary(root)
    put_clip(first, INTERVIEW_PATH, b"interview")
    first.record_clip(INTERVIEW_PATH, general_job("job-1", "Entrevista", "Enduro"))
    put_clip(first, "enduro/42/enduro-042-p3.mp4", b"car 42")

    # Act: after the restart, car 42's clip arrives.
    StudioLibrary(root).record_clip("enduro/42/enduro-042-p3.mp4", car_job("job-car"))

    # Assert: the interview kept its title line.
    assert "#EXTINF:-1,Entrevista — Enduro" in playlist_lines(StudioLibrary(root)), (
        "a general entry must survive a restart with its title"
    )
