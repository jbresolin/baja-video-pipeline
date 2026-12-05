"""The existing result pill draws Suspensão's verdict line unchanged (LIVESTACK-73).

What this module is for: the orchestrator now sends lines such as
"Passou · 1 cone" or "Não passou · 2 cones" in ProcessTask.pass_result_text
for the Suspensão obstacle provas. The brief says the worker must not
change: it already draws any line as text. These tests check that claim
against the worker's code as it is.

What these tests prove: a verdict line splits into a word, a muted "·"
and the cones, all at full size (no part is mistaken for a time with a
smaller unit); the overlay font has every character those lines use, so
nothing is drawn as an empty box.

What they do not cover: the pixels of the pill (the golden images in
test_overlay_result.py cover the pill's look for any line).
"""

import pytest
from fontTools.ttLib import TTFont

from tests.worker import overlay_theme_values as theme
from tests.worker.overlay_parts import is_muted, result_runs

# Each row: a line the orchestrator sends, the runs' texts, and why the row exists.
VERDICT_LINES = [
    # Passed with no cone: the word alone.
    pytest.param("Passou", ["PASSOU"], id="passed-clean"),
    # Passed with one cone: the word, a "·", the cone.
    pytest.param("Passou · 1 cone", ["PASSOU", "·", "1 CONE"], id="passed-1-cone"),
    # Not passed: two words with an accent, then the cones.
    pytest.param("Não passou · 2 cones", ["NÃO PASSOU", "·", "2 CONES"], id="not-passed-2-cones"),
]


@pytest.mark.parametrize(("line", "expected_texts"), VERDICT_LINES)
def test_a_verdict_line_becomes_words_and_a_separator(line, expected_texts):
    # Arrange: the line exactly as the orchestrator sends it (in the parametrize row).

    # Act: split it into the pill's text runs, as the worker does before drawing.
    runs = result_runs(line)

    # Assert: the words in capitals, the "·" muted, and every run full size.
    assert [run.text for run in runs] == expected_texts, f"{line!r} must split into words"
    muted = [run.text for run in runs if is_muted(run)]
    assert muted == ["·"] * expected_texts.count("·"), "only the '·' is muted"
    sizes = {run.size_ratio for run in runs}
    assert sizes == {1.0}, "no part is drawn smaller like a time's unit"


def test_the_overlay_font_has_every_character_of_the_verdict_lines():
    # Arrange: the characters of the lines above, in capitals as drawn.
    characters = set("PASSOU · 1 CONE NÃO PASSOU · 2 CONES")

    # Act: read which characters the worker's font has.
    characters_in_font = TTFont(theme.font_path()).getBestCmap()

    # Assert: every one is there, so none is drawn as an empty box.
    missing = sorted(char for char in characters if ord(char) not in characters_in_font)
    assert missing == [], f"the overlay font must have every character; missing {missing}"
