"""The clock: what it counts at a moment, how the count is written, how wide its box is.

What this module is for: the clock is the one element that changes every
frame. shared.layout_engine.clock_face holds its rule (count up or down
from a start moment, in whole microseconds, stopping at a count or at a
moment) and its formats; shared.layout_engine.ffmpeg_clock writes the
same rule as an ffmpeg expression (checked frame by frame with the real
ffmpeg in test_clock_and_windows_real_ffmpeg.py).

What these tests prove:
  * counting up agrees with shared.pass_clock on every vector of
    tests/fixtures/pass_clock/vectors.json (the file that holds Python,
    JavaScript and ffmpeg together);
  * counting down, freezing at a count and at a moment, and a clock that
    never stops;
  * every format: decimals, separator, minutes always / past 60 s,
    leading zeros;
  * the box is sized once for the widest count, digit slots all as wide
    as a "0", and the digits end before the last slot's spacing;
  * a clock whose start the clip does not have is hidden, and its moments
    ("clock.freeze") are there for windows to use.

What they do not cover: the pixels ffmpeg writes (the real-ffmpeg tests).
"""

import json
from pathlib import Path

import pytest

from shared.layout_engine.clock_face import (
    ClockFace,
    clock_text,
    clock_units_at,
    freeze_moment_us,
)
from shared.layout_engine.fonts import load_font
from shared.layout_engine.place import clock_text_right
from shared.pass_clock import microseconds
from tests.shared.layout_engine.samples import (
    DISPLAY_FONT,
    SAMPLE_DATA,
    arrange_sample,
    box_element,
)

VECTORS_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "pass_clock" / "vectors.json"
CLOCK_VECTORS = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))["cases"]


def a_face(**changes) -> ClockFace:
    """A clock counting tenths up from 2 s of the source video to 66,0."""
    fields = {
        "counts": "up",
        "decimals": 1,
        "start_us": 2_000_000,
        "from_units": 0,
        "stop_units": 660,
        "separator": ",",
        "minutes": "never",
        "whole_digits": 1,
        "sized_for_units": 660,
    }
    fields.update(changes)
    return ClockFace(**fields)


def clock_element(**fields) -> dict:
    """A clock element like the first layout's: tenths up from the largada to the official time."""
    element = {
        "type": "clock",
        "id": "stopwatch",
        "font": "display",
        "font_size": "80px",
        "color": "#ffffff",
        "letter_spacing": "0.02em",
        "start": "marks.largada",
        "freeze": {"units": {"bind": "clock.official_units"}},
        "decimals": {"bind": "clock.decimals"},
    }
    element.update(fields)
    return element


# --- What it counts ---


@pytest.mark.parametrize("case", CLOCK_VECTORS, ids=lambda case: case["why"])
def test_counting_up_agrees_with_the_pass_clock_vectors(case):
    # Arrange: one moment of a run from the vectors file: the raw time, the
    # largada, the official time and the decimals.
    face = a_face(
        decimals=case["decimals"],
        start_us=microseconds(case["largada_s"]),
        stop_units=case["official_units"],
    )
    moment_us = microseconds(case["time_s"])

    # Act: what the engine's clock is written as at that moment. Before the
    # largada the vectors expect no clock; the engine's clock is simply
    # not on then (its window), so only moments from the largada on are compared.
    text = clock_text(face, clock_units_at(face, moment_us))

    # Assert: the text the file expects.
    if case["text"] is not None:
        assert text == case["text"], f"the engine's clock must agree for: {case['why']}"
    else:
        assert moment_us < face.start_us, "the vector is before the largada"


# Each row: a moment in seconds after the start, the count a clock going
# down from 30,0 shows, and why the row exists.
COUNT_DOWN_ROWS = [
    # At the start it shows where it starts from.
    pytest.param(0.0, 300, id="at-the-start"),
    # Before the start too: it waits on its first value.
    pytest.param(-1.0, 300, id="before-the-start"),
    # A tenth is gone only once a whole tenth has passed (rounded down).
    pytest.param(0.099999, 300, id="just-under-a-tenth"),
    pytest.param(0.1, 299, id="one-tenth-later"),
    pytest.param(12.34, 177, id="mid-way"),
    # It reaches zero and stays there.
    pytest.param(30.0, 0, id="at-zero"),
    pytest.param(45.0, 0, id="after-zero"),
]


