"""What the worker believes from the separation script, and what it refuses (LIVESTACK-87).

What this module is for: the music pack's script runs as a separate
program (it needs PyTorch, which the worker's exe does not have).
worker.music_pack.separation starts it, waits with a time limit, and only
believes it when everything adds up. This is where "never a silent clip,
never a clip with the music left in without saying so" is enforced.

What these tests prove, with a pretend program instead of the real script:
  * a clean run gives the three stems and the measured speed;
  * a run past its time limit, a crash, a run that reports an error, and
    a run that "succeeds" without writing every stem all become an error
    with a sentence a reviewer can read;
  * the time limit follows the clip's length and the PC's measured speed;
  * the command line is the documented one.

What they do not cover: the real script (test_separate_stems_real.py).
"""

import json
import threading

import pytest

from worker.leases import CancelToken
from worker.media_tools import ProcessTimedOutError
from worker.music_pack.separation import (
    MusicSeparationError,
    PackStemSeparator,
    separation_time_limit_seconds,
)

ALL_STEMS = ("speech.wav", "music.wav", "effects.wav")


class PretendScript:
    """Stands in for running separate_stems.py: writes what a real run would, or misbehaves.

    `stems` are the stem files it writes; `result` is the JSON it leaves;
    `exit_code` what the program returns; `times_out` makes it run past
    the limit instead.
    """

    def __init__(self, *, stems=ALL_STEMS, result=None, exit_code=0, times_out=False) -> None:
        self.stems = stems
        self.result = result
        self.exit_code = exit_code
        self.times_out = times_out
        self.command: list[str] | None = None
        self.time_limit_seconds: float | None = None

    def __call__(self, command, cancel, *, time_limit_seconds, environment, around_start):
        self.command = command
        self.time_limit_seconds = time_limit_seconds
        self.environment = environment
        if self.times_out:
            raise ProcessTimedOutError(time_limit_seconds, "")
        output_folder = _argument_after(command, "--output-dir")
        for name in self.stems:
            (output_folder / name).write_bytes(b"pretend audio")
        if self.result is not None:
            _argument_after(command, "--result").write_text(json.dumps(self.result))
        return self.exit_code, "Traceback: the last lines the program printed"


def _argument_after(command: list[str], flag: str):
    from pathlib import Path

    return Path(command[command.index(flag) + 1])


def separator_running(script: PretendScript, tmp_path) -> PackStemSeparator:
    return PackStemSeparator(
        python_program=tmp_path / "music_pack" / "venv" / "python",
        script=tmp_path / "runtime" / "separate_stems.py",
        weights=tmp_path / "music_pack" / "weights" / "checkpoint-multi.ckpt",
        in_use=threading.Lock(),
        run_process=script,
    )


def separate_a_clip(separator: PackStemSeparator, tmp_path):
    """Ask for the stems of a (pretend) 12-second cut, allowing 200 seconds."""
    cut_audio = tmp_path / "original.wav"
    cut_audio.write_bytes(b"pretend audio of the cut")
    cancel = CancelToken(None, threading.Event())
    return separator.separate(
        cut_audio, tmp_path / "stems", time_limit_seconds=200.0, cancel=cancel
    )


# What the real script writes after separating 12 s of audio in 1.5 s.
A_GOOD_RESULT = {
    "ok": True,
    "audio_seconds": 12.0,
    "separation_seconds": 1.5,
    "device_name": "NVIDIA GeForce RTX 3060",
}


def test_a_clean_run_gives_the_three_stems_and_the_speed(tmp_path):
    # Arrange: a script that behaves.
    script = PretendScript(result=A_GOOD_RESULT)

    # Act: separate a clip.
    stems = separate_a_clip(separator_running(script, tmp_path), tmp_path)

    # Assert: three files, and the speed worked out from the result (12 s
    # of audio in 1.5 s of work = 8 times real time).
    assert stems.speech.name == "speech.wav" and stems.speech.is_file(), "speech must be there"
    assert stems.music.name == "music.wav" and stems.music.is_file(), "music must be there"
    assert stems.effects.name == "effects.wav" and stems.effects.is_file(), "effects too"
    assert stems.speed_x_realtime == 8.0, "12 s of audio in 1.5 s is 8× real time"


def test_the_script_is_started_with_the_documented_command_line(tmp_path):
    # Arrange: a script that behaves.
    script = PretendScript(result=A_GOOD_RESULT)

    # Act: separate a clip.
    separate_a_clip(separator_running(script, tmp_path), tmp_path)

    # Assert: the pack's own Python runs the script that ships with the
    # worker, on the GPU, with the pack's weights, under our time limit.
    command = script.command
    assert command[0].endswith("python"), "the pack's Python, not the worker's"
    assert command[1].endswith("separate_stems.py"), "the script that ships with the worker"
    assert _argument_after(command, "--weights").name == "checkpoint-multi.ckpt"
    assert command[command.index("--device") + 1] == "cuda", "the worker always asks for the GPU"
    assert script.time_limit_seconds == 200.0, "the caller's time limit is passed on"


