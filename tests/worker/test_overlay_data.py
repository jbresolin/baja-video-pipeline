"""From the process task to the engine's data document (worker.overlay_data).

Background for a beginner: the layout engine draws a clip's overlay from
two things: a layout (how it looks) and a data document (what it says).
The orchestrator still sends today's task fields (prova, car number,
team, a result line already written out, a clock, a speed);
worker.overlay_data turns them into the structured document the layout
binds to ("team.name", "result.parts", "marks.largada").

What these tests prove:
  * each task field lands in its place of the document, and blank texts
    are simply absent (the layout hides what is missing);
  * a general video carries its title, second line and prova, and never
    a car, passagem, result, clock or speed, whatever else the task has;
  * "Sem tarja" becomes video.lower_third false;
  * the marks: the largada and the speed's, and the result's only
    without a clock (with one, the result follows the clock);
  * the result line is split into parts: values with their unit as
    typed, words, "·" and "→", with none dangling or doubled.

What they do not cover: how the document is drawn (the layout's job:
the golden images and test_overlay*.py).
"""

from dataclasses import replace

import pytest

from shared.models import RenderClock, RenderSpeed
from worker.overlay_data import OverlayText, overlay_data
from worker.overlay_result_parts import result_parts

# Car 26 of an invented team on its second Manobrabilidade passagem.
CAR_26 = OverlayText(
    prova="Manobrabilidade",
    car_number=26,
    team_name="Saci Baja",
    passagem=2,
    show_pass=True,
    school_short="UNIFEI",
)
CLOCK = RenderClock(largada_s=12.345, official_units=660, decimals=1, unit="s")
SPEED = RenderSpeed(speed_mark_s=20.5, text="37,2", unit="km/h")


def test_a_cars_fields_land_in_their_places():
    # Arrange: car 26's overlay text, as the task gives it.

    # Act: build the data document.
    data = overlay_data(CAR_26)

    # Assert: team, prova and passagem, structured; nothing else.
    assert (data.team.number, data.team.name, data.team.school_short) == (26, "Saci Baja", "UNIFEI")
    assert data.prova.name == "Manobrabilidade"
    assert (data.passagem.number, data.passagem.show) == (2, True)
    assert (data.video.general, data.video.lower_third) == (False, True)
    assert (data.result, data.clock, data.speed, data.marks) == (None, None, None, {})


def test_texts_keep_their_letters_the_layout_decides_the_capitals():
    # Arrange: a team typed in mixed case with spaces around it.
    text = replace(CAR_26, team_name="  Saci Baja ")

    # Act: build the document.
    data = overlay_data(text)

    # Assert: trimmed, but not capitalised: "M" or "m" is the layout's choice.
    assert data.team.name == "Saci Baja", "formatting happens in the layout"


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_a_blank_text_is_no_text_at_all(blank):
    # Arrange: car 26 with its team, school, prova and result all blank this way.
    text = replace(CAR_26, team_name=blank, school_short=blank, prova=blank, pass_result=blank)

    # Act: build the document.
    data = overlay_data(text)

    # Assert: each is absent (None), so the layout hides its part.
    assert (data.team.name, data.team.school_short, data.prova.name) == (None, None, None)
    assert data.result is None, "no result line, no result"


def test_a_clock_and_a_speed_give_their_numbers_and_their_marks():
    # Arrange: car 26 with a clock and a speed.
    text = replace(CAR_26, clock=CLOCK, speed=SPEED)

    # Act: build the document.
    data = overlay_data(text)

    # Assert: the clock's numbers and unit, the speed as written, and where each starts.
    assert (data.clock.official_units, data.clock.decimals, data.clock.unit) == (660, 1, "s")
    assert (data.speed.text, data.speed.unit) == ("37,2", "km/h")
    assert data.marks == {"largada": 12.345, "speed": 20.5}, "marks are seconds of the raw video"


def test_an_empty_unit_is_no_unit():
    # Arrange: a clock and a speed configured without a unit.
    text = replace(
        CAR_26,
        clock=CLOCK.model_copy(update={"unit": ""}),
        speed=SPEED.model_copy(update={"unit": ""}),
    )

    # Act: build the document.
    data = overlay_data(text)

    # Assert: both units absent, so no thin space is drawn either.
    assert (data.clock.unit, data.speed.unit) == (None, None)


