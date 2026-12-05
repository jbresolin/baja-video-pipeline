"""The overlay in the final render's ffmpeg command: inputs, steps and expressions.

Background for a beginner: ffmpeg is told what to draw with a "filter
graph", one text of steps separated by ";" and ",". The layout engine
hands the render a list of still pictures (layers), each with the windows
it is on for, and the clocks to write over them
(shared.layout_engine.rendered). shared.layout_engine.ffmpeg_graph turns
that into steps: one `overlay` per layer, switched on and off by an
`enable` expression of the frame's time `t`, and a `drawtext` per clock
whose text is an expression of `t` too.

What these tests prove (by reading the text of the command):
  * a clip whose overlay is one whole-clip picture gets exactly the
    command it always had;
  * layers become inputs and steps in drawing order, the pixel format
    last, the sound untouched;
  * "microseconds since a moment", windows with a start, an end, or
    several, as `enable` expressions;
  * the clock's count (up, down, with and without a stop) and each text
    format as drawtext expansions, right-aligned on its baseline;
  * quoting and escaping (a Windows font path; a quote is refused);
  * a fading or sliding layer is worked on in an even region inside the frame.

What they do not cover: that ffmpeg draws what these texts say, frame by
frame: test_clock_and_windows_real_ffmpeg.py and the worker's
real-ffmpeg tests do that.
"""

import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

from shared.ffmpeg import X264_ENCODER, build_final_render_command
from shared.layout_engine.ffmpeg_clock import clock_filters, drawtext_filter, units_expression
from shared.layout_engine.ffmpeg_graph import overlay_filter_steps, transition_region
from shared.layout_engine.ffmpeg_time import (
    FilterTextError,
    enable_expression,
    microseconds_since,
    quoted_option,
)
from shared.layout_engine.rendered import ClockDigits, RenderedLayer, RenderedOverlay
from shared.layout_engine.timing import Arrival, ClipTimes, OpenWindow
from tests.shared.layout_engine.test_clock import a_face

RAW = Path("raw.mov")
OUT = Path("out.mp4")
FRAME = (1920, 1080)
# The clip is cut in at 10 s of the source video; the largada is at 12.345 s.
CLIP = ClipTimes.from_seconds(10.0, 20.0)
LARGADA_US = 12_345_000
FROM_THE_LARGADA = [OpenWindow(start_us=LARGADA_US)]

# The horizontal render with one whole-clip overlay picture: must never change.
OLD_GRAPH_WITH_OVERLAY = (
    "[0:v]scale=-2:1080[base];"
    "[base][1:v]overlay=x=0:y=main_h-overlay_h,format=yuv420p[video];"
    "[0:a:0]loudnorm=I=-16.0:TP=-1.5:LRA=11.0[audio]"
)


def the_digits(**face_changes) -> ClockDigits:
    """A clock's digits as the engine hands them on: tenths up to 66,0 from the largada."""
    return ClockDigits(
        face=a_face(start_us=LARGADA_US, **face_changes),
        font_path=Path("/opt/worker/BebasNeue-Regular.ttf"),
        font_px=30.0,
        colour=(0xF2, 0xF4, 0xF8, 0xFF),
        text_right=491.25,
        baseline=973,
    )


def lower_third() -> RenderedLayer:
    """The still lower third: a frame-sized picture on for the whole clip."""
    return RenderedLayer(Path("job.lower-third.png"), (0, 0), FRAME, True, [OpenWindow()])


def clock_pill(**changes) -> RenderedLayer:
    """The clock's pill with its digits, on from the largada."""
    fields = {
        "png": Path("job.clock.png"),
        "position": (430, 942),
        "size": (120, 44),
        "full_frame": False,
        "windows": FROM_THE_LARGADA,
        "clocks": [the_digits()],
    }
    fields.update(changes)
    return RenderedLayer(**fields)


def timed_pill(name: str, position: tuple[int, int], start_us: int) -> RenderedLayer:
    """A pill on a picture of its own, on from a moment (the result, the speed)."""
    return RenderedLayer(
        Path(f"job.{name}.png"), position, (200, 40), False, [OpenWindow(start_us=start_us)]
    )


