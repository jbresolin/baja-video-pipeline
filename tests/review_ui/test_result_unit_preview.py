"""The overlay preview draws the result line's unit like the clip (LIVESTACK-78).

What this module is for: the job page's "Pré-visualizar overlay" and the
Settings page's pass-results preview draw the clip's overlay in HTML/CSS
(both through js/overlay_preview.js and css/overlay_preview.css). Since
LIVESTACK-78 the clip draws the result line's time unit as typed
("11,32 m", not "11,32 M"), in Roboto Condensed, muted, smaller than the
line. The previews must show the same, or the reviewer would judge a look
the clip does not have.

What these tests prove:
  * resultParts, which both previews use, keeps the unit as typed and
    capitalises everything else, for the same lines as the worker's tests;
  * for every one of those lines it picks exactly the units the worker
    draws in the units' font (the two splits agree);
  * the stylesheet draws the unit in Roboto Condensed 500, at the worker's
    UNIT_SIZE_RATIO of the line, muted, without letter-spacing.

What they do not cover: how a real browser renders it (there is no browser
test setup); the worker's drawing (tests/worker/test_overlay_result_unit.py).
"""

import json
import shutil
import subprocess

import pytest

from review_ui.templating import STATIC_DIR
from tests.worker.overlay_parts import in_unit_font, result_runs
from tests.worker.overlay_theme_values import UNIT_SIZE_RATIO

NODE_SCRIPT = """
globalThis.document = { getElementById: () => null };
const { resultParts } = await import(process.env.MODULE);
const lines = JSON.parse(process.env.LINES);
console.log(JSON.stringify(lines.map((line) => resultParts(line))));
"""

# Each row: the line as the orchestrator sends it, the parts the preview
# draws, and why the row exists.
PARTS_ROWS = [
    # João's example: a Tração distance, its unit "m" must stay lowercase.
    (
        "11,32 m",
        [{"text": "11,32", "kind": "words", "unit": "m"}],
    ),
    # A clean Manobrabilidade time: the plain "s".
    (
        "66 s",
        [{"text": "66", "kind": "words", "unit": "s"}],
    ),
    # Penalties: both times keep their "s"; the cones are capitals as before.
    (
        "45,67 s · 3 cones → 70,67 s",
        [
            {"text": "45,67", "kind": "words", "unit": "s"},
            {"text": "·", "kind": "separator"},
            {"text": "3 CONES", "kind": "words"},
            {"text": "→", "kind": "arrow"},
            {"text": "70,67", "kind": "words", "unit": "s"},
        ],
    ),
    # A unit typed in capitals on purpose is drawn as typed too.
    (
        "66 S",
        [{"text": "66", "kind": "words", "unit": "S"}],
    ),
    # A time without a unit: one part, no unit.
    (
        "66",
        [{"text": "66", "kind": "words"}],
    ),
    # A Suspensão verdict line: no time, so no unit; all capitals.
    (
        "Não passou · 2 cones",
        [
            {"text": "NÃO PASSOU", "kind": "words"},
            {"text": "·", "kind": "separator"},
            {"text": "2 CONES", "kind": "words"},
        ],
    ),
]


@pytest.fixture(scope="module")
def parts_per_line() -> dict[str, list[dict]]:
    """resultParts run in Node on every line of PARTS_ROWS, by line."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    lines = [line for line, _expected in PARTS_ROWS]
    finished = subprocess.run(
        [node, "--input-type=module", "-e", NODE_SCRIPT],
        env={
            "MODULE": (STATIC_DIR / "js" / "overlay_preview.js").as_uri(),
            "LINES": json.dumps(lines, ensure_ascii=False),
            "PATH": "",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr
    return dict(zip(lines, json.loads(finished.stdout), strict=True))


@pytest.mark.parametrize(("line", "expected_parts"), PARTS_ROWS)
def test_the_preview_keeps_the_units_case(parts_per_line, line, expected_parts):
    # Arrange: the line of the row, split by resultParts in Node (the fixture).

    # Act: take the parts the preview draws for it.
    parts = parts_per_line[line]

    # Assert: the unit as typed, every other word in capitals.
    assert parts == expected_parts, f"{line!r} must keep its unit as typed: got {parts}"


@pytest.mark.parametrize("line", [line for line, _expected in PARTS_ROWS])
def test_the_preview_and_the_worker_pick_the_same_units(parts_per_line, line):
    # Arrange: the units the worker draws in Roboto Condensed for this line.
    worker_units = [run.text for run in result_runs(line) if in_unit_font(run)]

    # Act: the units the preview draws for the same line.
    preview_units = [part["unit"] for part in parts_per_line[line] if "unit" in part]

    # Assert: the same units, in the same case, in the same order.
    assert preview_units == worker_units, f"{line!r}: the preview must split like the clip"


def test_the_result_lines_unit_is_drawn_like_the_clips():
    # Arrange: the preview's stylesheet, and the worker's ratio (0.75 of the line).
    css = (STATIC_DIR / "css" / "overlay_preview.css").read_text(encoding="utf-8")
    start = css.index(".overlay-preview .ovl-unit {")

    # Act: read the result line's unit rule.
    rule = css[start : css.index("}", start)]

    # Assert: Roboto Condensed 500, at the worker's ratio, muted, no tracking.
    assert "font-family: 'Roboto Condensed', sans-serif;" in rule, "the units' font"
    assert "font-weight: 500;" in rule, "at the clock's unit's weight"
    assert f"font-size: {UNIT_SIZE_RATIO}em;" in rule, "the worker's UNIT_SIZE_RATIO of the line"
    assert "color: var(--text-muted);" in rule, "muted, like the clip's unit"
    assert "letter-spacing: 0;" in rule, "without the line's letter-spacing"
