"""A clip that no longer matches the review, in words (LIVESTACK-43).

The orchestrator sends `clip_inputs` on a job and on each clips-page
entry: what the newest clip was rendered from, what a render would use
now, and which inputs differ. This module turns that into the sentences
the job page's warning banner and the clips page's "desatualizado" detail
show, one per differing input, e.g.

    O clipe no ar usa corte 0:03–0:12; a revisão agora diz 0:05–0:12.

Plain functions over the API models, so they are tested without a server.
"""

from dataclasses import dataclass

from review_ui.catalog import text
from review_ui.formatting import format_duration, format_timecode
from review_ui.music_removal_view import music_change_sentence
from shared.models import (
    ClipInputsComparison,
    Framing,
    JobState,
    NameStyle,
    RenderAbort,
    RenderClock,
    RenderInputField,
    RenderInputs,
    RenderSpeed,
)
from shared.pass_clock import clock_text, with_unit

# While the job waits for (or is in) its new rendering, the version on air
# stays until the new one arrives: the banner says a new one is coming
# instead of asking for a reprocess.
NEW_VERSION_COMING_STATES = frozenset({JobState.READY, JobState.CLAIMED})


@dataclass(frozen=True)
class OutdatedClip:
    """What the warning says: which version, every difference, what to do."""

    version: int
    differences: list[str]
    # The closing sentence: reprocess to fix it, or a new version is on its way.
    next_step: str


def _cut_text(cut_in: float | None, cut_out: float | None, precise: bool) -> str:
    """ "0:03–0:12", or with milliseconds ("0:03,250–0:12,000") when a cut needs them."""
    show = format_timecode if precise else format_duration
    return f"{show(cut_in)}–{show(cut_out)}"


def _needs_milliseconds(*values: float | None) -> bool:
    return any(value is not None and abs(value - round(value)) > 0.0005 for value in values)


def _value(value: object) -> str:
    return text("outdated.no_value") if value is None or value == "" else str(value)


def _style_note(field: RenderInputField, clip: RenderInputs, now: RenderInputs) -> str:
    """ " (agora: nome completo nas Configurações)" when the Settings' choice changed."""
    if field == RenderInputField.TEAM_NAME:
        before, after = clip.team_name_style, now.team_name_style
    else:
        before, after = clip.school_name_style, now.school_name_style
    if after is None or before == after:
        return ""
    kind = "team" if field == RenderInputField.TEAM_NAME else "school"
    style = "full" if after == NameStyle.FULL else "short"
    return text("outdated.style_changed", style=text(f"outdated.style.{kind}.{style}"))


def _framing_text(inputs: RenderInputs) -> str:
    """ "desfocado", "cortar, faixa a 30%", or "nenhum (16:9)" when no framing showed."""
    if inputs.framing is None:
        return text("outdated.framing.none")
    if inputs.framing == Framing.CROP:
        position = 0.5 if inputs.crop_position is None else inputs.crop_position
        return text("outdated.framing.crop", percent=round(position * 100))
    return text(f"outdated.framing.{inputs.framing.value}")


def _pass_result_sentence(clip: str | None, now: str | None) -> str:
    """The official result line changed (LIVESTACK-47): published, corrected, or no longer shown.

    "Not shown now" covers both the reviewer's toggle turned off and the
    prova taken out of the configuration: the render would draw no line.
    """
    if clip is None:
        return text("outdated.pass_result.published", now=_value(now))
    if now is None:
        return text("outdated.pass_result.removed", clip=clip)
    return text("outdated.pass_result.changed", clip=clip, now=now)


def _clock_text(clock: RenderClock) -> str:
    """ "largada em 0:12,345, parando em 66,0 s" """
    return text(
        "outdated.clock.describe",
        largada=format_timecode(clock.largada_s),
        official=with_unit(clock_text(clock.official_units, clock.decimals), clock.unit),
    )


