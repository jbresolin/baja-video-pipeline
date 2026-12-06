"""A render's sound with the music turned down or removed (LIVESTACK-87, design §53).

Called by worker.tasks.process when the task says "Música: reduzir" or
"remover". Step by step, all in the task's own temporary folder:

    1. ffmpeg writes the cut's sound as a 48 kHz WAV        (original.wav)
    2. the music pack splits it        (stems/speech.wav, music.wav, effects.wav)
    3. ffmpeg adds the stems back together as chosen, and its loudness is
       measured next to the original's
    4. ffmpeg adds them again with the gain that makes the result as loud
       as the original was                                    (rebuilt.wav)

The render then takes its sound from rebuilt.wav instead of the raw
(shared.ffmpeg.build_final_render_command, `replacement_audio`); the
picture is untouched. Step 4 keeps a clip without its music from being
quieter on the stream than the clips around it.

Every failure raises: a MusicSeparationError from the pack, a
MediaToolError from ffmpeg. There is no fallback to the original sound,
because that would deliver a clip with the music still in it, silently.
"""

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from shared.models import MusicChoice
from shared.music_audio import (
    build_extract_cut_audio_command,
    build_rebuild_command,
    matching_gain_db,
)
from worker.leases import CancelToken
from worker.media_tools import MediaTools
from worker.music_pack.separation import (
    MusicSeparationError,
    StemSeparator,
    separation_time_limit_seconds,
)

logger = logging.getLogger(__name__)

NO_PACK_ON_THIS_PC = (
    "este PC não tem a remoção de música instalada (ou ela foi removida há pouco); "
    "o clipe não foi renderizado para não sair com a música"
)


@dataclass(frozen=True)
class MusicRequest:
    """What the task asks for: "reduce" or "remove", and the reduce level in dB."""

    choice: MusicChoice
    reduce_db: float


def rebuild_clip_audio(
    media: MediaTools,
    separator: StemSeparator | None,
    speed_x_realtime: float | None,
    request: MusicRequest,
    *,
    raw: Path,
    cut_in_s: float,
    cut_out_s: float,
    work_folder: Path,
    cancel: CancelToken,
) -> Path:
    """Returns the WAV the render must use as the clip's sound.

    `work_folder` is made here and belongs to the caller, who deletes it
    after the render (remove_work_folder).
    """
    if separator is None:
        raise MusicSeparationError(NO_PACK_ON_THIS_PC)
    work_folder.mkdir(parents=True, exist_ok=True)
    original = work_folder / "original.wav"
    unmatched = work_folder / "unmatched.wav"
    rebuilt = work_folder / "rebuilt.wav"

    extract = build_extract_cut_audio_command(raw, original, cut_in_s, cut_out_s, media.ffmpeg_path)
    media.run_ffmpeg(extract, cancel, what="music: cut audio")

    time_limit = separation_time_limit_seconds(cut_out_s - cut_in_s, speed_x_realtime)
    stems = separator.separate(
        original, work_folder / "stems", time_limit_seconds=time_limit, cancel=cancel
    )

    def rebuild_command(target: Path, extra_gain_db: float) -> list[str]:
        return build_rebuild_command(
            stems.speech,
            stems.effects,
            stems.music,
            target,
            choice=request.choice,
            reduce_db=request.reduce_db,
            extra_gain_db=extra_gain_db,
            ffmpeg_binary=media.ffmpeg_path,
        )

    media.run_ffmpeg(rebuild_command(unmatched, 0.0), cancel, what="music: rebuild")
    original_loudness = media.measure_integrated_loudness(original)
    unmatched_loudness = media.measure_integrated_loudness(unmatched)
    gain_db = matching_gain_db(original_loudness, unmatched_loudness)
    logger.info(
        "music %s: original %s LUFS, rebuilt %s LUFS, matching gain %+.1f dB",
        request.choice,
        original_loudness,
        unmatched_loudness,
        gain_db,
    )
    media.run_ffmpeg(rebuild_command(rebuilt, gain_db), cancel, what="music: match loudness")
    return rebuilt


def remove_work_folder(work_folder: Path) -> None:
    """Delete the WAVs of one render (hundreds of MB for a long clip), also after a failure."""
    shutil.rmtree(work_folder, ignore_errors=True)
