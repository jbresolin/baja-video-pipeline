"""When things are on (windows, transitions) and how they become layers.

What this module is for: a top-level element is on for one or more
windows, each from a moment to a moment (shared.layout_engine.timing),
possibly fading or sliding at its edges (shared.layout_engine.transitions).
What does not change is drawn once, as still pictures: neighbours that
are on for the same windows are merged into one layer
(shared.layout_engine.layers).

What these tests prove:
  * moments: the clip's edges, named marks with offsets, "the first that
    exists", and a window whose moment is missing never opening;
  * a window is open from its start (included) to its end (not included),
    to the microsecond;
  * a fade's alpha and a slide's offset at the start, the middle and the
    end, linear and eased;
  * merging: same windows and no transition → one layer, in drawing
    order; a whole-clip layer is the whole frame, any other is cut to an
    even box around what it draws; a clock's digits are handed on, not drawn.

What they do not cover: the same rules inside ffmpeg (frame by frame in
test_clock_and_windows_real_ffmpeg.py).
"""

import pytest

from shared.layout_engine.engine import draw_overlay
from shared.layout_engine.timing import Arrival, ClipTimes, OpenWindow
from shared.layout_engine.transitions import alpha_at, is_open, offset_at
from tests.shared.layout_engine.samples import SAMPLE_DATA, arrange_sample
from tests.shared.layout_engine.test_clock import clock_element

# A clip cut from 10 s to 20 s of the source video.
CLIP = ClipTimes.from_seconds(10.0, 20.0)


def square(element_id: str, left: int = 100, top: int = 100, **fields) -> dict:
    """A 50×30 box with an id, its top-left corner at (left, top)."""
    return {
        "type": "box",
        "id": element_id,
        "background": "#141930",
        "width": "50px",
        "height": "30px",
        "place": {"x": f"{left}px", "y": f"{top}px"},
        **fields,
    }


def windows_of(element: dict, data: dict = SAMPLE_DATA, cut=(10.0, 20.0)) -> list[OpenWindow]:
    """The windows a top-level element (with id "mark") is on for in a clip."""
    arrangement = arrange_sample([{**element, "id": "mark"}], data, cut=cut)
    [placed] = arrangement.elements
    return placed.windows


# --- Moments and windows ---

# Each row: a window as a layout writes it, its (start, end) in
# microseconds of the source video (None = the clip's own edge), and why
# the row exists. The clip is cut 10–20 s; the sample's marks are the
# largada at 2 s and the speed at 6 s.
WINDOW_ROWS = [
    # No window written: the whole clip, with no test at either edge.
    pytest.param(None, (None, None), id="whole-clip-by-default"),
    # From a named mark to the end.
    pytest.param({"start": "marks.speed"}, (6_000_000, None), id="from-a-mark"),
    # A mark plus an offset in seconds.
    pytest.param(
        {"start": {"at": "marks.largada", "offset": 1.5}}, (3_500_000, None), id="mark-plus-offset"
    ),
    # "The last 5 s": the clip's end minus 5.
    pytest.param(
        {"start": {"at": "clip.end", "offset": -5}}, (15_000_000, None), id="last-five-seconds"
    ),
    # "Out after 8 s": an end, counted from the clip's start.
    pytest.param(
        {"end": {"at": "clip.start", "offset": 8}}, (None, 18_000_000), id="first-eight-seconds"
    ),
    # A list is "the first that exists": no result mark here, so the speed's.
    pytest.param(
        {"start": {"at": ["marks.result", "marks.speed", "clip.start"]}},
        (6_000_000, None),
        id="first-moment-that-exists",
    ),
    # When only the clip's start is left, it is the whole clip again.
    pytest.param(
        {"start": {"at": ["marks.result", "clip.start"]}},
        (None, None),
        id="falls-back-to-the-start",
    ),
]


@pytest.mark.parametrize(("window", "expected_edges"), WINDOW_ROWS)
def test_a_window_runs_between_the_moments_it_names(window, expected_edges):
    # Arrange: a square with the row's window (or none).
    element = square("mark")
    if window is not None:
        element["windows"] = [window]

    # Act: work out its windows for the clip.
    [opened] = windows_of(element)

    # Assert: the edges the row expects.
    assert (opened.start_us, opened.end_us) == expected_edges, f"{window}"


def test_a_window_whose_moment_the_clip_does_not_have_never_opens():
    # Arrange: a square shown from a mark this clip does not have.
    element = square("mark", windows=[{"start": "marks.bandeirada"}])

    # Act: work out its windows, and the layers drawn.
    arrangement = arrange_sample([element])
    opened = arrangement.elements[0].windows

    # Assert: no window, so no layer at all.
    assert opened == [], "a missing moment opens nothing"
    assert draw_overlay(arrangement) == [], "and nothing is drawn for it"


