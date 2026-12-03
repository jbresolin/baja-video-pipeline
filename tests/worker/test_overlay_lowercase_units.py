"""The clock's and the speed's units in lowercase, in Roboto Condensed (LIVESTACK-76).

What this module is for: the overlay's face, Bebas Neue, has only
capitals, so the clock's "s" and the speed's "km/h" used to come out as
small capitals "S" and "KM/H". João picked a second font for the units
alone: Roboto Condensed, weight 500 (medium). The digits stay Bebas Neue;
the unit is written exactly as configured ("s", "km/h"), in the muted
colour, a little smaller than the digits.

What these tests prove:
  * the font file ships with the worker, with its licence beside it, and
    has every character the configured units use (so no empty boxes);
  * the clock's and the speed's units are laid out in that font, as
    typed (no capitals), at UNIT_FONT_SIZE_RATIO of the digits, and the
    pills are as wide as that font says;
  * what is drawn really is the lowercase letter: the unit's ink is about
    as tall as Roboto Condensed's x-height, much lower than a capital;
  * the digits are still Bebas Neue, for Pillow and for ffmpeg;
  * the result line under the lower third did not change: its time unit
    is still a small Bebas capital (out of scope, by the brief).

What they do not cover: the whole frames (the golden images in
test_overlay_clock.py and test_overlay_speed.py), the overlay preview in
the browser (tests/review_ui/test_lowercase_units_preview.py).
"""

from dataclasses import replace
from importlib import resources

import pytest
from fontTools.ttLib import TTFont

from tests.worker.overlay_golden import AVF_TEXT, CLOCK_66, CLOCK_TEXT
from worker import overlay_tokens as theme
from worker.overlay import lay_out_overlay
from worker.overlay_clock import (
    CLOCK_SIZE,
    THIN_SPACE_EM,
    UNIT_FONT_SIZE_RATIO,
    advance,
    clock_pill_width,
    draw_clock_pill,
    write_clock_pill,
)
from worker.overlay_result import result_runs
from worker.overlay_speed import SPEED_SIZE, draw_speed_pill
from worker.overlay_text import UNIT_SIZE_RATIO, font, unit_font

# Every unit the repository's configurations and examples use for a clock
# or a speed, as typed. Each one must be drawable.
CONFIGURED_UNITS = ["s", "seg", "km/h", "quilômetros/hora"]


def clock_layout_with_unit(unit):
    """The clock of car 26's second run, its unit set to `unit`, at 1920×1080."""
    clock = CLOCK_66.model_copy(update={"unit": unit})
    overlay = lay_out_overlay(replace(CLOCK_TEXT, clock=clock), frame_width=1920)
    return overlay.clock


def speed_layout_with_unit(unit):
    """The speed of car 1's AVF run, its unit set to `unit`, at 1920×1080."""
    speed = AVF_TEXT.speed.model_copy(update={"unit": unit})
    overlay = lay_out_overlay(replace(AVF_TEXT, speed=speed), frame_width=1920)
    return overlay.speed


def ink_height(image, colour):
    """How many pixel rows of `image` hold a pixel close to `colour` (the unit's ink)."""
    rows = set()
    for y in range(image.height):
        for x in range(image.width):
            red, green, blue, alpha = image.getpixel((x, y))
            close = all(
                abs(a - b) <= 40 for a, b in zip((red, green, blue), colour[:3], strict=True)
            )
            if close and alpha > 200:
                rows.add(y)
    return len(rows)


# --- The font file ---