def _clock_sentence(clip: RenderClock | None, now: RenderClock | None) -> str:
    """The running clock changed (LIVESTACK-48): it would appear, change, or go away.

    "Appear" covers the official time arriving after the render and the
    largada marked since; "go away" the toggle turned off, the mark
    removed, or the prova's clock taken out of the configuration.
    """
    if clip is None:
        return text("outdated.clock.published", now=_clock_text(now))
    if now is None:
        return text("outdated.clock.removed", clip=_clock_text(clip))
    return text("outdated.clock.changed", clip=_clock_text(clip), now=_clock_text(now))


def _speed_text(speed: RenderSpeed) -> str:
    """ "37,2 km/h a partir de 0:04,000" """
    return text(
        "outdated.speed.describe",
        # A speed's unit is "" when it has none (never None, unlike an old clock's).
        speed=with_unit(speed.text, speed.unit),
        mark=format_timecode(speed.speed_mark_s),
    )


def _speed_sentence(clip: RenderSpeed | None, now: RenderSpeed | None) -> str:
    """The top speed under the clock changed (LIVESTACK-67): it would appear, change, or go.

    "Appear" covers the speed published after the render and the mark set
    since; "go away" the mark removed, or the clock (and so the speed) gone;
    "moved" the same value from another moment (the mark, or the cut-out
    of a prova that shows it N s before the end).
    """
    if clip is None:
        return text("outdated.speed.published", now=_speed_text(now))
    if now is None:
        return text("outdated.speed.removed", clip=_speed_text(clip))
    if (clip.text, clip.unit) == (now.text, now.unit):
        # Same value, another moment: the mark moved, or, for a prova that
        # shows it N s before the end (LIVESTACK-68), the cut-out did.
        return text(
            "outdated.speed.moved",
            speed=with_unit(now.text, now.unit),
            clip=format_timecode(clip.speed_mark_s),
            now=format_timecode(now.speed_mark_s),
        )
    return text("outdated.speed.changed", clip=_speed_text(clip), now=_speed_text(now))


def _abort_text(abort: RenderAbort) -> str:
    """ "“NÃO CONCLUIU” a partir de 0:41,250" """
    return text("outdated.abort.describe", text=abort.text, mark=format_timecode(abort.mark_s))


def _abort_sentence(clip: RenderAbort | None, now: RenderAbort | None) -> str:
    """The abort text of a run not completed changed (LIVESTACK-91): added, gone, or moved.

    "Added": "Não concluiu" ticked and marked since the clip was made; "gone":
    unticked, or the prova's configuration removed; "changed": the mark
    moved or the prova's text was edited in Settings.
    """
    if clip is None:
        return text("outdated.abort.added", now=_abort_text(now))
    if now is None:
        return text("outdated.abort.removed", clip=_abort_text(clip))
    return text("outdated.abort.changed", clip=_abort_text(clip), now=_abort_text(now))


def _result_moment(inputs: RenderInputs) -> str:
    """ "a partir de 0:06,200", or "no clipe todo" when the line is on from the first frame."""
    shown_from = inputs.result_shown_from()
    if shown_from is None:
        return text("outdated.result_start.whole_clip")
    return text("outdated.result_start.from", time=format_timecode(shown_from))


def _result_start_sentence(clip: RenderInputs, now: RenderInputs) -> str:
    """The same result line comes in at another moment (LIVESTACK-75).

    The mark moved or was removed, the cut-out moved in the "N s before the
    end" mode, or the prova's mode changed. Listed only while both clips
    draw a line (a line published or gone is the result line's sentence).
    """
    return text(
        "outdated.result_start.moved",
        text=now.pass_result_text or "",
        clip=_result_moment(clip),
        now=_result_moment(now),
    )


# A general video's inputs (LIVESTACK-74): the box, title, second line, "Sem tarja".
GENERAL_VIDEO_FIELDS = (
    RenderInputField.GENERAL_VIDEO,
    RenderInputField.GENERAL_TITLE,
    RenderInputField.GENERAL_SECOND_LINE,
    RenderInputField.NO_LOWER_THIRD,
)


def _quoted(value: str | None) -> str:
    """ "“Entrevista”", or "nenhum" when there is no text."""
    return text("outdated.no_value") if not value else text("outdated.quoted", value=value)


