"""The time's unit in the result line, lowercase in Roboto Condensed (LIVESTACK-78).

What this module is for: the result pill under the lower third shows the
passagem's official result, e.g. "11,32 m" for a Tração run or
"66 s · 4 cones → 86 s" for Manobrabilidade. The overlay's face, Bebas
Neue, has only capitals, so the whole line is set in capitals. Before
this change the time's unit was capitalised with the rest ("11,32 M").
Now the unit (the word right after the time's number, in the first part
and after the "→") is taken from the line *before* the capitals and drawn
exactly as typed, in the units' font (Roboto Condensed Medium, the
clock's unit font since LIVESTACK-76), smaller and muted. Everything else
stays Bebas capitals.

What these tests prove:
  * splitting the line keeps the unit's case ("m", "s", "seg"; a unit
    typed "S" stays "S"), and capitalises everything else;
  * only a time's unit gets the units' font: penalty words ("4 CONES"),
    verdict words ("PASSOU") and a time without a unit do not;
  * the unit is measured and drawn in Roboto Condensed at UNIT_SIZE_RATIO
    of the line, muted, on the line's baseline: its ink is as tall as a
    lowercase letter, not a capital.

What they do not cover: the whole picture (the golden images in
test_overlay_result.py and test_overlay_clock.py), the overlay preview in
the browser (tests/review_ui/test_result_unit_preview.py).
"""

import pytest
from fontTools.ttLib import TTFont
from PIL import Image

from shared.layout_engine.text_fit import run_width, runs_width
from tests.worker import overlay_theme_values as theme
from tests.worker.overlay_parts import (
    font,
    in_unit_font,
    is_muted,
    render_result_alone,
    result_runs,
    shown_text,
    tracking_em,
    unit_font,
)
from tests.worker.overlay_theme_values import UNIT_SIZE_RATIO
from tests.worker.test_overlay_lowercase_units import ink_height

# Each row: the line as the orchestrator sends it, the runs' texts, the runs drawn
# in the units' font, and why the row exists.
SPLIT_ROWS = [
    # João's example: a Tração distance, its unit "m" must stay lowercase.
    pytest.param("11,32 m", ["11,32 ", "m"], ["m"], id="tracao-distance"),
    # A clean Manobrabilidade time: the plain "s".
    pytest.param("66 s", ["66 ", "s"], ["s"], id="clean-time"),
    # Penalties: both times keep their "s"; the cones are capitals as before.
    pytest.param(
        "45,67 s · 3 cones → 70,67 s",
        ["45,67 ", "s", "·", "3 CONES", "→", "70,67 ", "s"],
        ["s", "s"],
        id="time-cones-corrected-time",
    ),
    # A longer unit typed as a word.
    pytest.param("66,5 seg", ["66,5 ", "seg"], ["seg"], id="unit-as-a-word"),
    # A unit typed in capitals on purpose is drawn as typed too.
    pytest.param("66 S", ["66 ", "S"], ["S"], id="unit-typed-in-capitals"),
    # A time without a unit: one run, nothing to keep.
    pytest.param("66", ["66"], [], id="no-unit"),
    # A Suspensão verdict line: no time, so no unit; all capitals.
    pytest.param("Não passou · 2 cones", ["NÃO PASSOU", "·", "2 CONES"], [], id="verdict-line"),
]


@pytest.mark.parametrize(("line", "expected_texts", "expected_units"), SPLIT_ROWS)
def test_the_split_keeps_the_units_case_and_capitalises_the_rest(
    line, expected_texts, expected_units
):
    # Arrange: the line exactly as the orchestrator sends it (in the parametrize row).

    # Act: split it into the pill's text runs, as the worker does before drawing.
    runs = result_runs(line)

    # Assert: the unit as typed, every other word in capitals.
    texts = [shown_text(run) for run in runs]
    assert texts == expected_texts, f"{line!r} must keep its unit as typed: got {texts}"


@pytest.mark.parametrize(("line", "expected_texts", "expected_units"), SPLIT_ROWS)
def test_only_a_times_unit_is_drawn_in_the_units_font(line, expected_texts, expected_units):
    # Arrange: the line and its expected units (in the parametrize row).

    # Act: split the line and keep the runs marked for the units' font.
    runs = result_runs(line)
    drawn_in_unit_font = [run.text for run in runs if in_unit_font(run)]

    # Assert: exactly the times' units; never the cones, a verdict or a number.
    assert drawn_in_unit_font == expected_units, f"in {line!r} only the units use Roboto Condensed"


