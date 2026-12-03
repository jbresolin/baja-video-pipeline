"""The running clock in the final render, as ffmpeg filters (LIVESTACK-48).

The overlay was one still PNG (design §22); the clock is its first moving
part. It is two steps on top of the overlay, both switched on at the
largada (timeline `enable`) and off before it:

* the clock's pill, a small PNG the worker draws with Pillow like the
  other pills (worker.overlay_clock), laid on with `overlay`;
* the digits, written by ffmpeg's `drawtext` with the very font file the
  pills use, in the pills' text colour, right-aligned in the pill (Bebas
  Neue's digits all have the same width, so the text never jumps), its
  baseline where Pillow puts the pills' baseline. The text is an
  expression of the frame's own time `t`, evaluated for every frame.

What the digits show follows shared.pass_clock exactly: elapsed
microseconds (each time rounded half up on its own), counted in clock
units, rounded down, never past the official time. ffmpeg's `t` is the
time since the cut-in (the render seeks there), so raw time = cut-in + t.

The result pill (LIVESTACK-53) is a third step when the clip has one: its
own small PNG, laid on from the freeze, i.e. from the first frame whose
clock shows the official time (shared.pass_clock.result_shown: elapsed
microseconds ≥ the official time in microseconds, one comparison of whole
numbers), to the end of the clip.

The top speed under the clock (LIVESTACK-67) is the last step when the
clip has one: its own small PNG (number and unit, it never changes), laid
on from the speed mark to the end of the clip, by the same comparison as
the largada's (shared.pass_clock.shown_from_mark_at).

Why drawtext and not images moved per frame: an earlier version showed
each digit from a Pillow-drawn strip, which needs the frame region cut
out, five overlays and the region put back; with ffmpeg 6.1 that made a
4K render about 25 % slower. These two filters cost nothing measurable.

Escaping: the filter graph is one text. Each option value here is put in
single quotes (so ",", ";" and "[" are plain characters), and inside it
":" and "\\" are escaped with a backslash, as ffmpeg's option parser
expects. A font path with a single quote cannot be written and is refused.
"""

from dataclasses import dataclass
from pathlib import Path

from shared.pass_clock import (
    MICROSECONDS_PER_SECOND,
    freeze_elapsed_microseconds,
    microseconds,
    units_per_second,
)


class ClockFilterError(ValueError):
    """Something cannot be written into a filter graph (a quote in the font path)."""


def quoted_option(value: str) -> str:
    """`value` as one option value of a filter, quoted for the filter graph."""
    if "'" in value:
        raise ClockFilterError(f"a single quote cannot be written in a filter graph: {value!r}")
    return "'" + value.replace("\\", "\\\\").replace(":", "\\:") + "'"