def _general_video_sentence(field: RenderInputField, clip: RenderInputs, now: RenderInputs) -> str:
    """A general video's lower third changed (LIVESTACK-74)."""
    if field == RenderInputField.GENERAL_VIDEO:
        return text(
            "outdated.general_video.general_now"
            if now.general_video
            else "outdated.general_video.car_now"
        )
    if field == RenderInputField.NO_LOWER_THIRD:
        return text(
            "outdated.no_lower_third.removed_now"
            if now.no_lower_third
            else "outdated.no_lower_third.added_now"
        )
    # The title or the second line, quoted as typed.
    return text(
        f"outdated.{field.value}",
        clip=_quoted(getattr(clip, field.value)),
        now=_quoted(getattr(now, field.value)),
    )


def difference_sentence(field: RenderInputField, clip: RenderInputs, now: RenderInputs) -> str:
    """One sentence for one differing input."""
    if field == RenderInputField.CUT:
        precise = _needs_milliseconds(clip.cut_in_s, clip.cut_out_s, now.cut_in_s, now.cut_out_s)
        return text(
            "outdated.cut",
            clip=_cut_text(clip.cut_in_s, clip.cut_out_s, precise),
            now=_cut_text(now.cut_in_s, now.cut_out_s, precise),
        )
    if field == RenderInputField.SHOW_PASS:
        return text(
            "outdated.show_pass.hidden_now" if clip.show_pass else "outdated.show_pass.shown_now"
        )
    if field == RenderInputField.RAW:
        return text("outdated.raw")
    if field == RenderInputField.ROTATION:
        return text(
            "outdated.rotation",
            clip=text(f"render.rotation.{clip.rotation or 0}"),
            now=text(f"render.rotation.{now.rotation or 0}"),
        )
    if field == RenderInputField.FRAMING:
        return text("outdated.framing", clip=_framing_text(clip), now=_framing_text(now))
    if field == RenderInputField.AUDIO:
        return text("outdated.audio.dropped_now" if now.no_audio else "outdated.audio.kept_now")
    if field == RenderInputField.MUSIC:
        return music_change_sentence(clip, now)
    if field == RenderInputField.PASS_RESULT:
        return _pass_result_sentence(clip.pass_result_text, now.pass_result_text)
    if field == RenderInputField.RESULT_START:
        return _result_start_sentence(clip, now)
    if field == RenderInputField.CLOCK:
        return _clock_sentence(clip.pass_clock, now.pass_clock)
    if field == RenderInputField.SPEED:
        return _speed_sentence(clip.pass_speed, now.pass_speed)
    if field == RenderInputField.ABORT:
        return _abort_sentence(clip.pass_abort, now.pass_abort)
    if field in GENERAL_VIDEO_FIELDS:
        return _general_video_sentence(field, clip, now)
    if field in (RenderInputField.TEAM_NAME, RenderInputField.SCHOOL_NAME):
        attribute = (
            "overlay_team_name" if field == RenderInputField.TEAM_NAME else "overlay_school_name"
        )
        return text(
            f"outdated.{field.value}",
            clip=_value(getattr(clip, attribute)),
            now=_value(getattr(now, attribute)),
            why=_style_note(field, clip, now),
        )
    # prova, car_number, passagem: the same field on both sides.
    return text(
        f"outdated.{field.value}",
        clip=_value(getattr(clip, field.value)),
        now=_value(getattr(now, field.value)),
    )


def outdated_clip(
    comparison: ClipInputsComparison | None, state: JobState | None = None
) -> OutdatedClip | None:
    """The banner's content, or None when the clip matches (or nothing is known)."""
    if comparison is None or not comparison.changed:
        return None
    differences = [
        difference_sentence(field, comparison.clip, comparison.now) for field in comparison.changed
    ]
    if state in NEW_VERSION_COMING_STATES:
        next_step = text("outdated.new_version_coming", version=comparison.version + 1)
    else:
        next_step = text("outdated.reprocess_to_fix", version=comparison.version + 1)
    return OutdatedClip(comparison.version, differences, next_step)
