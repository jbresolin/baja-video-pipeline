"""Which render inputs differ between a clip and the review now (LIVESTACK-43).

render_inputs.py records what each clip version was rendered from and
what a render would use now; changed_inputs() lists every input that
would make a new render look different. Split out of render_inputs.py
when the general video's inputs (LIVESTACK-74) made that file too long;
nothing else changed.
"""

from shared.models import (
    Framing,
    MusicChoice,
    RenderAbort,
    RenderClock,
    RenderInputField,
    RenderInputs,
    RenderSpeed,
)

# Cuts are floats typed in a form; anything closer than half a millisecond
# is the same cut (a frame is 33 ms).
SAME_CUT_TOLERANCE_S = 0.0005
# The crop band's place comes from a slider; half a percent is the same place.
SAME_CROP_TOLERANCE = 0.005
# Two "Reduzir" levels closer than this sound the same (a tenth of a decibel).
SAME_REDUCE_LEVEL_DB = 0.1


def _same_cut(first: float | None, second: float | None) -> bool:
    if first is None or second is None:
        return first is second
    return abs(first - second) <= SAME_CUT_TOLERANCE_S


def changed_inputs(clip: RenderInputs, now: RenderInputs) -> list[RenderInputField]:
    """Every input that would make a new render look different, in a fixed order.

    The name choices themselves are not compared, only the names they give:
    switching "short" to "full" for a team whose two names are equal
    changes nothing on screen, so the clip is not out of date.
    """
    changed = []
    same_cut = _same_cut(clip.cut_in_s, now.cut_in_s) and _same_cut(clip.cut_out_s, now.cut_out_s)
    if not same_cut:
        changed.append(RenderInputField.CUT)
    plain_fields = [
        (RenderInputField.PROVA, clip.prova, now.prova),
        (RenderInputField.CAR_NUMBER, clip.car_number, now.car_number),
        (RenderInputField.PASSAGEM, clip.passagem, now.passagem),
        (RenderInputField.SHOW_PASS, clip.show_pass, now.show_pass),
        (RenderInputField.TEAM_NAME, clip.overlay_team_name, now.overlay_team_name),
        (RenderInputField.SCHOOL_NAME, clip.overlay_school_name, now.overlay_school_name),
        (RenderInputField.RAW, clip.raw_sha256, now.raw_sha256),
    ]
    for field, clip_value, now_value in plain_fields:
        if clip_value != now_value:
            changed.append(field)
    # Render options (LIVESTACK-50). Inputs recorded before them have
    # rotation and no_audio None: what was rendered then, 0 and False.
    if (clip.rotation or 0) != (now.rotation or 0):
        changed.append(RenderInputField.ROTATION)
    if not _same_framing(clip, now):
        changed.append(RenderInputField.FRAMING)
    if bool(clip.no_audio) != bool(now.no_audio):
        changed.append(RenderInputField.AUDIO)
    # The result line (LIVESTACK-47); None on both sides = no pill either way.
    if clip.pass_result_text != now.pass_result_text:
        changed.append(RenderInputField.PASS_RESULT)
    # Where it starts (LIVESTACK-75), when both clips draw a line.
    if not _same_result_start(clip, now):
        changed.append(RenderInputField.RESULT_START)
    # The running clock (LIVESTACK-48); None on both sides = no clock either way.
    if not _same_clock(clip.pass_clock, now.pass_clock):
        changed.append(RenderInputField.CLOCK)
    # The top speed under it (LIVESTACK-67); None on both sides = no speed pill.
    if not _same_speed(clip.pass_speed, now.pass_speed):
        changed.append(RenderInputField.SPEED)
    # The abort text of a run not completed (LIVESTACK-91); None on both
    # sides = a run like any other either way.
    if not _same_abort(clip.pass_abort, now.pass_abort):
        changed.append(RenderInputField.ABORT)
    changed.extend(_changed_general_inputs(clip, now))
    if not _same_music(clip, now):
        changed.append(RenderInputField.MUSIC)
    return changed


