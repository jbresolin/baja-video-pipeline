"""Penalties when the display skips the empty attempts (orchestrator/domain/results_table.py).

What this module is for: the result line shows a run's penalties ("31 s ·
2 saídas de pista"). The penalty icons only exist in a cell's `display`
HTML, one line per attempt, and the time is in `raw`, one slot per
attempt. On the 2026 SU results, `raw` keeps a `null` for each attempt not
run, but `display` has no line for it: six slots, three lines. The lookup
used to pair line n with slot n only when the counts matched, so on these
pages every penalty was silently dropped (found 2026-12-03, from
Manobrabilidade, which has two kinds of penalty: cones and gates).

What these tests prove, on the real 26SU_MAN answer
(tests/fixtures/results_api/26SU_MAN.json):
  * each attempt's penalties come from its own display line, also after
    an empty slot and when the first slots are empty;
  * two kinds of penalty on one attempt are both named;
  * a clean attempt has none, an empty slot is "no result yet";
  * a display line whose number is not the attempt's number is never used
    (the time is shown without penalties rather than with another's);
  * the 2024 shape (a "---" line for an empty slot) still pairs by slot.

Not covered: the "rows" runs mode (one row per run has its own cell).
"""

import json
from pathlib import Path

import pytest

from orchestrator.domain.pass_results_config import parse_config
from orchestrator.domain.pass_text import build_pass_text
from orchestrator.domain.results_table import display_line_of_run, parse_table
from shared.models import PassResultProblem

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "results_api" / "26SU_MAN.json"

# The Manobrabilidade entry as João would set it: time in seconds with two
# decimals, penalties named, the corrected time after the arrow.
MAN_CONFIG = {
    "penalties": {
        "cone": {"one": "cone", "other": "cones"},
        "gate": {"one": "saída de pista", "other": "saídas de pista"},
    },
    "provas": {
        "MAN": {
            "result": {
                "column": "Tempo",
                "unit": "s",
                "decimals": 2,
                "penalties": True,
                "corrected_column": "Tempo Corrigido",
            }
        }
    },
}


def man_table() -> dict:
    """A fresh copy of the 26SU_MAN answer."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def result_line(table: dict, car_number: int, passagem: int):
    """What the clip's result line would say for that car's attempt."""
    parsed = parse_config(json.dumps(MAN_CONFIG, ensure_ascii=False))
    return build_pass_text(
        parse_table(table), parsed.provas["MAN"], parsed.penalties, car_number, passagem
    )


# Each row: car, attempt (passagem), and the line the clip must show.
LINES = [
    # Car 9, attempt 1: 2 gate penalties, the first line of its display.
    (9, 1, "31,79 s · 2 saídas de pista → 51,79 s"),
    # Car 9, attempt 2: a clean run right after a penalised one.
    (9, 2, "31,56 s"),
    # Car 14, attempt 3: slot 2 is empty, so this is display line 2, not 3.
    (14, 3, "37,50 s · 4 saídas de pista → 77,50 s"),
    # Car 14, attempt 6: the last line, 1 cone, after the empty slot.
    (14, 6, "35,32 s · 1 cone → 40,32 s"),
    # Car 14, attempt 4: clean, between two penalised attempts.
    (14, 4, "32,27 s"),
    # Car 7, attempt 4: the first three slots empty; display line 1.
    (7, 4, "31,16 s · 4 saídas de pista → 71,16 s"),
    # Car 7, attempt 5: 1 cone, display line 2.
    (7, 5, "34,45 s · 1 cone → 39,45 s"),
    # Car 2, attempt 1: both kinds on one attempt, in the display's order.
    (2, 1, "45,67 s · 3 cones, 1 saída de pista → 70,67 s"),
    # Car 3, attempt 3: no penalty anywhere in the car's cell.
    (3, 3, "34,82 s"),
]


@pytest.mark.parametrize(("car_number", "passagem", "expected"), LINES)
def test_each_attempt_shows_its_own_penalties(car_number, passagem, expected):
    # Arrange: the real 26SU Manobrabilidade answer.
    table = man_table()

    # Act: build the result line for that car's attempt.
    outcome = result_line(table, car_number, passagem)

    # Assert: the time, that attempt's penalties, and the corrected time.
    assert (outcome.text, outcome.problem) == (expected, None), (
        f"car {car_number}, attempt {passagem}: penalties must come from its own display line"
    )


def test_an_empty_slot_is_no_result_yet():
    # Arrange: car 14's second slot is null (no line in its display).
    table = man_table()

    # Act: build the line for that attempt.
    outcome = result_line(table, 14, 2)

    # Assert: nothing to show yet, not another attempt's time.
    assert outcome.problem == PassResultProblem.NO_RESULT_YET, "an empty slot has no result yet"
    assert outcome.text is None, "nothing is drawn for it"


def test_a_line_whose_number_is_not_the_attempts_is_not_used():
    # Arrange: car 14's display with the 4-gate line and the next one
    # swapped, so the line at the 3rd attempt's place reads 32.27.
    table = man_table()
    row = next(row for row in table["rows"] if row["team"]["number"] == 14)
    row["cells"][3]["display"] = (
        "34.58<br /> 32.27<br /> 37.5 (4<img class='gate'>)<br /> 32.21<br /> "
        "35.32 (1<img class='cone'>)"
    )

    # Act: build the line for attempt 3 (raw "37.5 (4 )").
    outcome = result_line(table, 14, 3)

    # Assert: the time is shown, without penalties rather than with the wrong ones.
    assert outcome.text == "37,50 s → 77,50 s", (
        "a display line that does not match the attempt's time must not lend its penalties"
    )


# The pairing rule on its own: runs (raw slots), display lines, the attempt,
# and the line expected.
PAIRING = [
    # 2024 shape: a "---" line for the empty slot, pairs by slot.
    (
        ["---", "37.26 (2 /1 )"],
        ["---", "37.26 (2<img class='cone'>)"],
        2,
        "37.26 (2<img class='cone'>)",
    ),
    # 2026 shape: the null skipped, attempt 3 is the 2nd line.
    (
        [34.58, None, "37.5 (4 )"],
        ["34.58", "37.5 (4<img class='gate'>)"],
        3,
        "37.5 (4<img class='gate'>)",
    ),
    # The asked slot is empty: no line.
    ([34.58, None, "37.5 (4 )"], ["34.58", "37.5 (4<img class='gate'>)"], 2, None),
    # Lines fit neither shape (one line missing): no line rather than a guess.
    ([34.58, 31.0, "37.5 (4 )"], ["34.58", "37.5 (4<img class='gate'>)"], 3, None),
    # Same count but the numbers disagree: no line.
    ([34.58, 31.0], ["34.58", "35.1 (1<img class='cone'>)"], 2, None),
    # The best attempt in bold still pairs (tags are not part of the number).
    ([51.79, 31.56], ["51.79", "<b>31.56</b>"], 2, "<b>31.56</b>"),
]


@pytest.mark.parametrize(("runs", "lines", "passagem", "expected"), PAIRING)
def test_the_pairing_rule(runs, lines, passagem, expected):
    # Arrange: the raw slots and display lines of one cell (from the row).

    # Act: pick the display line of that attempt.
    line = display_line_of_run(runs, lines, passagem)

    # Assert: the right line, or none when it cannot be told for sure.
    assert line == expected, f"attempt {passagem} of {runs} with lines {lines}"
