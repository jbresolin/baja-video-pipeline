"""ffmpeg commands and maths for rebuilding a clip's sound without its music (LIVESTACK-87).

"Música: reduzir / remover" (design §52). A worker with the music pack
splits the cut's sound into three files ("stems"): speech, music and
effects (engines, crowd). This module says how the clip's sound is put
back together from them:

    remover:  speech + effects
    reduzir:  speech + effects + the music turned down (-18 dB by default)

and how the result is brought back to the loudness the original had, so a
clip without its music is not quieter on the stream than its neighbours.

Like shared.ffmpeg, the builders only return argument lists; running them
is the worker's job (worker.music_pack.clip_audio). The numbers are plain
functions so the tests can check them without any audio.
"""

import re
from pathlib import Path

from shared.ffmpeg import COMMON_FFMPEG_ARGS
from shared.models import MusicChoice

# The model was trained on 48 kHz audio, and the clip's sound is 48 kHz too.
STEM_SAMPLE_RATE_HZ = 48000
# 32-bit float WAV between the steps: no clipping and no rounding however
# the stems are scaled before the final encode.
WORKING_AUDIO_CODEC = "pcm_f32le"

# The rebuilt sound is never turned up by more than this to match the
# original. A clip that was almost only music has almost nothing left when
# the music goes; turning the leftovers up by 30 dB would put the model's
# faint mistakes on air at full volume.
MAX_MATCHING_GAIN_DB = 12.0
# It is never turned down by more than this either (the rebuilt sound
# cannot really be louder than the original; this only absorbs measuring noise).
MIN_MATCHING_GAIN_DB = -3.0

# ffmpeg's ebur128 filter ends its report with "    I:         -23.0 LUFS".
_INTEGRATED_LOUDNESS_PATTERN = re.compile(r"^\s*I:\s*(-?\d+(?:\.\d+)?) LUFS\s*$", re.MULTILINE)
# ebur128 reports this floor for silence or audio too short to measure.
_NOTHING_MEASURABLE_LUFS = -69.0


def music_gain_db(choice: MusicChoice, reduce_db: float) -> float | None:
    """How loud the music stem is in the rebuilt sound; None = left out entirely.

    Only "reduzir" keeps the music, turned down by the Settings' level.
    "Manter" never gets here: a clip that keeps its music is not separated.
    """
    if choice == MusicChoice.REDUCE:
        return reduce_db
    if choice == MusicChoice.REMOVE:
        return None
    raise ValueError("a clip that keeps its music is not rebuilt from stems")


def matching_gain_db(original_lufs: float | None, rebuilt_lufs: float | None) -> float:
    """Decibels to add to the rebuilt sound so it is as loud as the original.

    0 when either could not be measured (silence, or a clip shorter than
    the meter needs): there is nothing sensible to match. Otherwise the
    difference, kept between MIN_ and MAX_MATCHING_GAIN_DB.
    """
    if original_lufs is None or rebuilt_lufs is None:
        return 0.0
    wanted = original_lufs - rebuilt_lufs
    return max(MIN_MATCHING_GAIN_DB, min(MAX_MATCHING_GAIN_DB, wanted))


def build_extract_cut_audio_command(
    raw_path: Path,
    audio_path: Path,
    cut_in_s: float,
    cut_out_s: float,
    ffmpeg_binary: str = "ffmpeg",
) -> list[str]:
    """Command that writes the cut's sound as a 48 kHz stereo WAV (what the model takes)."""
    if cut_out_s <= cut_in_s:
        raise ValueError("cut_out_s must be greater than cut_in_s")
    return [
        ffmpeg_binary, *COMMON_FFMPEG_ARGS,
        "-ss", f"{cut_in_s:.3f}",
        "-i", str(raw_path),
        "-t", f"{cut_out_s - cut_in_s:.3f}",
        "-vn",
        "-map", "0:a:0",
        "-ac", "2",
        "-ar", str(STEM_SAMPLE_RATE_HZ),
        "-c:a", WORKING_AUDIO_CODEC,
        str(audio_path),
    ]  # fmt: skip


def build_rebuild_command(
    speech_path: Path,
    effects_path: Path,
    music_path: Path,
    rebuilt_path: Path,
    *,
    choice: MusicChoice,
    reduce_db: float,
    extra_gain_db: float = 0.0,
    ffmpeg_binary: str = "ffmpeg",
) -> list[str]:
    """Command that adds the stems back together as chosen.

    `extra_gain_db` is applied to the whole sum (the loudness match).
    amix would by default turn every input down to make room;
    `normalize=0` adds them as they are, which is what the stems were:
    parts of one sound.
    """
    music_db = music_gain_db(choice, reduce_db)
    inputs = ["-i", str(speech_path), "-i", str(effects_path)]
    if music_db is None:
        graph = "[0:a][1:a]amix=inputs=2:normalize=0"
    else:
        inputs += ["-i", str(music_path)]
        graph = f"[2:a]volume={music_db:.2f}dB[music];[0:a][1:a][music]amix=inputs=3:normalize=0"
    graph += f",volume={extra_gain_db:.2f}dB[rebuilt]"
    return [
        ffmpeg_binary, *COMMON_FFMPEG_ARGS,
        *inputs,
        "-filter_complex", graph,
        "-map", "[rebuilt]",
        "-ar", str(STEM_SAMPLE_RATE_HZ),
        "-c:a", WORKING_AUDIO_CODEC,
        str(rebuilt_path),
    ]  # fmt: skip


def build_loudness_measure_command(audio_path: Path, ffmpeg_binary: str = "ffmpeg") -> list[str]:
    """Command whose stderr ends with the file's EBU R 128 loudness report."""
    return [
        ffmpeg_binary, "-hide_banner", "-nostdin", "-nostats",
        "-i", str(audio_path),
        "-af", "ebur128=framelog=quiet",
        "-f", "null", "-",
    ]  # fmt: skip


def parse_integrated_loudness(ffmpeg_stderr: str) -> float | None:
    """The "I:" value (LUFS) from ebur128's final report; None = nothing measurable.

    The last match is the summary (earlier ones would be per-frame lines,
    which `framelog=quiet` already hides).
    """
    found = _INTEGRATED_LOUDNESS_PATTERN.findall(ffmpeg_stderr)
    if not found:
        return None
    loudness = float(found[-1])
    return None if loudness <= _NOTHING_MEASURABLE_LUFS else loudness