def test_the_unit_is_smaller_muted_and_without_the_lines_letter_spacing():
    # Arrange: a Tração result line.
    line = "11,32 m"

    # Act: split it into runs.
    number, unit = result_runs(line)

    # Assert: the number is the line's normal Bebas text; the unit is at
    # UNIT_SIZE_RATIO (0.75), muted and untracked, like the clock's unit.
    assert UNIT_SIZE_RATIO == 0.75, "the proposed ratio, for João to judge on the golden images"
    assert (number.size_ratio, is_muted(number), in_unit_font(number)) == (1.0, False, False), (
        "the number stays full-size Bebas Neue in the text colour"
    )
    assert unit.size_ratio == UNIT_SIZE_RATIO, "the unit is drawn at 0.75 of the line"
    assert is_muted(unit), "the unit is muted, like the clock's"
    assert tracking_em(unit) == 0.0, "the unit has no letter-spacing, like the clock's"


def test_the_unit_is_measured_in_the_units_font():
    # Arrange: the runs of "11,32 m" and the line's 30 px size.
    number, unit = result_runs("11,32 m")
    line_px = theme.RESULT_FONT_PX

    # Act: ask how wide the unit run is.
    width = run_width(unit, line_px, 1.0)

    # Assert: as wide as Roboto Condensed says "m" is at 0.75 × 30 px,
    # not as wide as a Bebas "m" (the pill is sized to what is drawn).
    roboto_m = unit_font(line_px * UNIT_SIZE_RATIO).getlength("m")
    bebas_m = font(line_px * UNIT_SIZE_RATIO).getlength("m")
    assert width == pytest.approx(roboto_m), "the unit's width comes from Roboto Condensed"
    assert abs(roboto_m - bebas_m) > 1, "the two fonts really give different widths"


def draw_result_line_alone(line: str) -> tuple[Image.Image, float]:
    """The result pill for `line` alone on a 1920×1080 overlay, and where its last unit starts."""
    runs = result_runs(line)
    image = render_result_alone(line)
    unit_left = 96 + theme.RESULT_PILL_PADDING_PX + runs_width(runs[:-1], 30, 1.0)
    return image, unit_left


def test_the_drawn_unit_is_a_lowercase_letter_in_the_muted_colour():
    # Arrange: the pill "11,32 m"; the box from the "m" to the pill's right
    # edge, over the pill's height (the result pill spans y 943 to 982).
    image, unit_left = draw_result_line_alone("11,32 m")
    unit_px = theme.RESULT_FONT_PX * UNIT_SIZE_RATIO
    unit_box = (int(unit_left), 943, int(unit_left + unit_font(unit_px).getlength("m")) + 2, 983)

    # Act: measure how tall the muted ink in that box is.
    height = ink_height(image.crop(unit_box), theme.MUTED_TEXT_COLOUR)

    # Assert: about Roboto Condensed's x-height at 22.5 px (≈ 12 px), well
    # under its capital (≈ 16 px): it is the lowercase "m", drawn muted.
    metrics = TTFont(theme.unit_font_path())
    x_height = metrics["OS/2"].sxHeight / metrics["head"].unitsPerEm * unit_px
    capital = metrics["OS/2"].sCapHeight / metrics["head"].unitsPerEm * unit_px
    assert abs(height - x_height) <= 2, f"the 'm' must be x-height tall ({x_height:.1f}): {height}"
    assert height < capital - 3, f"a capital 'M' ({capital:.1f}) would be taller than {height}"


def test_the_number_before_the_unit_is_still_bebas_neue_in_the_text_colour():
    # Arrange: the pill "11,32 m"; the box over its first digits, "11"
    # (not the comma, which hangs below the baseline).
    image, _unit_left = draw_result_line_alone("11,32 m")
    number_left = 96 + theme.RESULT_PILL_PADDING_PX
    number_box = (number_left, 943, int(number_left + font(30).getlength("11")), 983)

    # Act: measure how tall the text-coloured ink of the number is.
    height = ink_height(image.crop(number_box), theme.TEXT_COLOUR)

    # Assert: Bebas Neue's digits at 30 px are 0.70 em tall (21 px).
    assert abs(height - 0.70 * 30) <= 2, f"the number must be Bebas digits, 21 px tall: {height}"