def overlay_of(*layers: RenderedLayer) -> RenderedOverlay:
    return RenderedOverlay(list(layers), CLIP, FRAME)


def command_with(overlay: RenderedOverlay) -> list[str]:
    return build_final_render_command(RAW, OUT, 10.0, 20.0, X264_ENCODER, overlay=overlay)


def value_after(args: list[str], flag: str) -> str:
    return args[args.index(flag) + 1]


# --- The command ---


def test_one_whole_clip_picture_gives_exactly_the_old_command():
    # Arrange: an overlay that is only the still lower third.
    overlay = overlay_of(lower_third())

    # Act: build the command from it, and the short way (overlay_image).
    from_the_engine = build_final_render_command(RAW, OUT, 1.0, 5.0, X264_ENCODER, overlay=overlay)
    short_form = build_final_render_command(
        RAW, OUT, 1.0, 5.0, X264_ENCODER, overlay_image=Path("job.lower-third.png")
    )

    # Assert: the graph a clip with an overlay always had, and two inputs.
    assert value_after(from_the_engine, "-filter_complex") == OLD_GRAPH_WITH_OVERLAY
    assert from_the_engine == short_form, "one whole-clip picture is the old overlay_image"
    assert from_the_engine.count("-i") == 2, "the raw and the picture"


def test_an_overlay_without_layers_draws_nothing():
    # Arrange: an overlay with no layer at all ("Sem tarja").
    overlay = overlay_of()

    # Act: build the command.
    args = command_with(overlay)

    # Assert: the raw is the only input and no overlay step exists.
    assert args.count("-i") == 1, "only the raw"
    assert "overlay" not in value_after(args, "-filter_complex"), "nothing is laid on"


def test_the_rendered_overlay_and_the_short_form_cannot_be_given_together():
    # Arrange and act: both ways of saying what to draw at once.
    with pytest.raises(ValueError):
        build_final_render_command(
            RAW, OUT, 1.0, 5.0, X264_ENCODER,
            overlay=overlay_of(lower_third()), overlay_image=Path("other.png"),
        )  # fmt: skip


def test_layers_are_inputs_and_steps_in_drawing_order_with_the_format_last():
    # Arrange: lower third, clock from the largada, result from the freeze
    # (66 s later), speed from a mark at 15.5 s.
    freeze_us = LARGADA_US + 66_000_000
    overlay = overlay_of(
        lower_third(),
        clock_pill(),
        timed_pill("result", (96, 942), freeze_us),
        timed_pill("speed", (1660, 160), 15_500_000),
    )

    # Act: build the command.
    args = command_with(overlay)

    # Assert: the pictures follow the raw as inputs, in that order...
    inputs = [args[index + 1] for index, arg in enumerate(args) if arg == "-i"]
    assert inputs == [
        "raw.mov", "job.lower-third.png", "job.clock.png", "job.result.png", "job.speed.png",
    ]  # fmt: skip
    steps = value_after(args, "-filter_complex").split(";")
    assert steps[0] == "[0:v]scale=-2:1080[base]"
    # ...the still picture first, with no time test...
    assert steps[1] == "[base][1:v]overlay=x=0:y=main_h-overlay_h[overlay1]"
    # ...the clock's pill from the largada (2.345 s into the clip), then its digits...
    from_largada = "enable='gte(round(t*1000000)-2345000,0)'"
    assert steps[2].startswith(f"[overlay1][2:v]overlay=x=430:y=942:{from_largada},drawtext=")
    assert steps[2].count(from_largada) == 2, "the pill and the digits carry the same switch"
    assert steps[2].endswith("[overlay2]")
    # ...the result from the freeze (68.345 s into the clip)...
    assert steps[3] == (
        "[overlay2][3:v]overlay=x=96:y=942:enable='gte(round(t*1000000)-68345000,0)'[overlay3]"
    )
    # ...the speed last (on top), then the pixel format the encoder needs.
    assert steps[4] == (
        "[overlay3][4:v]overlay=x=1660:y=160:enable='gte(round(t*1000000)-5500000,0)'"
        ",format=yuv420p[video]"
    )
    # Sound is untouched.
    assert steps[5] == "[0:a:0]loudnorm=I=-16.0:TP=-1.5:LRA=11.0[audio]"


