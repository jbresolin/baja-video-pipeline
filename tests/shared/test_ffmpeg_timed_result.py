"""The result pill from a moment of the clip in the final render's ffmpeg command (LIVESTACK-75).

What this module is for: ffmpeg is told what to draw with a "filter
graph", one text of steps. For a clip without a clock whose result starts
at a moment (the "Resultado" mark, or N s before the end), one step is
added after the still lower third: lay the result pill's own picture on
the frame, switched on (`enable`) only from that moment, an expression of
the frame's time `t`.

What these tests prove: the result's picture is the third input, after
the raw and the still overlay; its step comes after the lower third and
before the pixel format; it is switched on when the raw time, in whole
microseconds, reaches the start (the speed's rule); a render without it
builds exactly the command it built before; and a timed result is refused
with a clock (whose result comes in at the freeze) or without the overlay.

What they do not cover: the real ffmpeg, frame by frame
(tests/worker/test_result_from_time_real_ffmpeg.py).
"""

from pathlib import Path

import pytest

from shared.ffmpeg import X264_ENCODER, build_final_render_command
from shared.ffmpeg_timed_result import TimedResultOverlay
from tests.shared.test_ffmpeg_clock import a_clock, value_after

RAW = Path("raw.mov")
OUT = Path("out.mp4")
OVERLAY = Path("overlay.png")


def a_timed_result(**changes) -> TimedResultOverlay:
    """The result pill under the role pill, shown from 15.5 s raw in a clip cut in at 10 s."""
    fields = {
        "png": Path("job.result.png"),
        "position": (96, 942),
        "cut_in_s": 10.0,
        "start_s": 15.5,
    }
    fields.update(changes)
    return TimedResultOverlay(**fields)


def render_command(**options) -> list[str]:
    """The final render's command for a 10–20 s cut with the overlay, and `options`."""
    return build_final_render_command(
        RAW, OUT, 10.0, 20.0, X264_ENCODER, overlay_image=OVERLAY, has_audio=False, **options
    )


# Each row: cut-in, start, the expression expected, and why the row exists.
EXPRESSION_CASES = [
    # 5.5 s into the clip: 5 500 000 µs after the cut-in.
    pytest.param(10.0, 15.5, "gte(round(t*1000000)-5500000,0)", id="after-the-cut-in"),
    # A start before the cut-in: on from the first frame (t = 0 is already past it).
    pytest.param(10.0, 9.0, "gte(round(t*1000000)+1000000,0)", id="before-the-cut-in"),
    # A float trap: 0.1 + 0.2 is 0.30000000000000004, still 300 000 µs.
    pytest.param(0.1, 0.4, "gte(round(t*1000000)-300000,0)", id="float-trap"),
]


@pytest.mark.parametrize(("cut_in_s", "start_s", "expected"), EXPRESSION_CASES)
def test_the_result_is_shown_from_its_start_in_whole_microseconds(cut_in_s, start_s, expected):
    # Arrange: the result's picture with this cut-in and start.
    result = a_timed_result(cut_in_s=cut_in_s, start_s=start_s)

    # Act: build its `enable` expression.
    expression = result.shown_expression()

    # Assert: the frame's time in µs, plus the cut-in minus the start, compared with 0.
    assert expression == expected, "shown from the start on, counted in whole microseconds"


def test_the_results_picture_is_the_third_input_laid_on_after_the_lower_third():
    # Arrange: a result shown from 15.5 s.
    result = a_timed_result()

    # Act: build the command.
    command = render_command(timed_result=result)

    # Assert: raw, still overlay, result picture, in that order...
    inputs = [command[index + 1] for index, arg in enumerate(command) if arg == "-i"]
    assert inputs == ["raw.mov", "overlay.png", "job.result.png"], "three inputs, in order"
    # ...the lower third first, then the result from its start, then the pixel format.
    graph = value_after(command, "-filter_complex")
    assert "[base][1:v]overlay=x=0:y=main_h-overlay_h[lower_third]" in graph, "the still first"
    expected_step = (
        "[lower_third][2:v]overlay=x=96:y=942:"
        "enable='gte(round(t*1000000)-5500000,0)',format=yuv420p[video]"
    )
    assert expected_step in graph, "the result from its start, on top, before the pixel format"


def test_without_a_timed_result_the_command_is_exactly_as_before():
    # Arrange: nothing beyond the still overlay (a whole-clip result is in it).

    # Act: build the command with and without saying "no timed result".
    before = render_command()
    now = render_command(timed_result=None)

    # Assert: the same command, one overlay step, nothing switched on later.
    assert now == before, "no timed result must change nothing"
    assert "enable=" not in value_after(now, "-filter_complex"), "nothing timed"


def test_a_timed_result_with_a_clock_is_refused():
    # Arrange: a clock (whose result comes in at the freeze) and a timed result.

    # Act and assert: the orchestrator never sends both; the command refuses them.
    with pytest.raises(ValueError, match="no clock"):
        render_command(clock=a_clock(), timed_result=a_timed_result())


def test_a_timed_result_without_the_overlay_is_refused():
    # Arrange: a timed result and no still overlay ("Sem tarja" has no result anyway).

    # Act and assert: there is no lower third to lay it on.
    with pytest.raises(ValueError, match="overlay image"):
        build_final_render_command(
            RAW, OUT, 10.0, 20.0, X264_ENCODER, has_audio=False, timed_result=a_timed_result()
        )
