"""Stand-ins for the music pack's outside world (LIVESTACK-87). Not a test file.

A real install downloads gigabytes and needs an NVIDIA GPU. The tests
replace the three things that touch the outside world with small fakes
that write tiny files and remember what they were asked:

  * FakeDownloader instead of real downloads (it can be told to fail the
    ways a real connection does);
  * FakeCommandRunner instead of running uv;
  * FakeSeparator instead of running PyTorch.

`build_test_pack` puts them together into a MusicPack whose orders run to
the end before returning, so a test reads top to bottom.
"""

import threading
from dataclasses import dataclass, field
from pathlib import Path

from worker.leases import CancelToken
from worker.music_pack.downloads import (
    DownloadHashMismatchError,
    DownloadInterruptedError,
    DownloadNotPinnedError,
)
from worker.music_pack.gpu_check import NO_NVIDIA_GPU, GpuCheck
from worker.music_pack.install_steps import CommandOutcome, InstallTools
from worker.music_pack.manager import MusicPack
from worker.music_pack.pack_folder import pack_folder_in
from worker.music_pack.pack_lock import PackLock, PinnedDownload
from worker.music_pack.separation import MusicSeparationError, StemFiles

GIGABYTE = 1024**3
PLENTY_OF_DISK_BYTES = 200 * GIGABYTE
# What the real self-test measured on the test PC: 8.5 s of audio per second.
MEASURED_SPEED = 8.5
A_SUPPORTED_GPU = GpuCheck(gpu_name="NVIDIA GeForce RTX 3060", problem=None)
NO_GPU = GpuCheck(gpu_name=None, problem=NO_NVIDIA_GPU)
# A made-up SHA-256 for the fake files (64 hex digits, obviously not real).
FAKE_SHA256 = "ab" * 32


def test_lock(tmp_path: Path, *, weights_sha256: str | None = FAKE_SHA256) -> PackLock:
    """Pins like the real pack.lock.json, pointing at servers that do not exist."""
    pins_folder = tmp_path / "pins"
    pins_folder.mkdir(exist_ok=True)
    torch_requirements = pins_folder / "requirements-torch-nvidia.lock"
    pypi_requirements = pins_folder / "requirements-pypi.lock"
    torch_requirements.write_text("torch==2.7.1+cu128\n", encoding="utf-8")
    pypi_requirements.write_text("numpy==2.3.5 --hash=sha256:" + "cd" * 32 + "\n", encoding="utf-8")
    return PackLock(
        pack_version=1,
        uv_version="0.9.17",
        uv_archive=PinnedDownload(
            url="https://downloads.example.test/uv.zip",
            file_name="uv.zip",
            sha256=FAKE_SHA256,
            size_bytes=1000,
        ),
        python_version="3.12",
        torch_index_url="https://torch.example.test/whl/cu128",
        pypi_index_url="https://pypi.example.test/simple",
        weights=PinnedDownload(
            url="https://weights.example.test/checkpoint-multi.ckpt",
            file_name="checkpoint-multi.ckpt",
            sha256=weights_sha256,
            size_bytes=4000,
        ),
        torch_requirements=torch_requirements,
        pypi_requirements=pypi_requirements,
    )


@dataclass
class FakeDownloader:
    """Writes a small file instead of downloading. `fail_next` makes one download fail.

    fail_next maps a file name to "interrupted" or "wrong_hash"; the entry
    is used once, so the next try of the same file succeeds.
    """

    fail_next: dict[str, str] = field(default_factory=dict)
    downloaded: list[str] = field(default_factory=list)

    def download(self, pinned, destination, on_progress, should_stop) -> None:
        if not pinned.is_pinned:
            raise DownloadNotPinnedError(pinned.file_name)
        failure = self.fail_next.pop(pinned.file_name, None)
        if failure == "interrupted":
            raise DownloadInterruptedError(f"{pinned.file_name}: connection reset")
        if failure == "wrong_hash":
            raise DownloadHashMismatchError(f"{pinned.file_name}: SHA-256 differs")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if pinned.file_name.endswith(".zip"):
            _write_fake_uv_archive(destination)
        else:
            destination.write_bytes(b"fake weights, not a real model")
        on_progress(pinned.size_bytes or 0, pinned.size_bytes)
        self.downloaded.append(pinned.file_name)


