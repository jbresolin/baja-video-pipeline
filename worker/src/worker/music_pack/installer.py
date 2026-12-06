"""Run the install steps in order, remembering each finished one; and remove the pack.

`install()` is the whole state machine of an install, and safe to call
again and again:

  * steps already finished with the same pins are skipped (so "Reparar"
    and a resume after a restart continue where the last try stopped);
  * if the worker was updated and pins changed (pack_lock.fingerprint),
    every step runs again, quickly, from uv's cache;
  * a step's problem is written to the record and ends this try;
  * a shutdown ends it without a problem: the next start resumes.

The record is saved after every step, so it is always true on disk.
"""

import logging
import shutil
from collections.abc import Callable
from pathlib import Path

from worker.music_pack.install_steps import (
    DISK_FULL,
    INSTALL_STEP_NAMES,
    INSTALL_STEPS,
    NOT_ENOUGH_DISK,
    REQUIRED_FREE_BYTES,
    STEP_TORCH,
    InstallProblem,
    InstallStoppedError,
    InstallTools,
    is_disk_full_error,
)
from worker.music_pack.pack_record import PackRecord, load_record, save_record

logger = logging.getLogger(__name__)

REMOVE_FAILED = (
    "Não foi possível apagar a pasta da remoção de música ({error}). "
    "Feche programas que possam estar usando a pasta e tente de novo."
)
UNEXPECTED_PROBLEM = "Erro inesperado na etapa “{step}”: {error}"

# Called with the step now running (None when the install ended).
StepCallback = Callable[[str | None], None]
# Free bytes on the disk holding the given folder.
DiskFree = Callable[[Path], int]


def install_is_complete(record: PackRecord, lock_fingerprint: str) -> bool:
    """True when every step finished with the pins this worker ships."""
    same_pins = record.lock_fingerprint == lock_fingerprint
    return same_pins and all(step in record.finished_steps for step in INSTALL_STEP_NAMES)


def install(tools: InstallTools, disk_free: DiskFree, on_step: StepCallback) -> PackRecord:
    """Do every step still missing; returns the record as saved."""
    record_file = tools.folder.record_file
    record = load_record(record_file)
    fingerprint = tools.lock.fingerprint()
    if record.lock_fingerprint != fingerprint:
        record.lock_fingerprint = fingerprint
        record.finished_steps = []
    record.install_wanted = True
    record.problem = None
    save_record(record_file, record)

    try:
        _check_free_space(tools, record, disk_free)
        for step_name, step_function in INSTALL_STEPS:
            if step_name in record.finished_steps:
                continue
            if tools.should_stop():
                raise InstallStoppedError()
            on_step(step_name)
            logger.info("music pack install: step %s", step_name)
            _run_one_step(tools, step_name, step_function)
            record.finished_steps.append(step_name)
            if tools.measured_speed_x_realtime is not None:
                record.speed_x_realtime = tools.measured_speed_x_realtime
                record.gpu_name = tools.measured_gpu_name
            save_record(record_file, record)
    except InstallProblem as problem:
        logger.warning("music pack install stopped: %s", problem.sentence)
        record.problem = problem.sentence
        save_record(record_file, record)
    except InstallStoppedError:
        logger.info("music pack install paused for shutdown; it resumes at the next start")
    finally:
        on_step(None)
    return record


def _check_free_space(tools: InstallTools, record: PackRecord, disk_free: DiskFree) -> None:
    """Refuse to start the big download without room for it (once it is in, no need)."""
    if STEP_TORCH in record.finished_steps:
        return
    tools.folder.root.mkdir(parents=True, exist_ok=True)
    if disk_free(tools.folder.root) < REQUIRED_FREE_BYTES:
        raise InstallProblem(NOT_ENOUGH_DISK)


def _run_one_step(tools: InstallTools, step_name: str, step_function) -> None:
    try:
        step_function(tools)
    except (InstallProblem, InstallStoppedError):
        raise
    except OSError as error:
        if is_disk_full_error(error):
            raise InstallProblem(DISK_FULL) from error
        raise InstallProblem(UNEXPECTED_PROBLEM.format(step=step_name, error=error)) from error
    except Exception as error:  # a bug must show on the page, not kill the thread silently
        logger.exception("music pack install: unexpected error in step %s", step_name)
        raise InstallProblem(UNEXPECTED_PROBLEM.format(step=step_name, error=error)) from error


def remove(pack_root: Path, record_file: Path) -> PackRecord:
    """Delete the pack from the disk. The record survives only to carry a problem."""
    previous = load_record(record_file)
    try:
        if pack_root.exists():
            shutil.rmtree(pack_root)
    except OSError as error:
        logger.warning("music pack removal failed: %s", error)
        failed = PackRecord(
            install_wanted=False,
            problem=REMOVE_FAILED.format(error=error),
            last_command_id=previous.last_command_id,
        )
        save_record(record_file, failed)
        return failed
    # Only what must outlive the files: which Frota request was already done.
    removed = PackRecord(last_command_id=previous.last_command_id)
    if previous.last_command_id is not None:
        save_record(record_file, removed)
    return removed