def test_the_results_mark_is_given_only_without_a_clock():
    # Arrange: a result line that starts at 6.2 s, alone and with a clock.
    timed = replace(CAR_26, pass_result="Passou · 1 cone", result_start_s=6.2)
    with_clock = replace(timed, clock=CLOCK)

    # Act: build both documents.
    alone, clocked = overlay_data(timed), overlay_data(with_clock)

    # Assert: its own mark alone; with a clock the result follows the
    # clock's stop instead (the layout's "clock-digits.freeze").
    assert alone.marks == {"result": 6.2}, "the result's own moment"
    assert "result" not in clocked.marks, "with a clock there is no result mark"
    assert alone.result.text == "Passou · 1 cone", "the whole line is kept too"


def test_a_start_without_a_line_gives_no_mark():
    # Arrange: a start but no result line (the orchestrator never sends this).
    text = replace(CAR_26, pass_result=None, result_start_s=6.2)

    # Act: build the document.
    data = overlay_data(text)

    # Assert: nothing to show, so nothing to time.
    assert data.result is None and data.marks == {}


def test_a_general_video_has_its_title_and_never_a_car():
    # Arrange: an interview that, by mistake, also carries a car's fields.
    text = replace(
        CAR_26,
        general_video=True,
        general_title=" Entrevista · Diretor de prova ",
        general_second_line="Organização Baja SAE Brasil",
        pass_result="66 s",
        clock=CLOCK,
        speed=SPEED,
    )

    # Act: build the document.
    data = overlay_data(text)

    # Assert: the title, the second line and the prova; no car's things at all.
    assert (data.video.general, data.video.title) == (True, "Entrevista · Diretor de prova")
    assert data.video.second_line == "Organização Baja SAE Brasil"
    assert data.prova.name == "Manobrabilidade", "the prova is the fallback for the second line"
    assert (data.team, data.passagem, data.result, data.clock, data.speed) == (None,) * 5
    assert data.marks == {}, "nothing is timed in a general video"


def test_sem_tarja_is_the_lower_third_switched_off():
    # Arrange: a general video the reviewer wants without any lower third.
    text = replace(CAR_26, general_video=True, general_title=None, lower_third=False)

    # Act: build the document.
    data = overlay_data(text)

    # Assert: the flag the layout's lower third looks at.
    assert data.video.lower_third is False


# Each row: a result line as the orchestrator writes it, its parts as
# (kind, number, unit, text), and why the row exists.
PART_ROWS = [
    # A clean run: one value.
    pytest.param("59 s", [("value", "59", "s", None)], id="clean-time"),
    # A decimal comma belongs to the number; the unit is kept as typed.
    pytest.param("11,32 m", [("value", "11,32", "m", None)], id="tracao-distance"),
    pytest.param("66,5 seg", [("value", "66,5", "seg", None)], id="unit-as-a-word"),
    pytest.param("66 S", [("value", "66", "S", None)], id="unit-typed-in-capitals"),
    # Penalties and the corrected time after the arrow.
    pytest.param(
        "66 s · 4 cones → 86 s",
        [
            ("value", "66", "s", None),
            ("separator", None, None, None),
            ("text", None, None, "4 cones"),
            ("arrow", None, None, None),
            ("value", "86", "s", None),
        ],
        id="time-cones-corrected-time",
    ),
    # A number without a unit is just text.
    pytest.param("66", [("text", None, None, "66")], id="no-unit"),
    # A Suspensão verdict: words, never a value.
    pytest.param(
        "Não passou · 2 cones",
        [
            ("text", None, None, "Não passou"),
            ("separator", None, None, None),
            ("text", None, None, "2 cones"),
        ],
        id="verdict-line",
    ),
    # Only the first part and the one after an arrow may be a value:
    # "4 cones" in the middle is words even though it starts with a digit.
    pytest.param(
        "Passou · 1 cone",
        [
            ("text", None, None, "Passou"),
            ("separator", None, None, None),
            ("text", None, None, "1 cone"),
        ],
        id="count-after-a-separator-is-text",
    ),
    # Doubled and dangling separators and arrows are dropped.
    pytest.param(
        "· 66 s · · 4 cones → → 86 s →",
        [
            ("value", "66", "s", None),
            ("separator", None, None, None),
            ("text", None, None, "4 cones"),
            ("arrow", None, None, None),
            ("value", "86", "s", None),
        ],
        id="doubled-and-dangling",
    ),
    # Nothing but separators is nothing.
    pytest.param(" · → ", [], id="only-separators"),
]


@pytest.mark.parametrize(("line", "expected"), PART_ROWS)
def test_the_result_line_is_split_into_its_parts(line, expected):
    # Arrange: the line exactly as the orchestrator sends it (in the parametrize row).

    # Act: split it.
    parts = result_parts(line)

    # Assert: the parts in reading order.
    found = [(part.kind, part.number, part.unit, part.text) for part in parts]
    assert found == expected, f"{line!r} must split into {expected}"
