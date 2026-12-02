"""The result line of a Suspensão obstacle: passed / not passed and cones (LIVESTACK-73).

What this module is for: build_pass_text() (orchestrator/domain/pass_text.py)
makes the line burned into the clip. For a prova whose `result` block has
a `verdict`, the run's value is a word, maybe followed by a count in
brackets, and the line is the word's configured text and the count named
by `count`, zero left out:

    "SIM (0 )" → "Passou"
    "SIM (1 )" → "Passou · 1 cone"
    "NÃO (2 )" → "Não passou · 2 cones"

The same function serves the job page, "Testar", the render task, the
wait for the official result and the "clip no longer matches" check, so
testing it here covers what all of them show.

What these tests prove: the text for each kind of attempt in the real
2026 SU table (tests/fixtures/results_api/26SU_SUS.json); that an empty
slot and the usual "no result" texts mean "no result yet"; that a
passagem past the attempts is "no such run"; that a word not in the map,
or brackets without a whole number, give a clear problem naming what was
found instead of a crash; that case, accents and spaces do not matter.

What they do not cover: the configuration checks
(test_suspensao_verdict_config.py) and the job, "Testar", the hold and the
outdated flag through the API (test_suspensao_verdict_job.py).
"""

import copy
import json

import pytest

from orchestrator.domain.pass_results_config import parse_config
from orchestrator.domain.pass_text import build_pass_text
from orchestrator.domain.results_table import parse_table
from shared.models import PassResultProblem
from tests.orchestrator.suspensao_data import SUSPENSAO_CONFIG, set_attempt, suspensao_table


def line_for(table: dict, prova_id: str, car: int, passagem: int, config=SUSPENSAO_CONFIG):
    """The result line (or why there is none) for one car's passagem in one obstacle prova."""
    parsed = parse_config(json.dumps(config, ensure_ascii=False))
    return build_pass_text(
        parse_table(table), parsed.provas[prova_id], parsed.penalties, car, passagem
    )


# Each row: prova, car, passagem, the value in the table, the line, and why the row exists.
REAL_ATTEMPTS = [
    # Car 14's first attempt at obstacle 1: passed, touching one cone (singular).
    pytest.param("ST1", 14, 1, "SIM (1 )", "Passou · 1 cone", id="passed-with-1-cone"),
    # Its second attempt: passed with no cone, so the zero is left out.
    pytest.param("ST1", 14, 2, "SIM (0 )", "Passou", id="passed-clean"),
    # Car 11's first attempt at obstacle 1: not passed, two cones (plural).
    pytest.param("ST1", 11, 1, "NÃO (2 )", "Não passou · 2 cones", id="not-passed-2-cones"),
    # Car 14's second attempt at obstacle 2: not passed, no cone.
    pytest.param("ST2", 14, 2, "NÃO (0 )", "Não passou", id="not-passed-clean"),
    # Car 14's fourth attempt at obstacle 2: attempt n is passagem n, read as for times.
    pytest.param("ST2", 14, 4, "SIM (0 )", "Passou", id="fourth-attempt"),
    # Car 14's first attempt at obstacle 3: each obstacle reads its own column.
    pytest.param("ST3", 14, 1, "NÃO (1 )", "Não passou · 1 cone", id="obstacle-3"),
]


@pytest.mark.parametrize(("prova_id", "car", "passagem", "value", "expected"), REAL_ATTEMPTS)
def test_each_real_attempt_gives_its_line(prova_id, car, passagem, value, expected):
    # Arrange: the real 2026 SU table and the brief's configuration.
    table = suspensao_table()

    # Act: build the line for this car's passagem.
    outcome = line_for(table, prova_id, car, passagem)

    # Assert: the configured words, and the cones only when there are some.
    assert outcome.text == expected, f"{value!r} must read {expected!r}"
    assert outcome.problem is None, "a line, so no problem"


# Each row: prova, car, passagem, the problem, and why the row exists.
NO_LINE_CASES = [
    # Car 14's third attempt at obstacle 1 is a null slot: not run yet.
    pytest.param("ST1", 14, 3, PassResultProblem.NO_RESULT_YET, id="empty-slot"),
    # Car 1 has not run at all: every slot is null.
    pytest.param("ST1", 1, 1, PassResultProblem.NO_RESULT_YET, id="car-not-run-yet"),
    # Passagem 7 is past the six attempts the column holds.
    pytest.param("ST1", 14, 7, PassResultProblem.NO_SUCH_RUN, id="past-the-attempts"),
    # A car that is not in the table at all.
    pytest.param("ST1", 99, 1, PassResultProblem.CAR_NOT_IN_TABLE, id="car-not-in-table"),
]


@pytest.mark.parametrize(("prova_id", "car", "passagem", "problem"), NO_LINE_CASES)
def test_without_a_result_there_is_no_line_and_the_reason_is_given(
    prova_id, car, passagem, problem
):
    # Arrange: the real 2026 SU table.
    table = suspensao_table()

    # Act: build the line.
    outcome = line_for(table, prova_id, car, passagem)

    # Assert: no line, and the same reason a time result would give.
    assert outcome.text is None, "nothing may be burned in"
    assert outcome.problem == problem, f"the reason must be {problem}"