# --- Time ---

# Each row: cut-in and a moment (seconds of the source video), the
# expression of "microseconds since that moment", and why the row exists.
SINCE_ROWS = [
    # The moment is 2.345 s into the clip: t·10⁶ − 2 345 000.
    pytest.param(10.0, 12.345, "round(t*1000000)-2345000", id="moment-after-the-cut-in"),
    # A cut-in after the moment: already positive at t = 0.
    pytest.param(20.0, 12.345, "round(t*1000000)+7655000", id="moment-before-the-cut-in"),
    # The clip starts exactly on the moment.
    pytest.param(4.5, 4.5, "round(t*1000000)+0", id="moment-at-the-cut-in"),
    # Each time is rounded on its own: 5.1 − 3 is 2 100 000, not 2 099 999.
    pytest.param(3.0, 5.1, "round(t*1000000)-2100000", id="no-float-subtraction"),
]


@pytest.mark.parametrize(("cut_in_s", "moment_s", "expected"), SINCE_ROWS)
def test_time_since_a_moment_is_counted_in_whole_microseconds(cut_in_s, moment_s, expected):
    # Arrange: the clip's cut and the moment (in the parametrize row).
    clip = ClipTimes.from_seconds(cut_in_s, cut_in_s + 10.0)
    moment_us = ClipTimes.from_seconds(moment_s, moment_s + 1.0).cut_in_us

    # Act: write "microseconds since the moment" for ffmpeg.
    expression = microseconds_since(moment_us, clip)

    # Assert: the frame's time plus a whole number.
    assert expression == expected, "raw time = cut-in + t, each rounded on its own"


# Each row: windows, the `enable` text (None = always on), and why the row exists.
ENABLE_ROWS = [
    # The whole clip needs no test.
    pytest.param([OpenWindow()], None, id="whole-clip"),
    # From a moment to the end of the clip.
    pytest.param(
        [OpenWindow(start_us=12_000_000)], "gte(round(t*1000000)-2000000,0)", id="from-a-moment"
    ),
    # From the clip's start until a moment: on while "since the end" is negative.
    pytest.param(
        [OpenWindow(end_us=18_000_000)], "lt(round(t*1000000)-8000000,0)", id="until-a-moment"
    ),
    # Both edges.
    pytest.param(
        [OpenWindow(12_000_000, 18_000_000)],
        "gte(round(t*1000000)-2000000,0)*lt(round(t*1000000)-8000000,0)",
        id="between-two-moments",
    ),
    # Several windows: on while any of them is open.
    pytest.param(
        [OpenWindow(end_us=13_000_000), OpenWindow(start_us=18_000_000)],
        "lt(round(t*1000000)-3000000,0)+gte(round(t*1000000)-8000000,0)",
        id="out-and-back",
    ),
]


@pytest.mark.parametrize(("windows", "expected"), ENABLE_ROWS)
def test_windows_become_an_enable_expression(windows, expected):
    # Arrange: the windows (in the parametrize row), for the clip cut in at 10 s.

    # Act: write the layer's `enable`.
    enable = enable_expression(windows, CLIP)

    # Assert: the row's text.
    assert enable == expected


# --- The clock ---


def test_the_count_is_rounded_down_stops_at_its_stop_and_never_goes_below_zero():
    # Arrange: tenths of a second, up to 660 (66,0).
    face = the_digits().face

    # Act: write its count for ffmpeg.
    units = units_expression(face, CLIP)

    # Assert: ×10, ÷10⁶, floor; never more than 660, never less than 0.
    assert units == "max(min(floor((round(t*1000000)-2345000)*10/1000000),660),0)"


def test_counting_down_and_a_clock_without_a_stop():
    # Arrange: a clock going down from 300 tenths, and one going up for ever.
    down = the_digits(counts="down", from_units=300, stop_units=None).face
    endless = the_digits(stop_units=None).face

    # Act: write both counts.
    down_units, endless_units = units_expression(down, CLIP), units_expression(endless, CLIP)

    # Assert: 300 minus the elapsed tenths, not below 0; elapsed tenths, not below 0.
    elapsed = "floor((round(t*1000000)-2345000)*10/1000000)"
    assert down_units == f"max(300-max({elapsed},0),0)"
    assert endless_units == f"max({elapsed},0)"