def test_a_run_past_its_time_limit_is_an_error_naming_the_limit(tmp_path):
    # Arrange: a script that hangs (a GPU driver gone bad, for one).
    script = PretendScript(times_out=True)

    # Act and assert: an error whose sentence names the limit.
    with pytest.raises(MusicSeparationError) as raised:
        separate_a_clip(separator_running(script, tmp_path), tmp_path)
    assert "tempo limite de 200 s" in raised.value.message, "the reviewer must see it timed out"


def test_a_crash_is_an_error_with_the_programs_last_lines(tmp_path):
    # Arrange: the program dies (exit code 1) without writing a result.
    script = PretendScript(stems=(), result=None, exit_code=1)

    # Act and assert: an error with the exit code and what it printed last.
    with pytest.raises(MusicSeparationError) as raised:
        separate_a_clip(separator_running(script, tmp_path), tmp_path)
    assert "código 1" in raised.value.message, "the exit code must be in the sentence"
    assert "the last lines the program printed" in raised.value.message


def test_an_error_the_script_reports_itself_is_passed_on(tmp_path):
    # Arrange: the script ran out of GPU memory and said so in its result.
    said = {"ok": False, "error": "OutOfMemoryError: CUDA out of memory"}
    script = PretendScript(stems=(), result=said, exit_code=1)

    # Act and assert: the reviewer reads the script's own sentence.
    with pytest.raises(MusicSeparationError) as raised:
        separate_a_clip(separator_running(script, tmp_path), tmp_path)
    assert "CUDA out of memory" in raised.value.message, "the script's reason must be passed on"


def test_success_without_every_stem_is_not_believed(tmp_path):
    # Arrange: exit code 0 and "ok", but the effects file is missing. Going
    # on would give a clip without its engines and crowd.
    script = PretendScript(stems=("speech.wav", "music.wav"), result=A_GOOD_RESULT)

    # Act and assert: refused, naming the missing file.
    with pytest.raises(MusicSeparationError) as raised:
        separate_a_clip(separator_running(script, tmp_path), tmp_path)
    assert "effects.wav" in raised.value.message, "the missing stem must be named"


def test_stems_left_by_an_earlier_run_are_never_mistaken_for_this_runs(tmp_path):
    # Arrange: three stems from an earlier try are still in the folder, and
    # this run crashes before writing anything.
    stems_folder = tmp_path / "stems"
    stems_folder.mkdir()
    for name in ALL_STEMS:
        (stems_folder / name).write_bytes(b"audio of ANOTHER clip")
    script = PretendScript(stems=(), result=None, exit_code=1)

    # Act and assert: an error, and the old files are gone.
    with pytest.raises(MusicSeparationError):
        separate_a_clip(separator_running(script, tmp_path), tmp_path)
    assert not (stems_folder / "speech.wav").exists(), "old stems must be deleted before a run"


def test_the_packs_python_does_not_inherit_the_workers_own_python(tmp_path, monkeypatch):
    # Arrange: the worker's process has variables that point Python at the
    # worker's own bundled library, as a frozen program's environment can.
    monkeypatch.setenv("PYTHONHOME", "C:\\Program Files\\BajaWorker\\_internal")
    monkeypatch.setenv("PYTHONPATH", "C:\\Program Files\\BajaWorker\\_internal")
    script = PretendScript(result=A_GOOD_RESULT)

    # Act: separate a clip.
    separate_a_clip(separator_running(script, tmp_path), tmp_path)

    # Assert: the script's environment has neither; the pack's Python then
    # finds its own PyTorch instead of looking inside the worker.
    assert "PYTHONHOME" not in script.environment, "the pack's Python must use its own home"
    assert "PYTHONPATH" not in script.environment, "and its own packages"
    assert "PATH" in script.environment, "the rest of the environment is passed on"


# Each row: (clip seconds, the PC's measured speed, the limit in seconds).
TIME_LIMITS = [
    # The brief's example: 60 s on a PC at 8.5× takes about 7 s; four times
    # that is allowed (28 s), plus 180 s to start Python and load the model.
    pytest.param(60.0, 8.5, 180.0 + 60.0 / 8.5 * 4, id="one-minute-clip-fast-gpu"),
    # A slower card at 2× real time gets proportionally longer.
    pytest.param(60.0, 2.0, 180.0 + 120.0, id="one-minute-clip-slow-gpu"),
    # No measured speed (should not happen for a ready pack): assume real time.
    pytest.param(30.0, None, 180.0 + 120.0, id="speed-unknown"),
]


@pytest.mark.parametrize(("clip_seconds", "speed", "expected_limit"), TIME_LIMITS)
def test_the_time_limit_follows_the_clip_length_and_the_measured_speed(
    clip_seconds, speed, expected_limit
):
    # Arrange: the row's clip and PC. Act: work out the limit.
    limit = separation_time_limit_seconds(clip_seconds, speed)

    # Assert: start-up allowance plus four times the expected work.
    assert limit == pytest.approx(expected_limit), "limit = 180 s + 4 × (clip length ÷ speed)"
