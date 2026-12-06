"""One MusicPack per worker: what the page, the heartbeat and the renders talk to.

It answers three questions and takes two orders:

    status()            where is the pack? (unsupported / absent / installing
                        / ready / failed / removing, with step and percent)
    render_features()   ["music_removal"] when ready, else nothing
    separator()         the thing a render uses to split a clip's sound

    start_install()     install, repair or resume (the same steps)
    start_remove()      delete it

Both orders return at once and do the work in a background thread; asking
twice while one runs does nothing. Orders also arrive from Frota as
commands in heartbeat answers (take_command): each has an id, and the id
of the newest one taken on is remembered on disk, so the same request is
never run twice, even across a restart.

An install interrupted by a restart is resumed by resume_interrupted_install().
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from shared.models import (
    MusicPackAction,
    MusicPackCommand,
    MusicPackReport,
    MusicPackState,
    RenderFeature,
)
from worker.leases import CancelToken
from worker.media_tools import MediaTools, ProcessTimedOutError, run_cancellable_process
from worker.music_pack import installer
from worker.music_pack.child_processes import (
    environment_for_a_pack_program,
    started_outside_the_frozen_worker,
)
from worker.music_pack.downloads import Downloader, HttpDownloader
from worker.music_pack.gpu_check import GpuCheck, check_gpu
from worker.music_pack.install_steps import CommandOutcome, InstallTools
from worker.music_pack.pack_folder import PackFolder, pack_folder_in
from worker.music_pack.pack_lock import PackLock, load_pack_lock
from worker.music_pack.pack_record import load_record, save_record
from worker.music_pack.self_test import run_pack_self_test
from worker.music_pack.separation import PackStemSeparator, StemSeparator

logger = logging.getLogger(__name__)

RUNTIME_FOLDER_NAME = "runtime"
SEPARATION_SCRIPT_NAME = "separate_stems.py"
LICENCES_FOLDER_NAME = "licences"
# One install command (PyTorch's 3 GB download above all) may take this long.
INSTALL_COMMAND_TIME_LIMIT_SECONDS = 3 * 3600.0


@dataclass(frozen=True)
class PackStatus:
    """A snapshot for the page and the heartbeat. `problem` is pt-BR."""

    state: MusicPackState
    step: str | None = None
    percent: float | None = None
    problem: str | None = None
    gpu_name: str | None = None
    speed_x_realtime: float | None = None


def runtime_folder() -> Path:
    """Where the pack's script and vendored model code ship with the worker."""
    return Path(str(resources.files("worker.music_pack"))) / RUNTIME_FOLDER_NAME