def test_the_text_is_whole_seconds_a_comma_and_zero_padded_decimals():
    # Arrange: the 66,0 clock and its count expression.
    digits = the_digits()
    units = units_expression(digits.face, CLIP)

    # Act: the drawtext filter that writes it (the only one: no minutes).
    [written] = clock_filters(digits, CLIP, None)

    # Assert: "%{eif:…:d}" writes a whole number, ":d:1" pads to one digit.
    # (Inside the quotes every ":" is escaped with a backslash.)
    expansion = f"%{{eif:floor({units}/10):d}},%{{eif:mod({units},10):d:1}}"
    assert f"text={quoted_option(expansion)}" in written


def test_hundredths_whole_seconds_and_leading_zeros():
    # Arrange: clocks of hundredths, of whole seconds, and with two whole digits.
    hundredths = the_digits(decimals=2, stop_units=6600)
    whole = the_digits(decimals=0, stop_units=66)
    padded = the_digits(whole_digits=2)

    # Act: the filter of each.
    [as_hundredths] = clock_filters(hundredths, CLIP, None)
    [as_whole] = clock_filters(whole, CLIP, None)
    [as_padded] = clock_filters(padded, CLIP, None)

    # Assert: two decimals; no comma part at all; the seconds padded to two digits.
    assert "\\:d\\:2}'" in as_hundredths, "two digits after the comma"
    assert "},%{" not in as_whole, "whole seconds: no separator and no decimals"
    assert "/10)\\:d\\:2}," in as_padded, "leading zero: the seconds padded to 2 digits"


def test_minutes_always_writes_minutes_a_colon_and_two_digit_seconds():
    # Arrange: the clock written as "1:06,0".
    digits = the_digits(minutes="always")
    units = units_expression(digits.face, CLIP)

    # Act: its filter.
    [written] = clock_filters(digits, CLIP, None)

    # Assert: units ÷ 600 are the minutes; the seconds are the rest, two digits.
    expansion = (
        f"%{{eif:floor({units}/600):d}}:%{{eif:mod(floor({units}/10),60):d:2}}"
        f",%{{eif:mod({units},10):d:1}}"
    )
    assert f"text={quoted_option(expansion)}" in written


def test_minutes_past_sixty_seconds_is_two_filters_that_take_turns():
    # Arrange: a clock that switches to minutes at 60 s, on a layer enabled from the largada.
    digits = the_digits(minutes="past-60s")
    units = units_expression(digits.face, CLIP)
    layer_enable = "gte(round(t*1000000)-2345000,0)"

    # Act: its filters.
    below, from_a_minute = clock_filters(digits, CLIP, layer_enable)

    # Assert: seconds while the count is under 600 tenths, minutes from 600 on,
    # each only while the layer is on.
    assert f"enable='({layer_enable})*lt({units},600)'" in below
    assert f"enable='({layer_enable})*gte({units},600)'" in from_a_minute
    assert "mod(floor(" not in below and "mod(floor(" in from_a_minute


def test_the_digits_are_right_aligned_on_their_baseline_in_their_font_and_colour():
    # Arrange: the digits' place and look as the engine hands them on.
    digits = the_digits()

    # Act: write a plain text there (what a test's reference picture uses).
    drawtext = drawtext_filter(digits, "33,4", None)

    # Assert: x is the right edge minus the text's width; y the baseline.
    assert drawtext == (
        "drawtext=fontfile='/opt/worker/BebasNeue-Regular.ttf':fontsize=30"
        ":fontcolor=0xf2f4f8ff:x='491.250-text_w':y_align=baseline:y=973:text='33,4'"
    )