@dataclass(frozen=True)
class ClockOverlay:
    """Everything the render needs to draw the clock (worker.overlay_clock makes it)."""

    # The pill (no text), and where its top-left corner goes in the frame.
    pill_png: Path
    pill_position: tuple[int, int]
    # The digits: font file and size, colour ("0xRRGGBBAA"), where the
    # text ends on the right and where its baseline is, in frame pixels.
    font_path: Path
    font_px: int
    text_colour: str
    text_right: float
    baseline: int
    # Raw-video seconds: the cut-in (where the clip's t = 0) and the largada.
    cut_in_s: float
    largada_s: float
    official_units: int
    decimals: int
    # The result pill on its own image and where its top-left corner goes,
    # shown from the freeze; None = the clip has no result line.
    result_png: Path | None = None
    result_position: tuple[int, int] | None = None
    # The top speed's pill (LIVESTACK-67), where it goes, and the speed mark
    # in raw-video seconds it is shown from; None = the clip has no speed.
    speed_png: Path | None = None
    speed_position: tuple[int, int] | None = None
    speed_mark_s: float | None = None

    def elapsed_us_expression(self) -> str:
        """Microseconds since the largada at the frame's time `t`, as an ffmpeg expression."""
        return self.microseconds_since_expression(self.largada_s)

    def microseconds_since_expression(self, mark_s: float) -> str:
        """Microseconds since a mark (raw-video seconds) at the frame's time `t`.

        Raw time = cut-in + t; each of cut-in and mark rounded half up to
        whole microseconds on its own, as shared.pass_clock does.
        """
        offset = microseconds(self.cut_in_s) - microseconds(mark_s)
        return f"(round(t*{MICROSECONDS_PER_SECOND}){offset:+d})"

    def units_expression(self) -> str:
        """The clock's count at `t`: min(floor(elapsed · units/s), official)."""
        per_second = units_per_second(self.decimals)
        elapsed = self.elapsed_us_expression()
        return f"min(floor({elapsed}*{per_second}/{MICROSECONDS_PER_SECOND}),{self.official_units})"

    def shown_expression(self) -> str:
        """True (1) from the largada on."""
        return f"gte({self.elapsed_us_expression()},0)"

    def speed_shown_expression(self) -> str:
        """True (1) from the speed mark on: the speed pill's `enable` (LIVESTACK-67)."""
        if self.speed_mark_s is None:
            raise ClockFilterError("the clock has no speed mark")
        return f"gte({self.microseconds_since_expression(self.speed_mark_s)},0)"

    def frozen_expression(self) -> str:
        """True (1) from the freeze on: the result pill's `enable` (LIVESTACK-53)."""
        freeze = freeze_elapsed_microseconds(self.official_units, self.decimals)
        return f"gte({self.elapsed_us_expression()},{freeze})"

    def text_expansion(self) -> str:
        """drawtext's text: the whole seconds, then "," and the decimals zero-padded.

        "%{eif:expr:d}" writes an expression as a whole number, and
        "%{eif:expr:d:2}" pads it with zeros to 2 digits ("0,05").
        """
        units = self.units_expression()
        per_second = units_per_second(self.decimals)
        whole = f"%{{eif:floor({units}/{per_second}):d}}"
        if self.decimals == 0:
            return whole
        return f"{whole},%{{eif:mod({units},{per_second}):d:{self.decimals}}}"


def drawtext_filter(clock: ClockOverlay, text: str, enable: str | None) -> str:
    """drawtext writing `text` (a literal, or a text expansion) where the clock's digits go."""
    options = [
        f"fontfile={quoted_option(clock.font_path.as_posix())}",
        f"fontsize={clock.font_px}",
        f"fontcolor={clock.text_colour}",
        # x = the right edge minus the text's width: right-aligned.
        f"x={quoted_option(f'{clock.text_right:.3f}-text_w')}",
        "y_align=baseline",
        f"y={clock.baseline}",
        f"text={quoted_option(text)}",
    ]
    if enable is not None:
        options.append(f"enable={quoted_option(enable)}")
    return "drawtext=" + ":".join(options)


def clock_filter(
    clock: ClockOverlay,
    *,
    source: str,
    pill_input: int,
    result_input: int | None = None,
    speed_input: int | None = None,
) -> str:
    """The filter_complex entries drawing the clock (the result, the speed) onto `[source]`.

    `pill_input` is the input index of clock.pill_png, `result_input` that
    of clock.result_png and `speed_input` that of clock.speed_png (each
    needed when the clock has that image). The last entry has no output
    label, so the caller can chain the pixel format onto it.
    """
    shown = clock.shown_expression()
    x, y = clock.pill_position
    pill = f"[{source}][{pill_input}:v]overlay=x={x}:y={y}:enable={quoted_option(shown)}"
    steps = f"{pill},{drawtext_filter(clock, clock.text_expansion(), shown)}"
    if clock.result_png is not None:
        if result_input is None or clock.result_position is None:
            raise ClockFilterError("the clock has a result image: pass its input index")
        result_x, result_y = clock.result_position
        frozen = quoted_option(clock.frozen_expression())
        result = f"[clock][{result_input}:v]overlay=x={result_x}:y={result_y}:enable={frozen}"
        steps = f"{steps}[clock];{result}"
    if clock.speed_png is not None:
        if speed_input is None or clock.speed_position is None:
            raise ClockFilterError("the clock has a speed image: pass its input index")
        speed_x, speed_y = clock.speed_position
        from_mark = quoted_option(clock.speed_shown_expression())
        speed = f"[with_result][{speed_input}:v]overlay=x={speed_x}:y={speed_y}:enable={from_mark}"
        steps = f"{steps}[with_result];{speed}"
    return steps
