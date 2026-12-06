"""Run ffprobe and ffmpeg for the tasks, stoppable mid-render.

The command lines come from shared.ffmpeg / shared.media_probe; this module
only runs them. ffmpeg runs as a child process that we poll, so when the
task is cancelled (lease lost, shutdown) the process is terminated within a
fraction of a second instead of finishing a render nobody wants.

Tests replace MediaTools with a fake that writes small files instead.
"""

import logging
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

from shared.ffmpeg import (
    build_clip_preview_command,
    build_final_render_command,
    build_proxy_command,
    build_thumbnail_command,
)
from shared.framing import FramePlan
from shared.layout_engine.rendered import RenderedOverlay
from shared.media_probe import MediaInfo, build_probe_command, parse_probe_output
from shared.music_audio import build_loudness_measure_command, parse_integrated_loudness
from worker.leases import CancelToken

logger = logging.getLogger(__name__)

PROBE_TIMEOUT_SECONDS = 120
# Measuring the loudness of a clip's sound reads a short WAV: seconds at most.
LOUDNESS_TIMEOUT_SECONDS = 300
POLL_INTERVAL_SECONDS = 0.2
# How many of ffmpeg's last stderr lines go into a failure report.
STDERR_TAIL_LINES = 15
# On Windows, do not flash a console window for every ffmpeg run.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


class MediaToolError(Exception):
    """ffprobe/ffmpeg could not handle the input: a real failure of the job.

    `message` is written for the reviewer (it ends up in Job.failure).
    """

    def __init__(self, message: str, exit_code: int | None = None) -> None:
        self.message = message
        self.exit_code = exit_code
        super().__init__(message)


class MediaTools:
    def __init__(self, ffmpeg_path: str, ffprobe_path: str, video_encoder: str) -> None:
        self.ffmpeg_path = ffmpeg_path
        self.ffprobe_path = ffprobe_path
        self.video_encoder = video_encoder

    # --- Probing ---

    def probe(self, media_path: Path) -> MediaInfo:
        args = build_probe_command(media_path, ffprobe_binary=self.ffprobe_path)
        try:
            finished = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=PROBE_TIMEOUT_SECONDS,
                check=False,
                creationflags=_NO_WINDOW,
            )
        except FileNotFoundError as missing:
            raise RuntimeError(f"cannot run ffprobe at '{self.ffprobe_path}'") from missing
        if finished.returncode != 0:
            tail = _last_lines(finished.stderr)
            raise MediaToolError(f"ffprobe cannot read the file: {tail}", finished.returncode)
        info = parse_probe_output(finished.stdout)
        if info.width is None:
            raise MediaToolError("the file has no video stream")
        return info

    # --- Rendering (each builds a shared command and runs it) ---

    def make_thumbnail(
        self, raw: Path, thumbnail: Path, at_seconds: float, cancel: CancelToken
    ) -> None:
        args = build_thumbnail_command(
            raw, thumbnail, at_seconds=at_seconds, ffmpeg_binary=self.ffmpeg_path
        )
        self.run_ffmpeg(args, cancel, what="thumbnail")

    def make_proxy(self, raw: Path, proxy: Path, info: MediaInfo, cancel: CancelToken) -> None:
        args = build_proxy_command(
            raw,
            proxy,
            self.video_encoder,
            ffmpeg_binary=self.ffmpeg_path,
            tone_map_hdr=info.is_hdr,
        )
        self.run_ffmpeg(args, cancel, what="proxy")

    def make_clip_preview(self, clip: Path, preview: Path, cancel: CancelToken) -> None:
        """The 480p preview of a rendered clip (LIVESTACK-52), with the proxy's settings."""
        args = build_clip_preview_command(
            clip, preview, self.video_encoder, ffmpeg_binary=self.ffmpeg_path
        )
        self.run_ffmpeg(args, cancel, what="clip preview")

    def render_final(
        self,
        raw: Path,
        clip: Path,
        *,
        cut_in_s: float,
        cut_out_s: float,
        overlay: RenderedOverlay | None,
        info: MediaInfo,
        cancel: CancelToken,
        frame_plan: FramePlan | None = None,
        keep_audio: bool = True,
        replacement_audio: Path | None = None,
    ) -> None:
        """`overlay`: the clip's overlay as the layout engine rendered it
        (worker.overlay_look); None = nothing drawn on the picture.
        `frame_plan`: turn and fit the picture (LIVESTACK-50); None = as before.
        `keep_audio=False` ("Sem áudio") renders without sound.
        `replacement_audio`: the clip's sound from this WAV instead of the
        raw's (LIVESTACK-87, worker.music_pack.clip_audio)."""
        args = build_final_render_command(
            raw,
            clip,
            cut_in_s,
            cut_out_s,
            self.video_encoder,
            has_audio=info.has_audio and keep_audio,
            ffmpeg_binary=self.ffmpeg_path,
            tone_map_hdr=info.is_hdr,
            frame_plan=frame_plan,
            overlay=overlay,
            replacement_audio=replacement_audio,
        )
        self.run_ffmpeg(args, cancel, what="final render")

    def measure_integrated_loudness(self, audio: Path) -> float | None:
        """The file's loudness in LUFS (EBU R 128, ffmpeg's ebur128); None = too quiet or short.

        Used to bring a clip's rebuilt sound back to the original's
        loudness (LIVESTACK-87, worker.music_pack.audio_rebuild).
        """
        args = build_loudness_measure_command(audio, ffmpeg_binary=self.ffmpeg_path)
        try:
            finished = subprocess.run(
                args,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=LOUDNESS_TIMEOUT_SECONDS,
                check=False,
                creationflags=_NO_WINDOW,
            )
        except FileNotFoundError as missing:
            raise RuntimeError(f"cannot run ffmpeg at '{self.ffmpeg_path}'") from missing
        except subprocess.TimeoutExpired as too_slow:
            raise MediaToolError("ffmpeg loudness measurement timed out") from too_slow
        if finished.returncode != 0:
            tail = _last_lines(finished.stderr)
            raise MediaToolError(
                f"ffmpeg loudness measurement failed with exit code {finished.returncode}:\n{tail}",
                finished.returncode,
            )
        return parse_integrated_loudness(finished.stderr)

    # --- Running ---

    def run_ffmpeg(self, args: list[str], cancel: CancelToken, *, what: str) -> None:
        """Run one ffmpeg command to completion, or stop it when cancelled.

        Raises MediaToolError (with ffmpeg's last stderr lines) on a non-zero
        exit, and TaskCancelledError when the task was cancelled meanwhile.
        """
        logger.info("running ffmpeg (%s): %s", what, subprocess.list2cmdline(args))
        exit_code, stderr_tail = run_cancellable_process(args, cancel)
        if exit_code != 0:
            raise MediaToolError(
                f"ffmpeg {what} failed with exit code {exit_code}:\n{stderr_tail}", exit_code
            )