def test_colons_and_backslashes_are_escaped_inside_the_quotes():
    # Arrange: a Windows install path: "C:" must not end the option.
    windows_path = PureWindowsPath(r"C:\Program Files\Baja Worker\BebasNeue.ttf")
    digits = ClockDigits(**{**the_digits().__dict__, "font_path": windows_path})

    # Act: the clock's filter.
    [written] = clock_filters(digits, CLIP, None)

    # Assert: the path's colon and the text expansion's colons are escaped.
    assert "fontfile='C\\:/Program Files/Baja Worker/BebasNeue.ttf'" in written
    assert "%{eif\\:floor(" in written
    assert quoted_option("a\\b") == "'a\\\\b'"


def test_a_single_quote_cannot_be_written_and_is_refused():
    # Arrange and act: a folder name with an apostrophe.
    with pytest.raises(FilterTextError):
        quoted_option("D'Ávila")


# --- Fades and slides ---

FADE = Arrival("fade", duration_us=500_000)


def test_a_fading_layer_is_mixed_in_a_region_by_its_alpha():
    # Arrange: a pill at (431, 943), 121×45, fading in over 0.5 s from 12 s.
    fading = RenderedLayer(
        Path("job.badge.png"), (430, 942), (122, 46), False,
        [OpenWindow(start_us=12_000_000, enter=FADE)],
    )  # fmt: skip
    overlay = overlay_of(fading)

    # Act: its steps.
    steps = overlay_filter_steps(overlay, source="base", first_input=1)

    # Assert: the frame is split; the region is cut out and painted; the
    # painted copy is mixed with the untouched one by the alpha; the
    # result is put back while the window is open.
    assert steps[0] == "[base]format=yuv420p,split[keep1][under1]"
    assert steps[1] == "[under1]crop=122:46:430:942,split[plain1][paint1]"
    assert steps[2] == "[paint1][1:v]overlay=x='0':y='0'[painted1]"
    since_start = "round(T*1000000)-2000000"
    alpha = f"gte({since_start},0)*lt(round(T*1000000)-10000000,0)*clip(({since_start})/500000,0,1)"
    assert steps[3] == f"[plain1][painted1]blend=all_expr='A+(B-A)*({alpha})'[mixed1]"
    assert steps[4] == (
        "[keep1][mixed1]overlay=x=430:y=942:enable='gte(round(t*1000000)-2000000,0)'"
    )


def test_a_sliding_layers_region_covers_its_whole_way_inside_the_frame():
    # Arrange: a pill near the bottom that arrives moving up 300 px (from
    # below the frame) and leaves moving 51 px to the left.
    arrive = Arrival("slide", 400_000, travel_x=0.0, travel_y=-300.0)
    leave = Arrival("slide", 400_000, travel_x=-51.0, travel_y=0.0)
    sliding = RenderedLayer(
        Path("job.pill.png"), (96, 900), (200, 40), False,
        [OpenWindow(12_000_000, 18_000_000, enter=arrive, exit=leave)],
    )  # fmt: skip
    overlay = overlay_of(sliding)

    # Act: the region it is worked on in, and its steps.
    left, top, width, height = transition_region(sliding, overlay)
    steps = overlay_filter_steps(overlay, source="base", first_input=1)

    # Assert: from 51 px left of its place to its right edge; from its top
    # down to the frame's bottom (not beyond); every edge even.
    assert (left, top) == (44, 900), "51 px to the left, moved out to an even x"
    assert (left + width, top + height) == (296, 1080), "its right edge; the frame's bottom"
    assert all(value % 2 == 0 for value in (left, top, width, height)), "4:2:0 needs even edges"
    # No fade: no mixing step, the painted region goes straight back.
    assert not any("blend" in step for step in steps), "a slide needs no alpha"
    assert steps[2].startswith("[paint1][1:v]overlay=x='52+("), "its place in the region, moving"
    assert steps[-1].startswith("[keep1][painted1]overlay=x=44:y=900:enable=")


# --- Where this code may be imported ---


def test_building_the_command_does_not_need_pillow():
    # Arrange: a fresh Python that imports only the command builder, as the
    # orchestrator and the review UI do (their images have no Pillow).
    script = "import sys, shared.ffmpeg; print('PIL' in sys.modules)"

    # Act: run it.
    finished = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)

    # Assert: Pillow was not imported on the way.
    assert finished.stdout.strip() == "False", finished.stderr[-500:]