def _same_music(clip: RenderInputs, now: RenderInputs) -> bool:
    """Same "Música" choice, and for "reduzir" (nearly) the same level (LIVESTACK-87).

    Inputs recorded before the feature have None: what was rendered then
    kept the music. The level only counts when both sides reduce; a
    tenth of a decibel apart is the same to any ear.
    """
    clip_choice = clip.music or MusicChoice.KEEP
    now_choice = now.music or MusicChoice.KEEP
    if clip_choice != now_choice:
        return False
    if now_choice != MusicChoice.REDUCE:
        return True
    if clip.music_reduce_db is None or now.music_reduce_db is None:
        return clip.music_reduce_db is now.music_reduce_db
    return abs(clip.music_reduce_db - now.music_reduce_db) <= SAME_REDUCE_LEVEL_DB


def _changed_general_inputs(clip: RenderInputs, now: RenderInputs) -> list[RenderInputField]:
    """The general video's inputs that differ (LIVESTACK-74), in a fixed order.

    * The box itself ticked or unticked: the whole lower third changes
      (a car's or a title's), so that one input says it all.
    * Otherwise, for a general video: the title and the second line as
      typed, then "Sem tarja". With "Sem tarja" on both sides nothing is
      drawn either way, so a title typed meanwhile changes nothing on air.

    Inputs recorded before LIVESTACK-74 have None for all four: what was
    rendered then was a car's clip with a lower third (False, no texts).
    """
    if bool(clip.general_video) != bool(now.general_video):
        return [RenderInputField.GENERAL_VIDEO]
    if not now.general_video:
        return []
    changed = []
    nothing_drawn_either_way = bool(clip.no_lower_third) and bool(now.no_lower_third)
    if not nothing_drawn_either_way:
        if clip.general_title != now.general_title:
            changed.append(RenderInputField.GENERAL_TITLE)
        if clip.general_second_line != now.general_second_line:
            changed.append(RenderInputField.GENERAL_SECOND_LINE)
    if bool(clip.no_lower_third) != bool(now.no_lower_third):
        changed.append(RenderInputField.NO_LOWER_THIRD)
    return changed


def _same_abort(clip: RenderAbort | None, now: RenderAbort | None) -> bool:
    """The same abort text from (nearly) the same moment, or none on both sides.

    The text is compared exactly: "NÃO CONCLUIU" and "Não concluiu" are
    drawn differently, since the text keeps its case (LIVESTACK-91).
    """
    if clip is None or now is None:
        return clip is now
    return clip.text == now.text and _same_cut(clip.mark_s, now.mark_s)


def _same_result_start(clip: RenderInputs, now: RenderInputs) -> bool:
    """The result line starts at (nearly) the same moment, or one side draws no line.

    A line published, changed or removed is PASS_RESULT's sentence; this
    one is only about *when* it comes in (RenderInputs.result_shown_from:
    a start at the cut-in is the whole clip). A start within half a
    millisecond is the same, like a mark: a "3 s before the end" start
    that lands where an old mark was changes nothing on screen.
    """
    if clip.pass_result_text is None or now.pass_result_text is None:
        return True
    return _same_cut(clip.result_shown_from(), now.result_shown_from())


def _same_clock(clip: RenderClock | None, now: RenderClock | None) -> bool:
    """Same official time, decimals and unit, and the largada at (nearly) the same moment.

    A clip recorded before the unit existed (2.10.0, LIVESTACK-53) has none
    (None): the bigger clock with its unit is a new look, like a theme
    change, not a change of the review, so it never flags those clips.
    """
    if clip is None or now is None:
        return clip is now
    same_unit = clip.unit is None or clip.unit == now.unit
    return (
        clip.official_units == now.official_units
        and clip.decimals == now.decimals
        and same_unit
        and _same_cut(clip.largada_s, now.largada_s)
    )


def _same_speed(clip: RenderSpeed | None, now: RenderSpeed | None) -> bool:
    """Same speed as written, same unit, and the speed mark at (nearly) the same moment.

    The text is compared, not the number: the pill shows the text, so a
    correction that rounds to the same "37,2" changes nothing on screen.
    """
    if clip is None or now is None:
        return clip is now
    return (
        clip.text == now.text
        and clip.unit == now.unit
        and _same_cut(clip.speed_mark_s, now.speed_mark_s)
    )


def _same_framing(clip: RenderInputs, now: RenderInputs) -> bool:
    """Same framing as it shows, and for "crop" the band in (nearly) the same place."""
    if clip.framing != now.framing:
        return False
    if clip.framing != Framing.CROP:
        return True
    return abs((clip.crop_position or 0.5) - (now.crop_position or 0.5)) <= SAME_CROP_TOLERANCE
