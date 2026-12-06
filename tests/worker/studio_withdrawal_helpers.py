"""Shared set-up for the studio's "withdraw a discarded clip" tests (LIVESTACK-90).

Not a test file: the small pieces both test files use
(test_studio_withdrawal.py and test_studio_withdrawal_heartbeat.py).

Background for a beginner: the studio PC keeps the clips it receives in
one folder and writes "latest.m3u", the playlist the playout program
(OBS, VLC) reads. On Windows a file that a program has open cannot be
deleted. The tests run on Linux, where it can, so `FilesOnAir` plays
Windows: its delete() refuses a file the test marked as open.
"""

from pathlib import Path

from shared.hashing import sha256_of_bytes
from shared.models import IntakeSource, Job, JobState, ReceivedAs
from worker.studio.library import StudioLibrary
from worker.studio.placement import ClipHashCache, ClipPlacer

# Car 42's clip of Enduro, passagem 3, as first delivered, and the name a
# second version (after a reprocess) is delivered under.
CAR_42_PATH = "enduro/42/enduro-042-p3.mp4"
CAR_42_V2_PATH = "enduro/42/enduro-042-p3-v2.mp4"
# Another car's clip, which no test ever asks to withdraw.
CAR_7_PATH = "enduro/7/enduro-007-p1.mp4"
# A general video (an interview), which lives in "geral/".
INTERVIEW_PATH = "geral/20261206-1405-entrevista-diretor-de-prova.mp4"

# The content of the clips. Any bytes do; what matters is that different
# clips have different content, and so different SHA-256 hashes.
DISCARDED_CLIP = b"car 42, the video that should not have gone out " * 100
DISCARDED_CLIP_V2 = b"car 42, same video, cut changed " * 100
RIGHT_VIDEO_CLIP = b"car 42, the right video for passagem 3 " * 100
CAR_7_CLIP = b"car 7, passagem 1 " * 100
INTERVIEW_CLIP = b"interview with the race director " * 100


class FilesOnAir:
    """Deleting as Windows does it: a file some program has open cannot be deleted."""

    def __init__(self) -> None:
        self.open_files: set[Path] = set()

    def delete(self, path: Path) -> None:
        if path in self.open_files:
            raise PermissionError(13, "[WinError 32] used by another process", str(path))
        path.unlink()


class UnreadableFiles:
    """Hashing that fails for some files, as when a program holds one exclusively."""

    def __init__(self) -> None:
        self.unreadable: set[Path] = set()

    def __call__(self, path: Path) -> str:
        if path in self.unreadable:
            raise PermissionError(13, "[WinError 32] used by another process", str(path))
        return sha256_of_bytes(path.read_bytes())


def studio_folder(root: Path, files: FilesOnAir, hashing=None) -> StudioLibrary:
    """The studio's clip folder, deleting through `files` (and hashing through `hashing`)."""
    hashes = ClipHashCache(root, hash_file=hashing or UnreadableFiles())
    return StudioLibrary(root, placer=ClipPlacer(root, hashes, delete=files.delete))


def car_job(job_id: str, car_number: int, passagem: int) -> Job:
    """What GET /jobs/{id} answers for a car's Enduro video, trimmed to what the studio reads."""
    return Job(
        id=job_id,
        state=JobState.DONE,
        source=IntakeSource(message_id=f"3EB0{job_id}", received_as=ReceivedAs.DOCUMENT),
        sha256="a" * 64,
        size_bytes=1000,
        prova="Enduro",
        car_number=car_number,
        team_name="Equipe Baja Exemplo",
        passagem=passagem,
    )


def general_job(job_id: str, title: str) -> Job:
    """The same for a general video (no car, no passagem)."""
    return Job(
        id=job_id,
        state=JobState.DONE,
        source=IntakeSource(message_id=f"3EB0{job_id}", received_as=ReceivedAs.DOCUMENT),
        sha256="b" * 64,
        size_bytes=1000,
        general_video=True,
        general_title=title,
    )


def deliver(library: StudioLibrary, relative_path: str, content: bytes, job: Job) -> Path:
    """A clip in the folder and at the top of latest.m3u, as a delivery leaves it."""
    destination = library.absolute_path(relative_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    library.record_clip(relative_path, job)
    return destination


def playlist_paths(library: StudioLibrary) -> list[str]:
    """The clips latest.m3u lists, top first (the lines that are not titles)."""
    lines = library.playlist_path.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if not line.startswith("#")]
