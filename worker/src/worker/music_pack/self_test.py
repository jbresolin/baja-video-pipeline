"""The short separation at the end of an install: does the pack work here, and how fast?

Passing the GPU check only says the card looks right. This runs the real
thing once: 20 seconds of made-up sound (a tone and some noise, generated
by ffmpeg, so no recording ships with the worker) through the real script
on the real GPU. If that works the pack is ready, and how long it took
becomes the PC's measured speed ("8,5× o tempo real"), which later sets
each clip's time limit and is shown on Frota.

The first run on a PC is its slowest (the GPU libraries warm up), so the
measured speed errs on the careful side.
"""

from pathlib import Path

from shared.ffmpeg import COMMON_FFMPEG_ARGS
from worker.leases import CancelToken
from worker.media_tools import MediaToolError, MediaTools
from worker.music_pack.install_steps import SELF_TEST_FAILED, InstallProblem
from worker.music_pack.separation import MusicSeparationError, StemSeparator

SELF_TEST_AUDIO_SECONDS = 20
# Generous: the very first start of PyTorch on a PC can take minutes.
SELF_TEST_TIME_LIMIT_SECONDS = 900.0
SELF_TEST_AUDIO_NAME = "selftest.wav"


def build_self_test_audio_command(audio_path: Path, ffmpeg_binary: str = "ffmpeg") -> list[str]:
    """Command that writes 20 s of 48 kHz stereo test sound: a 330 Hz tone over pink noise."""
    seconds = SELF_TEST_AUDIO_SECONDS
    return [
        ffmpeg_binary, *COMMON_FFMPEG_ARGS,
        "-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=48000:duration={seconds}",
        "-f", "lavfi",
        "-i", f"anoisesrc=color=pink:sample_rate=48000:duration={seconds}:amplitude=0.1",
        "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0[test]",
        "-map", "[test]",
        "-ac", "2",
        "-c:a", "pcm_f32le",
        str(audio_path),
    ]  # fmt: skip


def run_pack_self_test(
    media: MediaTools, separator: StemSeparator, folder: Path, cancel: CancelToken
) -> tuple[float, str | None]:
    """Returns (speed × real time, GPU name); raises InstallProblem with the reason."""
    folder.mkdir(parents=True, exist_ok=True)
    audio = folder / SELF_TEST_AUDIO_NAME
    try:
        command = build_self_test_audio_command(audio, media.ffmpeg_path)
        media.run_ffmpeg(command, cancel, what="music pack self-test audio")
        stems = separator.separate(
            audio,
            folder / "stems",
            time_limit_seconds=SELF_TEST_TIME_LIMIT_SECONDS,
            cancel=cancel,
        )
    except (MediaToolError, MusicSeparationError) as error:
        raise InstallProblem(SELF_TEST_FAILED.format(reason=error.message)) from error
    if stems.speed_x_realtime is None:
        raise InstallProblem(SELF_TEST_FAILED.format(reason="o teste não informou a velocidade"))
    return stems.speed_x_realtime, stems.device_name
