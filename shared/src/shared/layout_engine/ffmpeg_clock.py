"""A clock's digits in the render: ffmpeg's drawtext, its text an expression of time.

Everything else in an overlay is a still picture; the clock changes every
frame. ffmpeg writes its digits with `drawtext`, using the very font file
the layout names, right-aligned where the engine placed them (the font's
digits all have the same width, so the text never jumps), on the baseline
the engine worked out. The text is an expression of the frame's own time,
evaluated for every frame, and follows shared.layout_engine.clock_face
exactly: units of time since the start, rounded down, never past the stop.

    max(min(floor((round(t*1000000)-2345000)*10/1000000),660),0)

"%{eif:expr:d}" writes an expression as a whole number and
"%{eif:expr:d:2}" pads it with zeros to 2 digits ("0,05").

Why drawtext and not images moved per frame: an earlier version showed
each digit from a drawn strip, which needs the frame region cut out, five
overlays and the region put back; that made a 4K render about 25 %
slower. drawtext costs nothing measurable.
"""

from shared.layout_engine.clock_face import SECONDS_PER_MINUTE, ClockFace
from shared.layout_engine.colours import ffmpeg_colour
from shared.layout_engine.ffmpeg_time import microseconds_since, quoted_option
from shared.layout_engine.rendered import ClockDigits
from shared.layout_engine.timing import ClipTimes
from shared.pass_clock import MICROSECONDS_PER_SECOND


def units_expression(face: ClockFace, clip: ClipTimes) -> str:
    """The clock's count at the frame's time, as an ffmpeg expression."""
    since_start = microseconds_since(face.start_us, clip)
    elapsed = f"floor(({since_start})*{face.units_per_second()}/{MICROSECONDS_PER_SECOND})"
    if face.counts == "down":
        return f"max({face.from_units}-max({elapsed},0),{face.stop_units or 0})"
    if face.stop_units is None:
        return f"max({elapsed},0)"
    return f"max(min({elapsed},{face.stop_units}),0)"


def seconds_expansion(face: ClockFace, units: str) -> str:
    """drawtext's text for a count written in seconds: "66,0"."""
    per_second = face.units_per_second()
    padding = f":{face.whole_digits}" if face.whole_digits > 1 else ""
    whole = f"%{{eif:floor({units}/{per_second}):d{padding}}}"
    return whole + decimals_expansion(face, units)


def minutes_expansion(face: ClockFace, units: str) -> str:
    """drawtext's text for a count written with minutes: "1:06,0"."""
    per_minute = face.units_per_second() * SECONDS_PER_MINUTE
    padding = f":{face.whole_digits}" if face.whole_digits > 1 else ""
    minutes = f"%{{eif:floor({units}/{per_minute}):d{padding}}}"
    seconds = f"%{{eif:mod(floor({units}/{face.units_per_second()}),{SECONDS_PER_MINUTE}):d:2}}"
    return f"{minutes}:{seconds}" + decimals_expansion(face, units)


def decimals_expansion(face: ClockFace, units: str) -> str:
    """The separator and the decimals, zero-padded; "" for a clock of whole seconds."""
    if face.decimals == 0:
        return ""
    return f"{face.separator}%{{eif:mod({units},{face.units_per_second()}):d:{face.decimals}}}"


def drawtext_filter(
    digits: ClockDigits, text: str, enable: str | None, shift_x: str = "", shift_y: str = ""
) -> str:
    """drawtext writing `text` (a literal, or a text expansion) where the clock's digits go.

    `shift_x` and `shift_y` are expressions added to the position (a layer
    that slides takes its clock with it); "" for a clock that stays put.
    """
    options = [
        f"fontfile={quoted_option(digits.font_path.as_posix())}",
        f"fontsize={round(digits.font_px)}",
        f"fontcolor={ffmpeg_colour(digits.colour)}",
        # x = the right edge minus the text's width: right-aligned.
        f"x={quoted_option(f'{digits.text_right:.3f}{shift_x}-text_w')}",
        "y_align=baseline",
        f"y={quoted_option(f'{digits.baseline}{shift_y}') if shift_y else digits.baseline}",
        f"text={quoted_option(text)}",
    ]
    if enable is not None:
        options.append(f"enable={quoted_option(enable)}")
    return "drawtext=" + ":".join(options)


def both(first: str | None, second: str) -> str:
    """Two `enable` tests that must both hold."""
    return second if first is None else f"({first})*{second}"


def clock_filters(
    digits: ClockDigits, clip: ClipTimes, enable: str | None, shift_x: str = "", shift_y: str = ""
) -> list[str]:
    """The drawtext filters writing one clock while its layer is enabled.

    One filter, or two for a clock that switches to minutes at 60 s: one
    for the counts below a minute and one for the counts from it on.
    """
    face = digits.face
    units = units_expression(face, clip)
    if face.minutes == "never":
        return [drawtext_filter(digits, seconds_expansion(face, units), enable, shift_x, shift_y)]
    if face.minutes == "always":
        return [drawtext_filter(digits, minutes_expansion(face, units), enable, shift_x, shift_y)]
    a_minute = face.units_per_second() * SECONDS_PER_MINUTE
    below = both(enable, f"lt({units},{a_minute})")
    from_a_minute = both(enable, f"gte({units},{a_minute})")
    return [
        drawtext_filter(digits, seconds_expansion(face, units), below, shift_x, shift_y),
        drawtext_filter(digits, minutes_expansion(face, units), from_a_minute, shift_x, shift_y),
    ]