def test_an_element_may_be_on_for_several_windows():
    # Arrange: the lower third out after 3 s and back for the last 2 s.
    element = square(
        "mark",
        windows=[
            {"end": {"at": "clip.start", "offset": 3}},
            {"start": {"at": "clip.end", "offset": -2}},
        ],
    )

    # Act: work out its windows.
    first, second = windows_of(element)

    # Assert: 10–13 s, then 18–20 s of the source video.
    assert (first.start_us, first.end_us) == (None, 13_000_000)
    assert (second.start_us, second.end_us) == (18_000_000, None)


# Each row: a moment in microseconds of the source video, whether a window
# from 12.5 s to 15 s is open then, and why the row exists.
OPEN_ROWS = [
    pytest.param(12_499_999, False, id="a-microsecond-before-the-start"),
    # The start is included: the frame at the mark shows the element.
    pytest.param(12_500_000, True, id="at-the-start"),
    pytest.param(14_999_999, True, id="a-microsecond-before-the-end"),
    # The end is not: the frame at the end no longer shows it.
    pytest.param(15_000_000, False, id="at-the-end"),
]


@pytest.mark.parametrize(("moment_us", "expected"), OPEN_ROWS)
def test_a_window_is_open_from_its_start_up_to_but_not_at_its_end(moment_us, expected):
    # Arrange: a window from 12.5 s to 15 s.
    window = OpenWindow(start_us=12_500_000, end_us=15_000_000)

    # Act: ask whether it is open at the row's moment.
    opened = is_open(window, CLIP, moment_us)

    # Assert: the row's answer.
    assert opened is expected, f"at {moment_us} µs"


# --- Transitions ---

FADE = Arrival("fade", duration_us=1_000_000)
# A window from 12 s to 16 s that fades in over 1 s and out over 1 s.
FADING = OpenWindow(12_000_000, 16_000_000, enter=FADE, exit=FADE)

# Each row: a moment, the layer's alpha then, and why the row exists.
ALPHA_ROWS = [
    pytest.param(11_999_999, 0.0, id="before-the-window"),
    # A fade starts from nothing.
    pytest.param(12_000_000, 0.0, id="first-moment-of-the-fade-in"),
    pytest.param(12_500_000, 0.5, id="middle-of-the-fade-in"),
    pytest.param(13_000_000, 1.0, id="fade-in-done"),
    pytest.param(14_000_000, 1.0, id="fully-on"),
    pytest.param(15_500_000, 0.5, id="middle-of-the-fade-out"),
    pytest.param(16_000_000, 0.0, id="window-closed"),
]


@pytest.mark.parametrize(("moment_us", "expected_alpha"), ALPHA_ROWS)
def test_a_fade_takes_the_alpha_from_nothing_to_full_and_back(moment_us, expected_alpha):
    # Arrange: the fading window above.

    # Act: the layer's alpha at the row's moment.
    alpha = alpha_at([FADING], CLIP, moment_us)

    # Assert: the row's alpha.
    assert alpha == pytest.approx(expected_alpha), f"at {moment_us} µs"


def test_a_slide_arrives_from_behind_its_place_and_leaves_beyond_it():
    # Arrange: a window from 12 s to 16 s; the layer arrives moving up 40 px
    # over 1 s and leaves moving down 40 px over 1 s.
    arrive = Arrival("slide", 1_000_000, travel_x=0.0, travel_y=-40.0)
    leave = Arrival("slide", 1_000_000, travel_x=0.0, travel_y=40.0)
    window = OpenWindow(12_000_000, 16_000_000, enter=arrive, exit=leave)

    # Act: its offset at the start, half way in, once in, and half way out.
    at_start = offset_at([window], CLIP, 12_000_000)
    half_in = offset_at([window], CLIP, 12_500_000)
    in_place = offset_at([window], CLIP, 14_000_000)
    half_out = offset_at([window], CLIP, 15_500_000)

    # Assert: 40 px below its place, 20, on it, then 20 px below again.
    assert at_start == (0.0, 40.0), "it starts one travel behind (below, as it moves up)"
    assert half_in == (0.0, 20.0), "half way there"
    assert in_place == (0.0, 0.0), "on its place"
    assert half_out == (0.0, 20.0), "half way gone, moving down"


def test_ease_out_moves_fast_first_then_slows():
    # Arrange: a slide of 100 px to the right over 1 s, eased out.
    arrive = Arrival("slide", 1_000_000, travel_x=100.0, travel_y=0.0, easing="ease-out")
    window = OpenWindow(12_000_000, None, enter=arrive)

    # Act: where it is half way through the time.
    x, _ = offset_at([window], CLIP, 12_500_000)

    # Assert: three quarters of the way already (1 − (1 − 0.5)² = 0.75): 25 px to go.
    assert x == pytest.approx(-25.0), "eased out: most of the travel is done by half time"


