"""What installing the music pack does, one step at a time.

In order (INSTALL_STEPS):

    uv         download the pinned installer tool (uv) and unpack it
    python     create the pack's own Python environment
    torch      install PyTorch for NVIDIA GPUs (about 3 GB)
    packages   install the other pinned packages
    weights    download the Bandit v2 weights from Zenodo, check the SHA-256
    licences   put the licence texts and attributions next to the pack
    self_test  separate 20 seconds of test sound; measure the speed

Each step is a plain function of an InstallTools. Each can be run again
at any time ("Reparar", or after a restart half way): it either finds its
work already done or redoes it. Problems are raised as InstallProblem
with a pt-BR sentence for the page and Frota.

uv was chosen over "an embedded Python plus pip" (the brief's wording)
because it does the same job with one pinned exe: it downloads a
standalone Python, installs from lock files with hash checks, and keeps a
cache that makes a resumed install quick. Decision noted in design §53.
"""

import errno
import os
import shutil
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from worker.music_pack.downloads import (
    Downloader,
    DownloadError,
    DownloadHashMismatchError,
    DownloadNotPinnedError,
    ProgressCallback,
    StopCheck,
)
from worker.music_pack.pack_folder import PackFolder
from worker.music_pack.pack_lock import PackLock, requirements_have_hashes

STEP_UV = "uv"
STEP_PYTHON = "python"
STEP_TORCH = "torch"
STEP_PACKAGES = "packages"
STEP_WEIGHTS = "weights"
STEP_LICENCES = "licences"
STEP_SELF_TEST = "self_test"

# Free disk space an install needs: PyTorch's download (3 GB) and its
# unpacked files (5 GB) exist side by side for a moment, plus the weights.
REQUIRED_FREE_BYTES = 12 * 1024**3

DISK_FULL = (
    "O disco encheu durante a instalação. Libere espaço no disco da pasta de trabalho "
    "(a remoção de música ocupa cerca de 5,4 GB e precisa de 12 GB livres para instalar) "
    "e clique em Reparar."
)
NOT_ENOUGH_DISK = (
    "Não há espaço livre suficiente no disco da pasta de trabalho: a instalação precisa de "
    "12 GB livres (depois de pronta, a remoção de música ocupa cerca de 5,4 GB)."
)
DOWNLOAD_INTERRUPTED = (
    "O download de {what} foi interrompido (internet instável?). "
    "Clique em Reparar: ele continua de onde parou."
)
DOWNLOAD_CORRUPT = (
    "O arquivo baixado ({what}) não confere com o esperado (SHA-256 diferente) e foi apagado. "
    "Clique em Reparar para baixar de novo; se repetir, avise a equipe."
)
WEIGHTS_NOT_PINNED = (
    "Esta versão do Baja Worker ainda não tem o SHA-256 dos pesos do modelo fixado, "
    "então eles não são baixados. Avise a equipe (tools/pin_music_weights.py)."
)
COMMAND_FAILED = "A etapa “{step}” falhou (código {code}). Últimas linhas:\n{tail}"
SELF_TEST_FAILED = "O teste da remoção de música neste PC falhou: {reason}"


class InstallProblem(Exception):  # noqa: N818 - a problem to show, not a programming error
    """An install step could not finish; `sentence` is pt-BR, for the volunteer."""

    def __init__(self, sentence: str) -> None:
        self.sentence = sentence
        super().__init__(sentence)


class InstallStoppedError(Exception):
    """The worker is shutting down: stop quietly; the install resumes at the next start."""


@dataclass(frozen=True)
class CommandOutcome:
    exit_code: int
    output_tail: str


# Runs one command with extra environment variables and waits for it.
CommandRunner = Callable[[list[str], dict[str, str]], CommandOutcome]
# Runs the self-test and returns (speed × real time, GPU name), or raises InstallProblem.
SelfTest = Callable[[], tuple[float, str | None]]


@dataclass
class InstallTools:
    """Everything a step needs. Tests pass fakes for the three callables."""

    folder: PackFolder
    lock: PackLock
    downloader: Downloader
    run_command: CommandRunner
    run_self_test: SelfTest
    # Where the licence texts ship with the worker (copied next to the pack).
    notices_source: Path
    on_progress: ProgressCallback
    should_stop: StopCheck
    # Filled in by the self-test step, read by the installer.
    measured_speed_x_realtime: float | None = None
    measured_gpu_name: str | None = None


