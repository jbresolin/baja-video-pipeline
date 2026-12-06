"""Shaping "Música" and the workers' music pack for the pages (LIVESTACK-87).

Plain functions from the orchestrator's data to the words and small
structures the templates show:

  * the job page's "Música de fundo" choices (music_box);
  * the banner that offers to process without removing the music, while a
    job waits for a PC with the music pack (music_wait_note);
  * the "ouvir original / ouvir resultado" switch of "Ver clipe" (listen_switch);
  * the sentence for a clip whose music no longer matches the review
    (music_change_sentence);
  * each PC's pack on Frota and Admin → Workers (music_pack_line).
"""

from dataclasses import dataclass

from review_ui.catalog import has_text, text
from review_ui.formatting import short_number
from shared.models import (
    Job,
    JobState,
    MusicChoice,
    MusicPackAction,
    MusicPackState,
    RenderInputs,
    Worker,
    WorkerRole,
)
from shared.music_pack_notice import INSTALL_SCREEN_ATTRIBUTION

# Job.waiting_reason while holders are online but none has the music pack
# (the orchestrator's domain/music_removal.py; a test keeps the two equal).
NO_HOLDER_HAS_MUSIC_PACK_REASON = (
    "waiting for a holder of the raw that has the music removal pack installed"
    " (Frota: 'Instalar remoção de música' on a PC with an NVIDIA GPU)"
)
DEFAULT_REDUCE_DB = -18.0


def _level_text(reduce_db: float | None) -> str:
    """ "18" for -18.0: the pages say "reduzida em 18 dB"."""
    level = abs(DEFAULT_REDUCE_DB if reduce_db is None else reduce_db)
    return short_number(level)


@dataclass(frozen=True)
class MusicBox:
    """The "Música de fundo" radio buttons of the job page."""

    # (value, label, checked) for keep, reduce and remove, in that order.
    choices: list[tuple[str, str, bool]]


def music_box(job: Job) -> MusicBox:
    return MusicBox(
        choices=[
            (choice.value, text(f"render.music.{choice.value}"), job.music == choice)
            for choice in MusicChoice
        ]
    )


@dataclass(frozen=True)
class MusicWaitNote:
    """The banner offering to go on without removing the music."""

    offer: str


def music_wait_note(job: Job) -> MusicWaitNote | None:
    """The banner, only while a ready job waits for a PC with the music pack."""
    waits_for_the_pack = job.waiting_reason == NO_HOLDER_HAS_MUSIC_PACK_REASON
    if job.state != JobState.READY or not waits_for_the_pack:
        return None
    return MusicWaitNote(offer=text("music_wait.offer"))


@dataclass(frozen=True)
class ListenSwitch:
    """ "Ouvir: resultado / original" under the clip preview.

    The original sound is the review proxy's (the raw as received), played
    from the clip's cut-in while the preview's own sound is muted
    (static/js/clip_listen.js).
    """

    original_audio_url: str
    cut_in_s: float


def listen_switch(job: Job) -> ListenSwitch | None:
    """The switch, when the newest clip had its music reduced or removed and both can be played."""
    clip = job.clip_inputs.clip if job.clip_inputs is not None else None
    if clip is None or clip.music in (None, MusicChoice.KEEP):
        return None
    preview_is_playable = job.clip_preview is not None and bool(job.clip_preview.url)
    if not preview_is_playable or not job.proxy_available or clip.cut_in_s is None:
        return None
    proxy_url = job.proxy_url or f"/proxies/{job.id}.mp4"
    return ListenSwitch(original_audio_url=proxy_url, cut_in_s=clip.cut_in_s)


def _music_words(inputs: RenderInputs) -> str:
    choice = inputs.music or MusicChoice.KEEP
    if choice == MusicChoice.REDUCE:
        return text("outdated.music.reduce", level=_level_text(inputs.music_reduce_db))
    return text(f"outdated.music.{choice.value}")


def music_change_sentence(clip: RenderInputs, now: RenderInputs) -> str:
    """ "O clipe no ar está com a música “mantida”; a revisão agora diz “removida”." """
    return text("outdated.music", clip=_music_words(clip), now=_music_words(now))


@dataclass(frozen=True)
class MusicPackLine:
    """One PC's music pack for Frota and Admin → Workers."""

    # "instalada", "instalando", ... always present for a PC that can render.
    state_text: str
    # Up to two more short lines: the step, the speed, the problem, a waiting request.
    details: list[str]
    # Which buttons Admin → Workers offers for it.
    can_install: bool
    can_repair: bool
    can_remove: bool


def _step_text(step: str, percent: float | None) -> str:
    step_key = f"music_pack.step.{step}"
    step_words = text(step_key) if has_text(step_key) else step
    if percent is None:
        return text("music_pack.step", step=step_words)
    return text("music_pack.step.percent", step=step_words, percent=round(percent))


def music_pack_line(worker: Worker) -> MusicPackLine | None:
    """None for a studio (it renders nothing, so it never has a pack)."""
    if worker.role == WorkerRole.STUDIO:
        return None
    pack = worker.music_pack
    if pack is None:
        # A worker from before the pack: nothing to install until it is updated.
        return MusicPackLine(text("music_pack.old_worker"), [], False, False, False)
    state_key = f"music_pack.state.{pack.state}"
    state_text = (
        text(state_key)
        if has_text(state_key)
        else text("music_pack.state.unknown", state=pack.state)
    )
    details = []
    if pack.state == MusicPackState.INSTALLING and pack.step:
        details.append(_step_text(pack.step, pack.percent))
    if pack.state == MusicPackState.READY and pack.speed_x_realtime:
        speed = short_number(round(pack.speed_x_realtime, 1))
        if pack.gpu_name:
            details.append(text("music_pack.speed", speed=speed, gpu=pack.gpu_name))
        else:
            details.append(text("music_pack.speed.no_gpu_name", speed=speed))
    if pack.problem:
        details.append(pack.problem)
    if pack.pending_action in (MusicPackAction.INSTALL, MusicPackAction.REMOVE):
        details.append(text(f"music_pack.pending.{pack.pending_action}"))
    return MusicPackLine(
        state_text=state_text,
        details=details,
        can_install=pack.state == MusicPackState.ABSENT,
        can_repair=pack.state == MusicPackState.FAILED,
        can_remove=pack.state in (MusicPackState.READY, MusicPackState.FAILED),
    )


def install_screen_credits() -> list[str]:
    """The attribution paragraphs shown wherever the pack can be installed."""
    return list(INSTALL_SCREEN_ATTRIBUTION)