def test_a_layout_transition_becomes_microseconds_and_scaled_pixels():
    # Arrange: a slide of 60 design pixels to the left over 0.4 s, on a 720-line output.
    element = square(
        "mark",
        windows=[
            {
                "start": "marks.speed",
                "enter": {
                    "type": "slide",
                    "duration": 0.4,
                    "direction": "left",
                    "distance": "60px",
                },
            }
        ],
    )

    # Act: work out its window at two thirds scale.
    arrangement = arrange_sample([element], frame=(1280, 720))
    [window] = arrangement.elements[0].windows

    # Assert: 400 000 µs, travelling 40 real pixels leftwards.
    assert window.enter.duration_us == 400_000
    assert (window.enter.travel_x, window.enter.travel_y) == pytest.approx((-40.0, 0.0))


# --- Layers ---


def layer_names(elements: list[dict], cut=(0.0, 100.0)) -> list[str]:
    """The names of the layers drawn for `elements`, in drawing order."""
    return [layer.name for layer in draw_overlay(arrange_sample(elements, cut=cut))]


def test_neighbours_on_for_the_same_windows_become_one_layer():
    # Arrange: two squares on for the whole clip, then two on from the speed mark.
    from_the_mark = [{"start": "marks.speed"}]
    elements = [
        square("name"),
        square("role", top=200),
        square("speed", top=300, windows=from_the_mark),
        square("unit", top=400, windows=from_the_mark),
    ]

    # Act: draw the layers.
    layers = draw_overlay(arrange_sample(elements))

    # Assert: two layers, each named after its first element.
    assert [layer.name for layer in layers] == ["name", "speed"], "four elements, two layers"
    assert layers[0].full_frame and not layers[1].full_frame


def test_merging_keeps_the_drawing_order():
    # Arrange: whole clip, from the mark, whole clip again: the last cannot
    # join the first without jumping over the one between them.
    elements = [
        square("under"),
        square("between", windows=[{"start": "marks.speed"}]),
        square("over"),
    ]

    # Act and assert: three layers, in the order written.
    assert layer_names(elements) == ["under", "between", "over"], "order beats fewer layers"


def test_an_element_with_a_transition_keeps_a_layer_of_its_own():
    # Arrange: two squares with the very same fading window.
    fading = [{"start": "marks.speed", "enter": {"type": "fade", "duration": 0.5}}]
    elements = [square("first", windows=fading), square("second", top=200, windows=fading)]

    # Act and assert: not merged: each fades as its own picture.
    assert layer_names(elements) == ["first", "second"]


def test_a_whole_clip_layer_is_the_whole_frame_and_a_timed_one_an_even_box():
    # Arrange: a whole-clip square, and one at an odd place (101, 203) from the speed mark.
    elements = [
        square("still"),
        square("timed", left=101, top=203, windows=[{"start": "marks.speed"}]),
    ]

    # Act: draw the layers.
    still, timed = draw_overlay(arrange_sample(elements))

    # Assert: the first is frame-sized at the corner; the second is the
    # smallest box with even edges around the 50×30 square.
    assert (still.position, still.image.size) == ((0, 0), (1920, 1080)), "the whole frame"
    assert timed.position == (100, 202), "moved out to even coordinates"
    assert timed.image.size == (52, 32), "and grown to an even size that still holds it"
    # 4:2:0 video keeps colour per 2×2 pixels: every edge must be even.
    assert all(value % 2 == 0 for value in (*timed.position, *timed.image.size))


def test_a_layers_picture_is_exactly_that_part_of_the_frame():
    # Arrange: the same square drawn on for the whole clip, and from a mark.
    whole = draw_overlay(arrange_sample([square("mark", 101, 203)]))[0]
    timed = draw_overlay(
        arrange_sample([square("mark", 101, 203, windows=[{"start": "marks.speed"}])])
    )[0]

    # Act: cut the timed layer's box out of the whole-frame picture.
    x, y = timed.position
    width, height = timed.image.size
    same_part = whole.image.crop((x, y, x + width, y + height))

    # Assert: pixel for pixel the same: timing never changes how a thing looks.
    assert timed.image.tobytes() == same_part.tobytes(), "the same pixels"


def test_a_clocks_digits_are_handed_to_ffmpeg_not_drawn():
    # Arrange: a pill with the clock in it, on from the largada.
    pill = {
        "type": "box",
        "id": "clock",
        "background": "#141930",
        "padding": "20px",
        "windows": [{"start": "marks.largada"}],
        "children": [clock_element()],
    }

    # Act: draw its layer.
    arrangement = arrange_sample([pill])
    [layer] = draw_overlay(arrangement)

    # Assert: the picture is only the pill (one colour), and the digits'
    # place, font and count are passed on.
    every_colour = layer.image.getcolors(maxcolors=100_000)
    colours = {colour for _count, colour in every_colour if colour[3] == 255}
    assert colours == {(0x14, 0x19, 0x30, 255)}, "no digits in the picture"
    [digits] = layer.clocks
    node = arrangement.find("stopwatch")
    assert digits.baseline == node.baselines[0], "where ffmpeg puts the baseline"
    assert digits.font_px == 80.0 and digits.font_path.name == "BebasNeue-Regular.ttf"
    assert (digits.face.start_us, digits.face.stop_units) == (2_000_000, 660)
