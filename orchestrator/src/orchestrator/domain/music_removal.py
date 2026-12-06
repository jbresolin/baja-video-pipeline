""" "Música: manter / reduzir / remover" as a render sees it (LIVESTACK-87, design §52).

The reviewer's choice is saved on the job (jobs.music). What a render does
with it depends on two more things, decided here in one place so the
task, the required render features and the recorded render inputs can
never disagree:

  * "Sem áudio" wins: a clip without sound has nothing to separate;
  * a raw without sound has nothing to separate either.

In both cases the render behaves as "keep" and needs no music pack.
"""

import sqlite3

from orchestrator.repositories import app_settings as settings_repo
from shared.models import DEFAULT_MUSIC_REDUCE_DB, MusicChoice

# Job.waiting_reason when holders are online and could render the job, but
# none has the optional music pack installed. The review UI says it in
# pt-BR and offers to process without removing the music.
NO_HOLDER_HAS_MUSIC_PACK = (
    "waiting for a holder of the raw that has the music removal pack installed"
    " (Frota: 'Instalar remoção de música' on a PC with an NVIDIA GPU)"
)


def music_for_render(job_row: sqlite3.Row) -> MusicChoice:
    """What a render of this job does with the music, after "Sem áudio" and a silent raw."""
    silent_clip = bool(job_row["no_audio"]) or job_row["has_audio"] == 0
    if silent_clip:
        return MusicChoice.KEEP
    return MusicChoice(job_row["music"])


def needs_music_pack(job_row: sqlite3.Row) -> bool:
    """True when a render of this job must go to a worker with the music pack."""
    return music_for_render(job_row) != MusicChoice.KEEP


def music_inputs(music: MusicChoice | None, reduce_db: float | None) -> dict:
    """The choice as RenderInputs fields: the reduce level only for "reduce".

    None for `music` (inputs from before this feature, or a worker that
    reported nothing) reads as "keep": that is what was rendered.
    """
    choice = music or MusicChoice.KEEP
    return {
        "music": choice,
        "music_reduce_db": reduce_db if choice == MusicChoice.REDUCE else None,
    }


def music_reduce_db(connection: sqlite3.Connection) -> float:
    """Settings "Reduzir" level in decibels as stored; -18 before the first save."""
    stored = settings_repo.load_settings_values(connection)
    return float(stored.get("music_reduce_db", DEFAULT_MUSIC_REDUCE_DB))