# Each row: a value the judges might write for car 14's first attempt, the
# line, and why the row exists.
WRITTEN_DIFFERENTLY = [
    # Without the accent, and in lower case: still "NÃO".
    pytest.param("nao (2 )", "Não passou · 2 cones", id="lower-case-no-accent"),
    # Mixed case.
    pytest.param("Sim (1 )", "Passou · 1 cone", id="mixed-case"),
    # Extra spaces around the word and inside the brackets.
    pytest.param("  sim   ( 3 ) ", "Passou · 3 cones", id="extra-spaces"),
    # No space before the brackets.
    pytest.param("NÃO(1)", "Não passou · 1 cone", id="no-space"),
    # No brackets at all: the word alone.
    pytest.param("SIM", "Passou", id="no-brackets"),
    # A two-digit count.
    pytest.param("NÃO (12 )", "Não passou · 12 cones", id="many-cones"),
    # A leading zero is still the number one.
    pytest.param("SIM (01 )", "Passou · 1 cone", id="leading-zero"),
]


@pytest.mark.parametrize(("value", "expected"), WRITTEN_DIFFERENTLY)
def test_case_accents_and_spaces_do_not_matter(value, expected):
    # Arrange: car 14's first attempt at obstacle 1 written this way.
    table = set_attempt(suspensao_table(), car_number=14, obstacle=1, attempt=1, value=value)

    # Act: build the line.
    outcome = line_for(table, "ST1", 14, 1)

    # Assert: the same line as the plain spelling would give.
    assert outcome.text == expected, f"{value!r} must read {expected!r}"


# Each row: a value meaning "nothing to show yet", and why the row exists.
NO_RESULT_VALUES = [
    # A dash: the attempt was not run (as in the time tables).
    pytest.param("-", id="dash"),
    # Three dashes, as older tables write it.
    pytest.param("---", id="three-dashes"),
    # An empty cell.
    pytest.param("", id="empty-text"),
    # Results hidden during the event.
    pytest.param("SPOILERS", id="spoilers"),
    # A question mark, also used to hide a value.
    pytest.param("?", id="question-mark"),
]


@pytest.mark.parametrize("value", NO_RESULT_VALUES)
def test_the_usual_no_result_texts_mean_no_result_yet(value):
    # Arrange: car 14's first attempt at obstacle 1 holding that text.
    table = set_attempt(suspensao_table(), car_number=14, obstacle=1, attempt=1, value=value)

    # Act: build the line.
    outcome = line_for(table, "ST1", 14, 1)

    # Assert: "no result yet", so a held render keeps waiting (design §38).
    assert outcome.text is None, "nothing may be burned in"
    assert outcome.problem == PassResultProblem.NO_RESULT_YET, "it means no result yet"


# Each row: a value that is not a configured word with a count, the words
# the problem's detail must contain, and why the row exists.
NOT_A_VERDICT_VALUES = [
    # A word nobody configured: the detail names it so the admin can add it.
    pytest.param("TALVEZ (1 )", "'TALVEZ'", id="unknown-word"),
    # A time in a verdict column (a wrong column configured).
    pytest.param("37.81", "'37.81'", id="a-time"),
    # Brackets that do not hold a whole number.
    pytest.param("SIM (x )", "'SIM (x )'", id="bad-count"),
    # Two counts, as a time with two kinds of penalties would have.
    pytest.param("SIM (1 /2 )", "'SIM (1 /2 )'", id="two-counts"),
    # Text after the brackets: not the shape the judges write.
    pytest.param("SIM (1 ) obs", "'SIM (1 ) obs'", id="text-after"),
    # A raw number (the API sends numbers as numbers).
    pytest.param(1, "1", id="raw-number"),
    # A list inside a run (never seen, but must not crash).
    pytest.param(["SIM"], "['SIM']", id="raw-list"),
]


@pytest.mark.parametrize(("value", "named"), NOT_A_VERDICT_VALUES)
def test_a_value_that_is_not_a_configured_word_is_a_clear_problem(value, named):
    # Arrange: car 14's first attempt at obstacle 1 holding that value.
    table = set_attempt(suspensao_table(), car_number=14, obstacle=1, attempt=1, value=value)

    # Act: build the line.
    outcome = line_for(table, "ST1", 14, 1)

    # Assert: no line, the new problem, and a detail saying what was found.
    assert outcome.text is None, "nothing may be burned in"
    assert outcome.problem == PassResultProblem.NOT_A_VERDICT, "the reason is 'not a verdict'"
    assert named in outcome.detail, f"the detail must show what was found ({named})"


def test_without_count_names_the_number_is_not_shown():
    # Arrange: the brief's configuration without "count".
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    del config["provas"]["ST1"]["result"]["count"]

    # Act: build the line for "NÃO (2 )" (car 11's first attempt).
    outcome = line_for(suspensao_table(), "ST1", 11, 1, config=config)

    # Assert: the word alone.
    assert outcome.text == "Não passou", "without count, the cones are not shown"


def test_an_extra_column_follows_the_verdict():
    # Arrange: ST1 with the "Passagens" column as an extra (car 14 has 8).
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    config["provas"]["ST1"]["result"]["extra"] = [{"column": "Passagens", "unit": "passagens"}]

    # Act: build the line for car 14's first attempt ("SIM (1 )").
    outcome = line_for(suspensao_table(), "ST1", 14, 1, config=config)

    # Assert: the extra comes after the verdict and its cones, as after a time.
    assert outcome.text == "Passou · 1 cone · 8 passagens", "the extra is appended at the end"


def test_the_shown_text_is_used_exactly_as_configured():
    # Arrange: other words for the same results.
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    config["provas"]["ST1"]["result"]["verdict"] = {"SIM": "Superou", "NÃO": "Não superou"}
    config["provas"]["ST1"]["result"]["count"] = {"one": "cone tocado", "other": "cones tocados"}

    # Act: build the line for car 11's "NÃO (2 )".
    outcome = line_for(suspensao_table(), "ST1", 11, 1, config=config)

    # Assert: the configured texts, not built-in ones.
    assert outcome.text == "Não superou · 2 cones tocados", "the configuration decides the words"