class MusicPack:
    def __init__(
        self,
        *,
        folder: PackFolder,
        lock: PackLock,
        gpu: Callable[[], GpuCheck],
        make_tools: Callable[["MusicPack"], InstallTools],
        disk_free: installer.DiskFree,
        run_in_background: bool = True,
    ) -> None:
        """`make_tools` builds the install's tools (tests pass fakes);
        `run_in_background=False` makes orders run to the end before
        returning (tests)."""
        self.folder = folder
        self.lock = lock
        self._gpu = gpu
        self._make_tools = make_tools
        self._disk_free = disk_free
        self._run_in_background = run_in_background
        # Guards the fields below; never held while an order runs.
        self._state_lock = threading.Lock()
        self._busy_with: MusicPackState | None = None
        self._step: str | None = None
        self._percent: float | None = None
        # Held by a running separation, and by a removal: never both at once.
        self.in_use = threading.Lock()
        self._gpu_check = gpu()

    # --- Questions ---

    def status(self) -> PackStatus:
        record = load_record(self.folder.record_file)
        with self._state_lock:
            busy_with, step, percent = self._busy_with, self._step, self._percent
        gpu_name = record.gpu_name or self._gpu_check.gpu_name
        if busy_with is not None:
            return PackStatus(busy_with, step=step, percent=percent, gpu_name=gpu_name)
        if not self._gpu_check.supported:
            return PackStatus(
                MusicPackState.UNSUPPORTED, problem=self._gpu_check.problem, gpu_name=gpu_name
            )
        if installer.install_is_complete(record, self.lock.fingerprint()):
            return PackStatus(
                MusicPackState.READY, gpu_name=gpu_name, speed_x_realtime=record.speed_x_realtime
            )
        if record.problem is not None:
            return PackStatus(MusicPackState.FAILED, problem=record.problem, gpu_name=gpu_name)
        return PackStatus(MusicPackState.ABSENT, gpu_name=gpu_name)

    def report(self) -> MusicPackReport:
        """The status as every heartbeat sends it."""
        status = self.status()
        return MusicPackReport(
            state=status.state,
            step=status.step,
            percent=status.percent,
            problem=status.problem[:500] if status.problem else None,
            gpu_name=status.gpu_name,
            speed_x_realtime=status.speed_x_realtime,
            last_command_id=load_record(self.folder.record_file).last_command_id,
        )

    def render_features(self) -> list[str]:
        """What a ready pack adds to the worker's declared render features."""
        if self.status().state == MusicPackState.READY:
            return [RenderFeature.MUSIC_REMOVAL.value]
        return []

    def separator(self) -> StemSeparator:
        return PackStemSeparator(
            python_program=self.folder.environment_python,
            script=runtime_folder() / SEPARATION_SCRIPT_NAME,
            weights=self.folder.weights_folder / self.lock.weights.file_name,
            in_use=self.in_use,
        )

    # --- Orders ---

    def start_install(self) -> bool:
        """Install, repair or resume. False when it cannot start (busy, or no usable GPU)."""
        self._gpu_check = self._gpu()  # the driver may have been updated since the start
        if not self._gpu_check.supported:
            return False
        return self._start(MusicPackState.INSTALLING, self._install_now)

    def start_remove(self) -> bool:
        return self._start(MusicPackState.REMOVING, self._remove_now)

    def take_command(self, command: MusicPackCommand) -> None:
        """A request from Frota, out of a heartbeat answer. Each id is acted on once."""
        record = load_record(self.folder.record_file)
        if record.last_command_id == command.id:
            return
        # Remembered before acting: a crash half way must not run it twice.
        record.last_command_id = command.id
        save_record(self.folder.record_file, record)
        logger.info("music pack: taking on Frota's request '%s'", command.action)
        if command.action == MusicPackAction.INSTALL:
            self.start_install()
        elif command.action == MusicPackAction.REMOVE:
            self.start_remove()
        # An action from a newer orchestrator that we do not know: noted, ignored.

    def resume_interrupted_install(self) -> None:
        """At start: go on with an install that a restart (or an update) cut short."""
        record = load_record(self.folder.record_file)
        finished = installer.install_is_complete(record, self.lock.fingerprint())
        if record.install_wanted and not finished and record.problem is None:
            logger.info("music pack: resuming the interrupted install")
            self.start_install()

    # --- How orders run ---

    def _start(self, busy_state: MusicPackState, work: Callable[[], None]) -> bool:
        with self._state_lock:
            if self._busy_with is not None:
                return False
            self._busy_with, self._step, self._percent = busy_state, None, None

        def run() -> None:
            try:
                work()
            except Exception:
                logger.exception("music pack: unexpected error")
            finally:
                with self._state_lock:
                    self._busy_with, self._step, self._percent = None, None, None

        if self._run_in_background:
            threading.Thread(target=run, name="music-pack", daemon=True).start()
        else:
            run()
        return True

    def _install_now(self) -> None:
        installer.install(self._make_tools(self), self._disk_free, self._show_step)

    def _remove_now(self) -> None:
        # Waits for a separation in progress to end before deleting its files.
        with self.in_use:
            installer.remove(self.folder.root, self.folder.record_file)

    def _show_step(self, step: str | None) -> None:
        with self._state_lock:
            self._step, self._percent = step, None

    def show_download_progress(self, received_bytes: int, total_bytes: int | None) -> None:
        percent = None
        if total_bytes:
            percent = min(100.0, 100.0 * received_bytes / total_bytes)
        with self._state_lock:
            self._percent = percent


def build_music_pack(
    working_folder: Path,
    media: MediaTools,
    shutdown: threading.Event,
    *,
    downloader: Downloader | None = None,
    disk_free: installer.DiskFree,
) -> MusicPack:
    """The real pack of this worker: real downloads, real uv, real self-test."""
    folder = pack_folder_in(working_folder)
    cancel = CancelToken(None, shutdown)

    def run_command(command: list[str], extra_environment: dict[str, str]) -> CommandOutcome:
        try:
            exit_code, output_tail = run_cancellable_process(
                command,
                cancel,
                time_limit_seconds=INSTALL_COMMAND_TIME_LIMIT_SECONDS,
                environment=environment_for_a_pack_program(extra_environment),
                around_start=started_outside_the_frozen_worker,
            )
        except ProcessTimedOutError as too_slow:
            return CommandOutcome(exit_code=-1, output_tail=f"{too_slow}\n{too_slow.stderr_tail}")
        except RuntimeError as cannot_start:
            return CommandOutcome(exit_code=-1, output_tail=str(cannot_start))
        return CommandOutcome(exit_code=exit_code, output_tail=output_tail)

    def make_tools(pack: MusicPack) -> InstallTools:
        return InstallTools(
            folder=folder,
            lock=pack.lock,
            downloader=downloader or HttpDownloader(),
            run_command=run_command,
            run_self_test=lambda: run_pack_self_test(
                media, pack.separator(), folder.self_test_folder, cancel
            ),
            notices_source=runtime_folder() / LICENCES_FOLDER_NAME,
            on_progress=pack.show_download_progress,
            should_stop=shutdown.is_set,
        )

    return MusicPack(
        folder=folder,
        lock=load_pack_lock(),
        gpu=check_gpu,
        make_tools=make_tools,
        disk_free=disk_free,
    )