def test_the_units_font_ships_with_the_worker_with_its_licence():
    # Arrange: the package the installer bundles as data (worker.overlay_theme).
    theme_files = resources.files("worker.overlay_theme")

    # Act: look for the font, its licence and where they came from.
    names = [
        "RobotoCondensed-Medium.ttf",
        "RobotoCondensed-LICENSE.txt",
        "RobotoCondensed-ORIGIN.md",
    ]
    present = {name: theme_files.joinpath(name).is_file() for name in names}

    # Assert: all three are there, and the licence is the font's own (the OFL).
    assert all(present.values()), f"the units' font must ship with its licence: {present}"
    licence = theme_files.joinpath("RobotoCondensed-LICENSE.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence, "the licence text must be the OFL 1.1"


def test_the_units_font_is_roboto_condensed_medium():
    # Arrange: the file the worker loads for units.
    font_file = TTFont(theme.unit_font_path())

    # Act: read its family name and weight from inside the file.
    family = font_file["name"].getDebugName(1)
    weight = font_file["OS/2"].usWeightClass

    # Assert: Roboto Condensed, weight 500 (medium), as João picked.
    assert family.startswith("Roboto Condensed"), (
        f"the units' font must be Roboto Condensed: {family}"
    )
    assert weight == 500, "the units must be drawn at weight 500"


# Each row: characters the units may use, and why the row exists.
CHARACTER_ROWS = [
    # The units configured today (clock "s", "seg"; speed "km/h", "quilômetros/hora").
    pytest.param("".join(CONFIGURED_UNITS), id="configured-units"),
    # Any other unit in plain lowercase letters (a new prova's "m", "min", "rpm").
    pytest.param("abcdefghijklmnopqrstuvwxyz", id="lowercase-letters"),
    # Units in capitals still work, typed so on purpose ("S", "RPM").
    pytest.param("ABCDEFGHIJKLMNOPQRSTUVWXYZ", id="capitals"),
    # Portuguese accents, for a unit written as a word ("ç", "ã", "ê").
    pytest.param("áàâãéêíóôõúç", id="portuguese-accents"),
    # Signs a unit may carry ("m/s", "%", "°").
    pytest.param("/%°.", id="signs"),
]


@pytest.mark.parametrize("characters", CHARACTER_ROWS)
def test_the_units_font_has_every_character_a_unit_uses(characters):
    # Arrange: the characters of the row (in the parametrize list above).

    # Act: read which characters the units' font has.
    characters_in_font = TTFont(theme.unit_font_path()).getBestCmap()

    # Assert: every one is there, so none is drawn as an empty box.
    missing = sorted(char for char in characters if ord(char) not in characters_in_font)
    assert missing == [], f"the units' font must have every character; missing {missing}"


# --- The clock's unit ---


@pytest.mark.parametrize("unit", ["s", "seg", "S"])
def test_the_clocks_unit_is_written_as_configured(unit):
    # Arrange: car 26's clock with the unit typed as in the parametrize row.

    # Act: lay the clock out as the worker does before drawing it.
    layout = clock_layout_with_unit(unit)

    # Assert: the unit exactly as typed, no longer turned into capitals.
    assert layout.unit_text == unit, f"the unit {unit!r} must be drawn as configured"


def test_the_clocks_unit_is_a_little_smaller_than_its_digits():
    # Arrange: the size the worker draws the clock at (80 px digits).
    digits_px = CLOCK_SIZE.font_px

    # Act: read the unit's size in that clock.
    unit_px = CLOCK_SIZE.unit_font_px

    # Assert: UNIT_FONT_SIZE_RATIO (0.7) of the digits: 56 px for an 80 px clock.
    assert UNIT_FONT_SIZE_RATIO == 0.7, "the proposed ratio, for João to judge on the golden images"
    assert unit_px == pytest.approx(digits_px * UNIT_FONT_SIZE_RATIO), "unit at 0.7 of the digits"
    assert unit_px == pytest.approx(56), "an 80 px clock has a 56 px unit"


def test_the_clock_pill_is_as_wide_as_roboto_condensed_says_its_unit_is():
    # Arrange: the 66,0 clock with its "s", and the widths of each part.
    digits = 3 * advance("0", 80) + advance(",", 80)
    unit = THIN_SPACE_EM * 80 + unit_font(56).getlength("s")
    padding = 2 * CLOCK_SIZE.padding_px

    # Act: ask the worker how wide the pill is.
    width = clock_pill_width(CLOCK_66)

    # Assert: padding, the Bebas digits, the thin space and Roboto's "s".
    assert width == pytest.approx(padding + digits + unit), "the pill must fit the lowercase unit"


def test_the_drawn_clock_unit_is_a_lowercase_letter():
    # Arrange: the clock pill with its "s" (no digits: ffmpeg writes those).
    layout = clock_layout_with_unit("s")
    pill = draw_clock_pill(layout)
    unit_box = (
        int(layout.unit_left - layout.region[0]),
        0,
        int(layout.left + layout.width - layout.region[0]),
        pill.height,
    )

    # Act: measure how tall the muted ink of the unit is.
    height = ink_height(pill.crop(unit_box), theme.MUTED_TEXT_COLOUR)

    # Assert: about Roboto Condensed's x-height at 56 px (≈ 30 px), well
    # under a capital of the same size (≈ 40 px): it is the lowercase "s".
    metrics = TTFont(theme.unit_font_path())
    x_height = metrics["OS/2"].sxHeight / metrics["head"].unitsPerEm * 56
    capital = metrics["OS/2"].sCapHeight / metrics["head"].unitsPerEm * 56
    assert abs(height - x_height) <= 3, (
        f"the 's' must be x-height tall ({x_height:.1f}), got {height}"
    )
    assert height < capital - 5, "a capital 'S' would be much taller"


def test_the_digits_stay_bebas_neue_for_ffmpeg(tmp_path):
    # Arrange: the clock layout of car 26's second run.
    layout = clock_layout_with_unit("s")

    # Act: save the pill and get what ffmpeg is told to write the digits with.
    overlay = write_clock_pill(layout, CLOCK_66, cut_in_s=10.0, directory=tmp_path, stem="job")

    # Assert: the digits' font is Bebas Neue, not the units' font.
    assert str(overlay.font_path) == theme.font_path(), "ffmpeg must write the digits in Bebas Neue"
    assert str(overlay.font_path) != theme.unit_font_path(), "never in the units' font"


# --- The speed's unit ---


def test_the_speeds_unit_is_lowercase_in_roboto_at_the_same_ratio():
    # Arrange: car 1's AVF speed, "37,2 km/h".

    # Act: lay it out as the worker does.
    speed = speed_layout_with_unit("km/h")

    # Assert: "km/h" as typed, at 0.7 of the 56 px number (39.2 px).
    assert speed.unit_text == "km/h", "the speed's unit must stay lowercase"
    assert speed.unit_font_px == pytest.approx(SPEED_SIZE.font_px * UNIT_FONT_SIZE_RATIO)
    assert speed.unit_font_px == pytest.approx(39.2), "a 56 px number has a 39.2 px unit"


def test_the_speed_pill_is_as_wide_as_roboto_condensed_says_its_unit_is():
    # Arrange: the parts of "37,2 km/h" and the speed's padding.
    number = font(56).getlength("37,2")
    unit = THIN_SPACE_EM * 56 + unit_font(56 * UNIT_FONT_SIZE_RATIO).getlength("km/h")
    padding = 2 * SPEED_SIZE.padding_px

    # Act: lay the speed out.
    speed = speed_layout_with_unit("km/h")

    # Assert: padding, the Bebas number, the thin space and Roboto's "km/h".
    assert speed.width == pytest.approx(padding + number + unit), "the pill must fit 'km/h'"


def test_the_drawn_speed_unit_has_lowercase_letters():
    # Arrange: the speed pill with "km/h", and the area after the number.
    speed = speed_layout_with_unit("km/h")
    placed = draw_speed_pill(speed)
    region_x = speed.region[0]
    unit_box = (int(speed.unit_left - region_x), 0, int(speed.left + speed.width - region_x), 72)
    only_m_box = (
        int(speed.unit_left - region_x + unit_font(speed.unit_font_px).getlength("k")),
        0,
        int(speed.unit_left - region_x + unit_font(speed.unit_font_px).getlength("km")),
        72,
    )

    # Act: measure the ink of the whole unit and of its "m" alone.
    whole = ink_height(placed.image.crop(unit_box), theme.MUTED_TEXT_COLOUR)
    m_alone = ink_height(placed.image.crop(only_m_box), theme.MUTED_TEXT_COLOUR)

    # Assert: the "m" is clearly shorter than the "k" and "h" (a capital "M"
    # would be as tall as the "K" and "H"): lowercase letters are drawn.
    assert m_alone < whole - 6, f"the 'm' ({m_alone}) must be shorter than 'k'/'h' ({whole})"


# --- The result line did not change (out of scope) ---


def test_the_result_lines_time_unit_stays_a_small_bebas_capital():
    # Arrange: car 26's first Manobrabilidade result line with its time unit.
    line = "37,81 s"

    # Act: split it into the pill's runs, as the worker does before drawing.
    runs = result_runs(line)

    # Assert: the unit is still a capital at 65 % (drawn in Bebas Neue like
    # the whole line), not the clock's lowercase Roboto unit.
    assert [run.text for run in runs] == ["37,81 ", "S"], "the result line keeps its capitals"
    assert runs[1].size_ratio == UNIT_SIZE_RATIO == 0.65, "and its small-capital unit"
