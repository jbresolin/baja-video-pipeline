"""The frame's time in ffmpeg expressions, and "is this layer on?" as an `enable`.

ffmpeg evaluates an expression for every frame, with the frame's time in
the clip as ``t`` (``T`` in the blend filter). The render seeks to the
cut-in, so the source video's time is cut-in + t. Like shared.pass_clock,
everything is compared in whole microseconds, each time rounded on its
own, so "microseconds since a moment" is one whole number:

    round(t*1000000)-2345000        (cut-in 10 s, moment 12.345 s)

and a layer shown from that moment on is enabled by

    gte(round(t*1000000)-2345000,0)

The frame at the moment shows it and the frame before does not: the same
answer shared.layout_engine.transitions.is_open gives.

Escaping: the filter graph is one text. Each option value is put in
single quotes (so ",", ";" and "[" are plain characters), and inside it
":" and "\\" are escaped with a backslash, as ffmpeg's option parser
expects. A value with a single quote cannot be written and is refused.
"""

from shared.layout_engine.errors import LayoutError
from shared.layout_engine.timing import ClipTimes, OpenWindow
from shared.pass_clock import MICROSECONDS_PER_SECOND

# The frame's time is `t` in most filters and `T` in blend.
FRAME_TIME = "t"
BLEND_TIME = "T"


class FilterTextError(LayoutError):
    """Something cannot be written into a filter graph (a quote in a font's path)."""


def quoted_option(value: str) -> str:
    """`value` as one option value of a filter, quoted for the filter graph."""
    if "'" in value:
        raise FilterTextError(f"a single quote cannot be written in a filter graph: {value!r}")
    return "'" + value.replace("\\", "\\\\").replace(":", "\\:") + "'"


def microseconds_since(moment_us: int, clip: ClipTimes, time: str = FRAME_TIME) -> str:
    """Microseconds since a moment of the source video at the frame's time, as an expression."""
    offset = clip.cut_in_us - moment_us
    return f"round({time}*{MICROSECONDS_PER_SECOND}){offset:+d}"


def window_open_expression(window: OpenWindow, clip: ClipTimes, time: str = FRAME_TIME) -> str:
    """1 while the window is open, else 0; "1" for a window that is the whole clip."""
    tests = []
    if window.start_us is not None:
        tests.append(f"gte({microseconds_since(window.start_us, clip, time)},0)")
    if window.end_us is not None:
        tests.append(f"lt({microseconds_since(window.end_us, clip, time)},0)")
    return "*".join(tests) if tests else "1"


def enable_expression(windows: list[OpenWindow], clip: ClipTimes) -> str | None:
    """The `enable` of a layer on for these windows; None when it is always on."""
    opens = [window_open_expression(window, clip) for window in windows]
    if "1" in opens:
        return None
    return "+".join(opens)