def uv_environment(folder: PackFolder) -> dict[str, str]:
    """Environment variables that keep everything uv does inside the pack folder."""
    return {
        "UV_CACHE_DIR": str(folder.download_cache),
        "UV_PYTHON_INSTALL_DIR": str(folder.python_installs),
        # Only the Python uv downloads itself: never one that happens to be
        # on the volunteer's PC, never the frozen worker's.
        "UV_PYTHON_PREFERENCE": "only-managed",
        # No settings from the volunteer's own uv.toml or pyproject files.
        "UV_NO_CONFIG": "1",
        "UV_NO_PROGRESS": "1",
    }


def _download(tools: InstallTools, pinned, destination: Path, what: str) -> None:
    try:
        tools.downloader.download(pinned, destination, tools.on_progress, tools.should_stop)
    except DownloadNotPinnedError as not_pinned:
        raise InstallProblem(WEIGHTS_NOT_PINNED) from not_pinned
    except DownloadHashMismatchError as corrupt:
        raise InstallProblem(DOWNLOAD_CORRUPT.format(what=what)) from corrupt
    except DownloadError as interrupted:
        if tools.should_stop():
            raise InstallStoppedError() from interrupted
        raise InstallProblem(DOWNLOAD_INTERRUPTED.format(what=what)) from interrupted


def _run(tools: InstallTools, step: str, command: list[str]) -> None:
    outcome = tools.run_command(command, uv_environment(tools.folder))
    if tools.should_stop():
        raise InstallStoppedError()
    if outcome.exit_code != 0:
        raise InstallProblem(
            COMMAND_FAILED.format(step=step, code=outcome.exit_code, tail=outcome.output_tail)
        )


def install_uv(tools: InstallTools) -> None:
    archive = tools.folder.uv_folder / tools.lock.uv_archive.file_name
    _download(tools, tools.lock.uv_archive, archive, "instalador (uv)")
    program_name = tools.folder.uv_program.name
    with zipfile.ZipFile(archive) as opened:
        opened.extract(program_name, tools.folder.uv_folder)
    # On Linux (tests, dry runs) a zip does not keep the "may be run" mark.
    os.chmod(tools.folder.uv_program, 0o755)


def create_python_environment(tools: InstallTools) -> None:
    # A half-made environment from an interrupted try is thrown away first.
    shutil.rmtree(tools.folder.environment, ignore_errors=True)
    command = [
        str(tools.folder.uv_program), "venv",
        "--python", tools.lock.python_version,
        str(tools.folder.environment),
    ]  # fmt: skip
    _run(tools, STEP_PYTHON, command)


def _pip_install_command(tools: InstallTools, index_url: str, requirements: Path) -> list[str]:
    command = [
        str(tools.folder.uv_program), "pip", "install",
        "--python", str(tools.folder.environment_python),
        # Every package is pinned in the lock files; nothing else may come along.
        "--no-deps",
        "--index-url", index_url,
    ]  # fmt: skip
    if requirements_have_hashes(requirements):
        command.append("--require-hashes")
    return [*command, "-r", str(requirements)]


def install_torch(tools: InstallTools) -> None:
    command = _pip_install_command(tools, tools.lock.torch_index_url, tools.lock.torch_requirements)
    _run(tools, STEP_TORCH, command)


def install_packages(tools: InstallTools) -> None:
    command = _pip_install_command(tools, tools.lock.pypi_index_url, tools.lock.pypi_requirements)
    _run(tools, STEP_PACKAGES, command)


def download_weights(tools: InstallTools) -> None:
    destination = tools.folder.weights_folder / tools.lock.weights.file_name
    _download(tools, tools.lock.weights, destination, "pesos do modelo (446 MB)")


def keep_licences_with_the_pack(tools: InstallTools) -> None:
    shutil.rmtree(tools.folder.licences_folder, ignore_errors=True)
    shutil.copytree(tools.notices_source, tools.folder.licences_folder)


def run_self_test(tools: InstallTools) -> None:
    speed, gpu_name = tools.run_self_test()
    tools.measured_speed_x_realtime = speed
    tools.measured_gpu_name = gpu_name


InstallStepFunction = Callable[[InstallTools], None]
INSTALL_STEPS: list[tuple[str, InstallStepFunction]] = [
    (STEP_UV, install_uv),
    (STEP_PYTHON, create_python_environment),
    (STEP_TORCH, install_torch),
    (STEP_PACKAGES, install_packages),
    (STEP_WEIGHTS, download_weights),
    (STEP_LICENCES, keep_licences_with_the_pack),
    (STEP_SELF_TEST, run_self_test),
]
INSTALL_STEP_NAMES = [name for name, _ in INSTALL_STEPS]


def is_disk_full_error(error: OSError) -> bool:
    return error.errno == errno.ENOSPC
