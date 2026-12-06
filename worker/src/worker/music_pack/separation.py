"""Split a WAV into speech, music and effects by running the pack's script.

This is the narrow doorway between the worker and PyTorch. A render only
knows `StemSeparator.separate(audio, output_folder, ...)`; behind it,
`PackStemSeparator` runs

    <pack>/venv/python  <worker>/music_pack/runtime/separate_stems.py
        --input cut.wav --output-dir stems --weights <weights> --result result.json

as a separate process, with a time limit, and believes it only when all
of these hold: exit code 0, a result file saying "ok", and three stem
files that exist and are not empty. Anything else is a
MusicSeparationError with a sentence for the reviewer. So a render can
never go on with a missing stem (a silent clip) or fall back to the
original sound (a clip with the music left in, without saying so).

Tests use a fake separator for renders, and fake processes for this class.
"""

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from worker.failures import TaskFailedError
from worker.leases import CancelToken
from worker.media_tools import ProcessTimedOutError, run_cancellable_process
from worker.music_pack.child_processes import (
    environment_for_a_pack_program,
    started_outside_the_frozen_worker,
)

SPEECH_FILE_NAME = "speech.wav"
MUSIC_FILE_NAME = "music.wav"
EFFECTS_FILE_NAME = "effects.wav"
RESULT_FILE_NAME = "result.json"

# Starting Python, importing PyTorch, waking the GPU and reading the
# weights takes this long at worst on a slow disk, before any audio is touched.
STARTUP_ALLOWANCE_SECONDS = 180.0
# The separation itself may take this many times longer than the self-test
# predicted (another program using the GPU, a hot laptop) before it is stopped.
SLOWDOWN_ALLOWED = 4.0
# With no measured speed (never the case for a ready pack), assume real time.
ASSUMED_SPEED_X_REALTIME = 1.0

# Runs a command with a time limit; returns (exit code, last stderr lines)
# or raises ProcessTimedOutError. The real one is run_cancellable_process.
ProcessRunner = Callable[..., tuple[int, str]]


class MusicSeparationError(TaskFailedError):
    """The clip's sound could not be separated; the message tells the reviewer why.

    A TaskFailedError, so the render fails with scope "worker" and is
    offered to another PC with the pack (worker.failures).
    """


@dataclass(frozen=True)
class StemFiles:
    """The three parts of a clip's sound, each a WAV as long as the clip."""

    speech: Path
    music: Path
    effects: Path
    # Seconds of audio separated per second of work, for the self-test.
    speed_x_realtime: float | None = None
    device_name: str | None = None


class StemSeparator(Protocol):
    def separate(
        self, audio: Path, output_folder: Path, *, time_limit_seconds: float, cancel: CancelToken
    ) -> StemFiles:
        """Write the stems of `audio` into `output_folder`, or raise MusicSeparationError."""


def separation_time_limit_seconds(clip_seconds: float, speed_x_realtime: float | None) -> float:
    """How long a separation of a clip this long may run on a PC this fast.

    A 60 s clip on a PC that measured 8.5× real time: about 7 s expected,
    28 s allowed, plus the start-up allowance.
    """
    speed = speed_x_realtime or ASSUMED_SPEED_X_REALTIME
    expected_seconds = clip_seconds / speed
    return STARTUP_ALLOWANCE_SECONDS + expected_seconds * SLOWDOWN_ALLOWED


class PackStemSeparator:
    def __init__(
        self,
        *,
        python_program: Path,
        script: Path,
        weights: Path,
        in_use: threading.Lock,
        run_process: ProcessRunner = run_cancellable_process,
        device: str = "cuda",
    ) -> None:
        """`in_use` is held while the script runs, so the pack is never
        removed from under a running separation (worker.music_pack.manager)."""
        self._python_program = python_program
        self._script = script
        self._weights = weights
        self._in_use = in_use
        self._run_process = run_process
        self._device = device

    def separate(
        self, audio: Path, output_folder: Path, *, time_limit_seconds: float, cancel: CancelToken
    ) -> StemFiles:
        output_folder.mkdir(parents=True, exist_ok=True)
        result_file = output_folder / RESULT_FILE_NAME
        # Leftovers of an earlier try must never be mistaken for this run's.
        for name in (SPEECH_FILE_NAME, MUSIC_FILE_NAME, EFFECTS_FILE_NAME, RESULT_FILE_NAME):
            (output_folder / name).unlink(missing_ok=True)
        command = [
            str(self._python_program),
            str(self._script),
            "--input", str(audio),
            "--output-dir", str(output_folder),
            "--weights", str(self._weights),
            "--result", str(result_file),
            "--device", self._device,
        ]  # fmt: skip
        with self._in_use:
            try:
                exit_code, stderr_tail = self._run_process(
                    command,
                    cancel,
                    time_limit_seconds=time_limit_seconds,
                    # The pack's Python must not pick up the frozen worker's own.
                    environment=environment_for_a_pack_program(),
                    around_start=started_outside_the_frozen_worker,
                )
            except ProcessTimedOutError as too_slow:
                raise MusicSeparationError(
                    "a separação da música passou do tempo limite de "
                    f"{too_slow.time_limit_seconds:.0f} s e foi interrompida"
                ) from too_slow
            except RuntimeError as cannot_start:
                raise MusicSeparationError(
                    f"não foi possível iniciar a separação da música: {cannot_start}"
                ) from cannot_start
        result = _read_result(result_file)
        if exit_code != 0 or not result.get("ok"):
            reason = result.get("error") or stderr_tail or "sem mensagem"
            raise MusicSeparationError(
                f"a separação da música falhou (código {exit_code}): {reason}", exit_code
            )
        stems = StemFiles(
            speech=output_folder / SPEECH_FILE_NAME,
            music=output_folder / MUSIC_FILE_NAME,
            effects=output_folder / EFFECTS_FILE_NAME,
            speed_x_realtime=_speed_from(result),
            device_name=result.get("device_name"),
        )
        for stem in (stems.speech, stems.music, stems.effects):
            if not stem.exists() or stem.stat().st_size == 0:
                raise MusicSeparationError(
                    f"a separação da música terminou sem escrever {stem.name}"
                )
        return stems


def _read_result(result_file: Path) -> dict:
    """The script's result file; {} when it is missing or unreadable (a crash)."""
    try:
        result = json.loads(result_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return result if isinstance(result, dict) else {}


def _speed_from(result: dict) -> float | None:
    audio_seconds = result.get("audio_seconds")
    work_seconds = result.get("separation_seconds")
    if not audio_seconds or not work_seconds:
        return None
    return audio_seconds / work_seconds