@pytest.mark.parametrize(("seconds_after_start", "expected_units"), COUNT_DOWN_ROWS)
def test_counting_down_goes_from_its_start_value_to_zero(seconds_after_start, expected_units):
    # Arrange: a clock going down from 30,0 (300 tenths), with no other stop.
    face = a_face(counts="down", from_units=300, stop_units=None)
    moment_us = face.start_us + round(seconds_after_start * 1_000_000)

    # Act: ask what it counts then.
    units = clock_units_at(face, moment_us)

    # Assert: the row's count.
    assert units == expected_units, f"{seconds_after_start} s after the start"


def test_a_count_down_may_stop_above_zero():
    # Arrange: down from 30,0, stopping at 10,0.
    face = a_face(counts="down", from_units=300, stop_units=100)

    # Act: long after it should have stopped, and when it stops.
    late = clock_units_at(face, face.start_us + 60_000_000)
    stop_moment = freeze_moment_us(face)

    # Assert: it holds 10,0 from 20 s after the start on.
    assert late == 100, "never below its stop count"
    assert stop_moment == face.start_us + 20_000_000, "200 tenths after the start"


def test_a_clock_without_a_stop_runs_on():
    # Arrange: a clock counting up with no freeze.
    face = a_face(stop_units=None)

    # Act: an hour after the start.
    units = clock_units_at(face, face.start_us + 3_600_000_000)

    # Assert: 36 000 tenths, and it has no freeze moment.
    assert units == 36_000, "nothing stops it"
    assert freeze_moment_us(face) is None, "so there is no moment it freezes at"


def test_the_freeze_moment_is_exact_in_whole_microseconds():
    # Arrange: 66,0 with one decimal, started at 12.345 s.
    face = a_face(start_us=12_345_000)

    # Act: when it freezes, and what it shows one microsecond before and at it.
    freeze_us = freeze_moment_us(face)
    before, at = clock_units_at(face, freeze_us - 1), clock_units_at(face, freeze_us)

    # Assert: 66 s later to the microsecond: 65,9 until then, 66,0 from then.
    assert freeze_us == 78_345_000, "the largada plus 66 000 000 µs"
    assert (before, at) == (659, 660), "the count reaches its stop exactly at that moment"


# --- How it is written ---

# Each row: format fields, a count in tenths, the text, and why the row exists.
FORMAT_ROWS = [
    # Today's clock: seconds, a decimal comma, one decimal.
    pytest.param({}, 660, "66,0", id="seconds-and-a-comma"),
    # No leading zero by default.
    pytest.param({}, 5, "0,5", id="under-a-second"),
    # Past a minute it stays in seconds unless asked otherwise.
    pytest.param({}, 753, "75,3", id="seconds-past-a-minute"),
    # Another separator.
    pytest.param({"separator": "."}, 660, "66.0", id="decimal-point"),
    # Minutes always: seconds are two digits.
    pytest.param({"minutes": "always"}, 753, "1:15,3", id="minutes"),
    pytest.param({"minutes": "always"}, 99, "0:09,9", id="minutes-under-ten-seconds"),
    # Minutes only from 60 s on.
    pytest.param({"minutes": "past-60s"}, 599, "59,9", id="just-under-a-minute"),
    pytest.param({"minutes": "past-60s"}, 600, "1:00,0", id="exactly-a-minute"),
    # Leading zeros up to two whole digits.
    pytest.param({"whole_digits": 2}, 99, "09,9", id="leading-zero"),
    pytest.param(
        {"whole_digits": 2, "minutes": "always"}, 753, "01:15,3", id="leading-zero-minutes"
    ),
]


@pytest.mark.parametrize(("format_fields", "units", "expected"), FORMAT_ROWS)
def test_each_format_writes_the_count_as_it_says(format_fields, units, expected):
    # Arrange: a clock of tenths with the row's format.
    face = a_face(**format_fields)

    # Act: write the count.
    text = clock_text(face, units)

    # Assert: the row's text.
    assert text == expected, f"{units} tenths with {format_fields}"


