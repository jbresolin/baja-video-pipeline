"""The "Música" part of a render: when to rebuild the clip's sound, and with what.

Split out of process.py (LIVESTACK-87). process.py asks one question
before it renders: `rebuilt_audio_or_none(...)`. The answer is a WAV to
use as the clip's sound, or None to use the raw's sound as always. The
work itself is in worker.music_pack.clip_audio.
"""

from pathlib import Path

from shared.media_probe import MediaInfo
from shared.models import MusicChoice, ProcessTask
from worker.leases import CancelToken
from worker.music_pack.clip_audio import MusicRequest, rebuild_clip_audio
from worker.tasks.environment import TaskEnvironment


def music_request_for(task: ProcessTask, info: MediaInfo) -> MusicRequest | None:
    """What to do with the clip's music, or None to leave the sound as recorded.

    None for "manter", and whenever the clip has no sound to separate:
    "Sem áudio" wins, and so does a raw without an audio stream (the
    orchestrator already sends "keep" then; this is the same rule again
    in case an older orchestrator does not).
    """
    clip_has_sound = info.has_audio and not task.no_audio
    if task.music == MusicChoice.KEEP or not clip_has_sound:
        return None
    return MusicRequest(choice=task.music, reduce_db=task.music_reduce_db)


def rebuilt_audio_or_none(
    env: TaskEnvironment,
    task: ProcessTask,
    info: MediaInfo,
    raw_path: Path,
    work_folder: Path,
    cancel: CancelToken,
) -> Path | None:
    """The clip's sound without (or with less of) its music; None = leave the sound alone.

    Raises MusicSeparationError when this PC cannot do it (the pack is not
    ready, the separation failed or took too long): the task then fails
    and goes to another PC, rather than delivering a clip with the music in.
    """
    request = music_request_for(task, info)
    if request is None:
        return None
    pack = env.music_pack
    pack_is_ready = pack is not None and bool(pack.render_features())
    return rebuild_clip_audio(
        env.media,
        pack.separator() if pack_is_ready else None,
        pack.status().speed_x_realtime if pack_is_ready else None,
        request,
        raw=raw_path,
        cut_in_s=task.cut_in_s,
        cut_out_s=task.cut_out_s,
        work_folder=work_folder,
        cancel=cancel,
    )