class ProcessTimedOutError(Exception):
    """The process ran past its time limit and was stopped. Carries its last stderr lines."""

    def __init__(self, time_limit_seconds: float, stderr_tail: str) -> None:
        self.time_limit_seconds = time_limit_seconds
        self.stderr_tail = stderr_tail
        super().__init__(f"stopped after {time_limit_seconds:.0f} s")


def run_cancellable_process(
    args: list[str],
    cancel: CancelToken,
    *,
    time_limit_seconds: float | None = None,
    environment: dict[str, str] | None = None,
    around_start: Callable[[], AbstractContextManager[None]] = nullcontext,
) -> tuple[int, str]:
    """Start `args`, poll until it exits; terminate it if `cancel` fires.

    Returns (exit code, last lines of stderr). stderr goes through a pipe
    read by a background thread into a bounded buffer, so a chatty process
    can never block on a full pipe.

    `time_limit_seconds`: stop the process and raise ProcessTimedOutError
    when it runs longer (the music pack's separation, which must never
    hang a render; ffmpeg runs have no limit). `environment`: the
    process's environment variables instead of ours. `around_start`: a
    context entered only while the process is being created (the music
    pack uses it, worker.music_pack.child_processes).
    """
    try:
        with around_start():
            process = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                creationflags=_NO_WINDOW,
                env=environment,
            )
    except FileNotFoundError as missing:
        raise RuntimeError(f"cannot run '{args[0]}'") from missing

    stderr_lines: deque[str] = deque(maxlen=STDERR_TAIL_LINES)
    reader = _start_stderr_reader(process, stderr_lines)
    started_at = time.monotonic()
    try:
        while process.poll() is None:
            if cancel.reason() is not None:
                _stop_process(process)
                cancel.raise_if_cancelled()
            ran_too_long = (
                time_limit_seconds is not None
                and time.monotonic() - started_at > time_limit_seconds
            )
            if ran_too_long:
                _stop_process(process)
                reader.join(timeout=5)
                raise ProcessTimedOutError(time_limit_seconds, "".join(stderr_lines).strip())
            time.sleep(POLL_INTERVAL_SECONDS)
    finally:
        if process.poll() is None:  # an unexpected error above: never leave it running
            _stop_process(process)
        reader.join(timeout=5)
    return process.returncode, "".join(stderr_lines).strip()


def _start_stderr_reader(process: subprocess.Popen, sink: deque[str]) -> threading.Thread:
    def read_all() -> None:
        for line in process.stderr:
            sink.append(line)

    reader = threading.Thread(target=read_all, name="ffmpeg-stderr", daemon=True)
    reader.start()
    return reader


def _stop_process(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _last_lines(text: str) -> str:
    return "\n".join(text.strip().splitlines()[-STDERR_TAIL_LINES:])
