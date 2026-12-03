"""The result pill laid on from a moment of the clip, as an ffmpeg filter (LIVESTACK-75).

For a prova without a clock the result pill used to be part of the still
overlay PNG, on for the whole clip. When the prova says the result appears
later (from the reviewer's "Resultado" mark, or for the last N seconds of
the clip), the pill is drawn on an image of its own instead, exactly as it
already is when the clip has a clock (design §36: same place, same look),
and ffmpeg lays it on from that moment to the end of the clip:

    [lower_third][2:v]overlay=x=96:y=943:enable='gte(round(t*1000000)-4500000,0)'

The `enable` comparison is the speed's (shared.pass_clock.shown_from_mark_at):
the frame's raw time (cut-in + t) and the start, each rounded half up to
whole microseconds on their own, shown when at or after the start. So the
frame at the start shows the result and the frame before it does not.
"""

from dataclasses import dataclass
from pathlib import Path

from shared.ffmpeg_clock import quoted_option
from shared.pass_clock import MICROSECONDS_PER_SECOND, microseconds


@dataclass(frozen=True)
class TimedResultOverlay:
    """The result pill's image, where it goes, and the moment it appears from."""

    # The pill on a small transparent PNG with even edges (worker.overlay_draw).
    png: Path
    # Its top-left corner in the 1920×1080 frame.
    position: tuple[int, int]
    # Raw-video seconds: the cut-in (where the clip's t = 0), and where the
    # result appears (ProcessTask.pass_result_start_s).
    cut_in_s: float
    start_s: float

    def shown_expression(self) -> str:
        """True (1) from the start on: the overlay's `enable`.

        Microseconds since the start at the frame's time `t`, as the
        speed's mark: raw time = cut-in + t, each rounded on its own.
        """
        offset = microseconds(self.cut_in_s) - microseconds(self.start_s)
        return f"gte(round(t*{MICROSECONDS_PER_SECOND}){offset:+d},0)"


def timed_result_filter(result: TimedResultOverlay, *, source: str, result_input: int) -> str:
    """The filter_complex entry laying the result pill onto `[source]` from its start.

    `result_input` is the input index of result.png. The entry has no
    output label, so the caller can chain the pixel format onto it.
    """
    x, y = result.position
    enable = quoted_option(result.shown_expression())
    return f"[{source}][{result_input}:v]overlay=x={x}:y={y}:enable={enable}"