def test_decimals_are_zero_padded_and_whole_seconds_have_no_separator():
    # Arrange: a clock of hundredths and one of whole seconds.
    hundredths, whole = a_face(decimals=2), a_face(decimals=0)

    # Act: write 5 hundredths and 66 seconds.
    small, seconds = clock_text(hundredths, 5), clock_text(whole, 66)

    # Assert: "0,05" and plain "66".
    assert (small, seconds) == ("0,05", "66"), "padded decimals; no separator without them"


# --- The element: its size, its place, its moments ---


def test_the_clock_is_sized_once_for_its_widest_count():
    # Arrange: the first layout's kind of clock, official time 66,0.
    # Act: arrange it.
    node = arrange_sample([clock_element()]).find("stopwatch")

    # Assert: three digit slots and a comma slot: each a "0" (or the comma)
    # plus the 0.02em spacing (1.6 px at 80 px).
    font = load_font(DISPLAY_FONT, 80)
    digit_slot = font.getlength("0") + 1.6
    comma_slot = font.getlength(",") + 1.6
    assert node.width == pytest.approx(3 * digit_slot + comma_slot), "sized for 66,0"
    # And the digits end before the spacing kept after the last one.
    assert clock_text_right(node) == pytest.approx(node.right - 1.6), "right-aligned digits"


def test_a_shorter_official_time_makes_a_narrower_clock():
    # Arrange: the same clock for an official time of 9,5 (one whole digit).
    short_run = {**SAMPLE_DATA, "clock": {"official_units": 95, "decimals": 1}}

    # Act: arrange both.
    wide = arrange_sample([clock_element()]).find("stopwatch")
    narrow = arrange_sample([clock_element()], short_run).find("stopwatch")

    # Assert: one digit slot narrower.
    slot = load_font(DISPLAY_FONT, 80).getlength("0") + 1.6
    assert wide.width - narrow.width == pytest.approx(slot), "one digit fewer"


def test_minutes_make_room_for_the_colon():
    # Arrange: the clock written with minutes ("1:06,0").
    element = clock_element(format={"minutes": "always"})

    # Act: arrange it.
    node = arrange_sample([element]).find("stopwatch")

    # Assert: four digit slots, the colon and the comma.
    font = load_font(DISPLAY_FONT, 80)
    slots = 4 * (font.getlength("0") + 1.6) + (font.getlength(":") + 1.6)
    assert node.width == pytest.approx(slots + font.getlength(",") + 1.6), "1:06,0"


def test_a_clock_whose_start_the_clip_does_not_have_is_hidden_with_its_box():
    # Arrange: a pill around the clock, for a clip without a largada mark.
    pill = box_element([clock_element()], id="pill")
    no_largada = {**SAMPLE_DATA, "marks": {}}

    # Act: arrange it.
    arrangement = arrange_sample([pill], no_largada)

    # Assert: no clock and no empty pill.
    assert arrangement.find("stopwatch") is None, "no start moment: no clock"
    assert arrangement.find("pill") is None, "and the pill around it closes"


def test_a_clocks_freeze_can_be_a_moment_instead_of_a_count():
    # Arrange: a clock that stops at the speed mark (6 s; the largada is at 2 s).
    element = clock_element(freeze={"at": "marks.speed"}, sized_for_units=999)

    # Act: arrange it and ask what it shows long after.
    face = arrange_sample([element]).find("stopwatch").face
    late = clock_units_at(face, 60_000_000)

    # Assert: it stopped on what it showed at 6 s: 4,0.
    assert late == 40, "4 s after the largada, in tenths"


def test_a_window_can_wait_for_the_clocks_freeze():
    # Arrange: the clock, and a box on from the moment it freezes.
    result = {
        "type": "box",
        "id": "result",
        "background": "#141930",
        "width": "100px",
        "height": "40px",
        "windows": [{"start": "stopwatch.freeze"}],
    }

    # Act: arrange both for a clip cut from 0 to 100 s.
    arrangement = arrange_sample([clock_element(), result], cut=(0.0, 100.0))

    # Assert: the box's window opens 66 s after the largada at 2 s.
    [window] = next(p for p in arrangement.elements if p.node.id == "result").windows
    assert window.start_us == 68_000_000, "the largada plus the official time"
    assert window.end_us is None, "and it stays to the clip's end"