def _write_fake_uv_archive(destination: Path) -> None:
    """A zip holding files named like uv's, as the real release archive does."""
    import zipfile

    with zipfile.ZipFile(destination, "w") as archive:
        archive.writestr("uv", "not the real uv")
        archive.writestr("uv.exe", "not the real uv")


@dataclass
class FakeCommandRunner:
    """Remembers each command instead of running it. `exit_codes` fails a step by name.

    The step is recognised by a word of its command line ("venv" for the
    Python step, the index URL for the two package steps).
    """

    exit_codes: dict[str, int] = field(default_factory=dict)
    commands: list[list[str]] = field(default_factory=list)
    environments: list[dict[str, str]] = field(default_factory=list)
    raise_disk_full_on: str | None = None

    def __call__(self, command: list[str], environment: dict[str, str]) -> CommandOutcome:
        self.commands.append(command)
        self.environments.append(environment)
        line = " ".join(command)
        if self.raise_disk_full_on is not None and self.raise_disk_full_on in line:
            import errno

            raise OSError(errno.ENOSPC, "No space left on device")
        for word, exit_code in self.exit_codes.items():
            if word in line:
                return CommandOutcome(exit_code=exit_code, output_tail="error: something failed")
        return CommandOutcome(exit_code=0, output_tail="")


@dataclass
class FakeSeparator:
    """Writes three small "stems" instead of running the model.

    `failure` makes it raise that sentence, as the real one does when the
    script crashes or runs out of time.
    """

    failure: str | None = None
    calls: list[tuple[Path, float]] = field(default_factory=list)

    def separate(
        self, audio: Path, output_folder: Path, *, time_limit_seconds: float, cancel: CancelToken
    ) -> StemFiles:
        self.calls.append((audio, time_limit_seconds))
        if self.failure is not None:
            raise MusicSeparationError(self.failure)
        output_folder.mkdir(parents=True, exist_ok=True)
        stems = StemFiles(
            speech=output_folder / "speech.wav",
            music=output_folder / "music.wav",
            effects=output_folder / "effects.wav",
            speed_x_realtime=MEASURED_SPEED,
            device_name="NVIDIA GeForce RTX 3060",
        )
        for stem in (stems.speech, stems.music, stems.effects):
            stem.write_bytes(b"fake stem")
        return stems


@dataclass
class TestPack:
    """A MusicPack on fakes, with the fakes at hand for the test to steer and inspect."""

    __test__ = False  # not a test class, whatever its name starts with

    pack: MusicPack
    downloader: FakeDownloader
    commands: FakeCommandRunner
    self_test_problem: list[str]
    free_disk_bytes: list[int]
    gpu: list[GpuCheck]


def build_test_pack(
    tmp_path: Path,
    *,
    gpu: GpuCheck = A_SUPPORTED_GPU,
    lock: PackLock | None = None,
    free_disk_bytes: int = PLENTY_OF_DISK_BYTES,
) -> TestPack:
    """A pack in `tmp_path/trabalho/music_pack` whose installs touch nothing real."""
    from worker.music_pack.install_steps import InstallProblem

    downloader = FakeDownloader()
    commands = FakeCommandRunner()
    # One-element lists so a test can change the value after the pack is built.
    self_test_problem: list[str] = []
    free_disk = [free_disk_bytes]
    current_gpu = [gpu]
    notices = tmp_path / "shipped-licences"
    notices.mkdir(exist_ok=True)
    (notices / "THIRD_PARTY_NOTICES.md").write_text("notices for tests", encoding="utf-8")
    folder = pack_folder_in(tmp_path / "trabalho")
    stop = threading.Event()

    def self_test() -> tuple[float, str | None]:
        if self_test_problem:
            raise InstallProblem(self_test_problem[0])
        return MEASURED_SPEED, "NVIDIA GeForce RTX 3060"

    def make_tools(pack: MusicPack) -> InstallTools:
        return InstallTools(
            folder=folder,
            lock=pack.lock,
            downloader=downloader,
            run_command=commands,
            run_self_test=self_test,
            notices_source=notices,
            on_progress=pack.show_download_progress,
            should_stop=stop.is_set,
        )

    pack = MusicPack(
        folder=folder,
        lock=lock or test_lock(tmp_path),
        gpu=lambda: current_gpu[0],
        make_tools=make_tools,
        disk_free=lambda _folder: free_disk[0],
        run_in_background=False,
    )
    return TestPack(pack, downloader, commands, self_test_problem, free_disk, current_gpu)


test_lock.__test__ = False  # a builder, not a test, whatever its name starts with
