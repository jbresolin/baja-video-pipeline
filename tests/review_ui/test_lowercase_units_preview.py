"""The overlay preview draws the clock's and the speed's units like the clip (LIVESTACK-76).

What this module is for: the job page's "Pré-visualizar overlay" draws the
clip's overlay in HTML/CSS with the worker's own fonts. Since LIVESTACK-76
the clip writes the clock's "s" and the speed's "km/h" in lowercase, in
Roboto Condensed Medium at 0.7 of the digits (the digits stay Bebas Neue).
The preview must show the same, or the reviewer would judge a look the
clip does not have.

What these tests prove:
  * the review UI serves the very font file the worker draws with, and
    declares it (@font-face, family "Roboto Condensed", weight 500) in the
    tokens stylesheet scoped to the preview;
  * the preview's stylesheet draws both units in that font, at 0.7 of
    their digits, muted, and leaves the result line's unit as it was;
  * the script writes the unit as configured (no capitals).

What they do not cover: how a real browser renders it (there is no browser
test setup); the worker's drawing (tests/worker/test_overlay_lowercase_units.py).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from review_ui.overlay_preview import THEME_DIR, UNIT_FONT_FILE
from review_ui.templating import STATIC_DIR
from worker.overlay_clock import UNIT_FONT_SIZE_RATIO
from worker.overlay_tokens import unit_font_path


def css_rule(selector):
    """The declarations of one rule of css/overlay_preview.css, found by its selector."""
    css = (STATIC_DIR / "css" / "overlay_preview.css").read_text(encoding="utf-8")
    start = css.index(selector + " {")
    return css[start : css.index("}", start)]


def test_the_preview_serves_the_workers_units_font(ui):
    # Arrange: the font file the worker draws the units with.
    worker_font = Path(unit_font_path()).read_bytes()

    # Act: ask the review UI for its copy, as the browser does.
    response = ui.get(f"/review/overlay-theme/{UNIT_FONT_FILE}")

    # Assert: served as a font, the very same bytes (and the copy on disk too).
    assert response.status_code == 200, "the units' font must be served"
    assert response.headers["content-type"] == "font/ttf", "as a TrueType font"
    assert response.content == worker_font, "the preview must use the clip's own font"
    assert (THEME_DIR / UNIT_FONT_FILE).read_bytes() == worker_font, "the copy must be equal"


def test_the_tokens_stylesheet_declares_the_units_font(ui):
    # Arrange: nothing; the stylesheet is the one the job page links.

    # Act: fetch the scoped tokens stylesheet.
    css = ui.get("/review/overlay-theme/tokens.css").text

    # Assert: an @font-face for Roboto Condensed, weight 500, from the served file,
    # next to the Bebas Neue one the digits use.
    assert "font-family: 'Roboto Condensed';" in css, "the units' family must be declared"
    assert f"url('/review/overlay-theme/{UNIT_FONT_FILE}')" in css, "from the served file"
    assert "font-weight: 500;" in css, "at the weight João picked"
    assert "font-family: 'Bebas Neue';" in css, "the digits' face is still declared"


# Each row: the unit's rule, the variable holding its digits' size, and why it exists.
UNIT_RULES = [
    # The clock's "s", beside its 80 px digits.
    pytest.param(".overlay-preview .ovl-clock-unit", "--clock-size", id="clock-unit"),
    # The speed's "km/h", beside its 56 px number.
    pytest.param(".overlay-preview .ovl-speed-unit", "--speed-size", id="speed-unit"),
]


@pytest.mark.parametrize(("selector", "digits_size"), UNIT_RULES)
def test_each_unit_is_drawn_in_the_units_font_at_the_workers_ratio(selector, digits_size):
    # Arrange: the ratio the worker draws with (0.7 of the digits).
    ratio = UNIT_FONT_SIZE_RATIO

    # Act: read the unit's rule in the preview's stylesheet.
    rule = css_rule(selector)

    # Assert: Roboto Condensed 500, at the same ratio, muted, no letter-spacing.
    assert "font-family: 'Roboto Condensed', sans-serif;" in rule, f"{selector} font"
    assert "font-weight: 500;" in rule, f"{selector} weight"
    assert f"font-size: calc(var({digits_size}) * {ratio});" in rule, f"{selector} size"
    assert "color: var(--text-muted);" in rule, f"{selector} stays muted"
    assert "letter-spacing: 0;" in rule, f"{selector} has no tracking"


def test_the_result_lines_unit_is_unchanged():
    # Arrange: nothing; the result line is out of scope (it stays all Bebas Neue).

    # Act: read the result line's unit rule.
    rule = css_rule(".overlay-preview .ovl-unit")

    # Assert: still the small capital at 65 % of the line, in the line's own font.
    assert "font-size: 0.65em;" in rule, "the result line's unit keeps its size"
    assert "font-family" not in rule, "and its font (Bebas Neue, from the stage)"


NODE_SCRIPT = """
globalThis.document = { getElementById: () => null };
const { clockUnitText } = await import(process.env.MODULE);
const units = JSON.parse(process.env.UNITS);
console.log(JSON.stringify(units.map((unit) => clockUnitText(unit))));
"""

# Each row: a unit as the configuration holds it, what the preview writes, and why.
SCRIPT_ROWS = [
    # The clock's default: stays lowercase.
    ("s", "s"),
    # The speed's unit: stays lowercase, the slash kept.
    ("km/h", "km/h"),
    # Spaces typed around it are dropped, as the worker does.
    (" seg ", "seg"),
    # Typed in capitals on purpose: kept in capitals.
    ("S", "S"),
    # No unit configured: nothing.
    ("", ""),
    # A clock recorded before the unit existed: nothing.
    (None, ""),
]


def test_the_script_writes_each_unit_as_configured():
    # Arrange: Node, and the units of the table above.
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    units = [unit for unit, _expected in SCRIPT_ROWS]

    # Act: run clockUnitText on each, in Node.
    finished = subprocess.run(
        [node, "--input-type=module", "-e", NODE_SCRIPT],
        env={
            "MODULE": (STATIC_DIR / "js" / "overlay_preview.js").as_uri(),
            "UNITS": json.dumps(units),
            "PATH": "",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    # Assert: each unit exactly as the clip draws it.
    assert finished.returncode == 0, finished.stderr
    written = json.loads(finished.stdout)
    for (unit, expected), got in zip(SCRIPT_ROWS, written, strict=True):
        assert got == expected, f"the unit {unit!r} must be written as {expected!r}, got {got!r}"
