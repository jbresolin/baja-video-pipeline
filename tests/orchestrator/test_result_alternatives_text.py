"""The result line from whichever column has a value (LIVESTACK-89).

What this module is for: build_pass_text() (orchestrator/domain/pass_text.py)
makes the line burned into the clip. In Tração a run has a time (the car
finished the course) or a distance (it stopped on the way), in two
columns of the same table, and the other column is empty for that run.
With `or` in the configuration the line is read from the main column, or
else from each alternative in order, and shown with the unit and decimals
of the column that had the value:

    car 2, passagem 2 (finished)   → "23,03 s"   from "Tempo"
    car 2, passagem 1 (stopped)    → "15,81 m"   from "Distância"

The same function serves the job page, "Testar", the render task, the
wait for the official result and the "clip no longer matches" check, so
testing it here covers what all of them show.

What these tests prove: the line for a run with only a time, with only a
distance, and with neither ("no result yet", exactly as without `or`);
every way a slot can be empty falls through to the next column; a value
that is there but is not a number is reported and does NOT fall through
(a judge's typo must be seen); a missing column or car is reported too;
an alternative's own penalties, corrected column and extras are used, and
the main block's are not mixed into it; and a result without `or` still
reads its one column.

What they do not cover: the configuration checks
(test_result_alternatives_config.py) and the job, "Testar", the hold and
the outdated flag through the API (test_result_alternatives_job.py).

The table is tests/fixtures/results_api/26SU_TRA.json, built by hand
from the values on the 2026 SU results page (invented team names).
"""

import pytest

from orchestrator.domain.pass_results_config import parse_config
from orchestrator.domain.pass_text import build_pass_text
from orchestrator.domain.results_table import parse_table
from shared.models import PassResultProblem
from tests.orchestrator.tracao_data import (
    CELL_OF_COLUMN,
    TRACAO_CONFIG,
    as_text,
    set_run,
    tracao_config_with,
    tracao_table,
)


def line_for(table: dict, car: int, passagem: int, config: dict = TRACAO_CONFIG):
    """The result line (or why there is none) for one car's passagem in Tração."""
    parsed = parse_config(as_text(config))
    return build_pass_text(
        parse_table(table), parsed.provas["TRA"], parsed.penalties, car, passagem
    )


def row_of_car(table: dict, car_number: int) -> dict:
    """The car's row in the table, to change one of its cells."""
    return next(row for row in table["rows"] if row["team"]["number"] == car_number)


# Each row: car, passagem, the line, the column it came from; the comment says why it exists.
RUNS_ON_THE_RESULTS_PAGE = [
    # Car 2 finished its second run: only "Tempo" has a value, so the time with "s".
    pytest.param(2, 2, "23,03 s", "Tempo", id="only-a-time"),
    # Car 2 stopped on its first run: "Tempo" is empty, so the distance with "m".
    pytest.param(2, 1, "15,81 m", "Distância", id="only-a-distance"),
    # Car 9 never finished: both runs are distances.
    pytest.param(9, 1, "15,93 m", "Distância", id="another-cars-distance"),
    # 22.6 in the table is written with the alternative's own two decimals.
    pytest.param(9, 2, "22,60 m", "Distância", id="distance-with-its-own-decimals"),
]


@pytest.mark.parametrize(("car", "passagem", "expected", "column"), RUNS_ON_THE_RESULTS_PAGE)
def test_the_line_comes_from_the_column_that_has_the_value(car, passagem, expected, column):
    # Arrange: the Tração table and the brief's configuration (Tempo, or else Distância).
    table = tracao_table()

    # Act: build the line for this car's passagem.
    outcome = line_for(table, car, passagem)

    # Assert: the value with the unit and decimals of the column it came from.
    assert outcome.text == expected, f"car {car} passagem {passagem} must read {expected!r}"
    assert outcome.column == column, f"and say it came from {column!r}"
    assert outcome.problem is None, "a line, so no problem"


def test_a_run_with_neither_value_is_no_result_yet():
    # Arrange: car 11 has not run: both columns are empty for passagem 1.
    table = tracao_table()

    # Act: build the line.
    outcome = line_for(table, 11, 1)

    # Assert: no line and "no result yet", which is what the hold waits on.
    assert outcome.text is None, "nothing to burn in"
    assert outcome.problem == PassResultProblem.NO_RESULT_YET, "neither column has a value yet"
    assert outcome.column is None, "no column gave a value"


def test_neither_value_answers_exactly_as_the_main_column_alone_would():
    # Arrange: car 11's empty run, read with `or` and without it.
    table = tracao_table()
    without_or = tracao_config_with(**{"or": None})

    # Act: build both answers.
    with_alternatives = line_for(table, 11, 1)
    main_column_alone = line_for(table, 11, 1, without_or)

    # Assert: the same problem and detail, so nothing that waits on it changes.
    assert with_alternatives == main_column_alone, "no value anywhere reads as it always did"


# Each row: what the main column ("Tempo") holds for car 2's first run,
# whose distance is 15,81 m. The comment says which kind of "empty" it is.
WAYS_A_SLOT_IS_EMPTY = [
    # null: how the 2026 API writes an empty slot (as in the fixture).
    pytest.param(None, id="null"),
    # A dash: how the results page shows it, and how the 2026 national table writes it.
    pytest.param("-", id="dash"),
    # Three dashes: the 2024 pages' "run not done".
    pytest.param("---", id="three-dashes"),
    # An en dash, as copied from the results page ("–").
    pytest.param("–", id="en-dash"),
    # An empty text.
    pytest.param("", id="empty-text"),
    # Spaces only.
    pytest.param("   ", id="spaces"),
    # The value hidden while spoilers are on.
    pytest.param("SPOILERS", id="spoilers"),
]


@pytest.mark.parametrize("empty_value", WAYS_A_SLOT_IS_EMPTY)
def test_every_kind_of_empty_main_slot_falls_through_to_the_alternative(empty_value):
    # Arrange: car 2's first run with "Tempo" empty in this way; its distance is 15,81.
    table = set_run(tracao_table(), 2, "Tempo", 1, empty_value)

    # Act: build the line.
    outcome = line_for(table, 2, 1)

    # Assert: the distance is shown: an empty time is not a reason for no line.
    assert outcome.text == "15,81 m", f"{empty_value!r} in Tempo must fall through to Distância"


def test_a_passagem_past_the_main_columns_list_falls_through_too():
    # Arrange: car 9's "Tempo" list is cut to one slot, while "Distância" keeps two.
    table = tracao_table()
    row_of_car(table, 9)["cells"][CELL_OF_COLUMN["Tempo"]]["raw"] = [None]

    # Act: build the line for passagem 2, past the end of the "Tempo" list.
    outcome = line_for(table, 9, 2)

    # Assert: a slot that is not there has no value either, so the distance is shown.
    assert outcome.text == "22,60 m", "a passagem past the list has no value in that column"


def test_a_passagem_past_every_list_is_no_such_run_as_before():
    # Arrange: the table as it is: two slots per car in both columns.
    table = tracao_table()

    # Act: build the line for car 9's passagem 3.
    outcome = line_for(table, 9, 3)

    # Assert: the main column's own answer, as a prova without `or` gives.
    assert outcome.text is None, "there is no third run"
    assert outcome.problem == PassResultProblem.NO_SUCH_RUN, "the main column's answer is kept"


def test_a_time_that_is_not_a_number_is_a_problem_and_does_not_fall_through():
    # Arrange: car 2's first run has a distance, and the judges typed a word in "Tempo".
    table = set_run(tracao_table(), 2, "Tempo", 1, "DNF")

    # Act: build the line.
    outcome = line_for(table, 2, 1)

    # Assert: the typo is reported; showing the distance would hide it.
    assert outcome.text is None, "a value that cannot be read is never papered over"
    assert outcome.problem == PassResultProblem.NOT_A_NUMBER, "the value is there but not a number"
    assert "'DNF'" in outcome.detail, "the detail quotes what was found"


def test_an_alternative_that_is_not_a_number_is_a_problem_too():
    # Arrange: car 2's first run: no time, and a word where the distance should be.
    table = set_run(tracao_table(), 2, "Distância", 1, "parou")

    # Act: build the line.
    outcome = line_for(table, 2, 1)

    # Assert: reported as the alternative's problem, not as "no result yet".
    assert outcome.problem == PassResultProblem.NOT_A_NUMBER, "the distance cannot be read"
    assert "'parou'" in outcome.detail, "the detail quotes what was found"


def test_the_time_wins_when_both_columns_have_a_value():
    # Arrange: car 2's second run has its time, and a distance is entered as well.
    table = set_run(tracao_table(), 2, "Distância", 2, 30.0)

    # Act: build the line.
    outcome = line_for(table, 2, 2)

    # Assert: the main column is tried first, so the time is the result.
    assert outcome.text == "23,03 s", "the main column wins when both have a value"


def test_the_order_of_the_alternatives_decides_between_them():
    # Arrange: car 9's first run has a distance and points, no time; "Pontos" is
    # listed before "Distância".
    config = tracao_config_with(
        **{"or": [{"column": "Pontos", "unit": "pts", "decimals": 1}, {"column": "Distância"}]}
    )

    # Act: build the line.
    outcome = line_for(tracao_table(), 9, 1, config)

    # Assert: the first alternative with a value is the one shown.
    assert outcome.text == "41,5 pts", "alternatives are tried in the order written"
    assert outcome.column == "Pontos", "and the line says which one it was"


def test_a_later_alternative_is_reached_when_the_earlier_ones_are_empty():
    # Arrange: three columns to try; "Tempo Corrigido" is added to the table and is empty.
    table = tracao_table()
    table["columns"].append({"header": "Tempo Corrigido", "kind": "list", "ranking": False})
    for row in table["rows"]:
        row["cells"].append({"raw": [None, None], "display": ""})
    config = tracao_config_with(
        **{"or": [{"column": "Tempo Corrigido", "unit": "s"}, {"column": "Distância", "unit": "m"}]}
    )

    # Act: build the line for car 2's first run (only a distance).
    outcome = line_for(table, 2, 1, config)

    # Assert: the second alternative is the first with a value.
    assert outcome.text == "16 m", "the search goes on past an empty alternative"


def test_an_alternative_column_missing_from_the_table_is_reported():
    # Arrange: the alternative names a column the table does not have (a typo in Settings).
    config = tracao_config_with(**{"or": [{"column": "Distancia", "unit": "m"}]})

    # Act: build the line for car 2's first run, whose time is empty.
    outcome = line_for(tracao_table(), 2, 1, config)

    # Assert: the wrong name is reported, not hidden as "no result yet".
    assert outcome.problem == PassResultProblem.COLUMN_MISSING, "a wrong column name must be seen"
    assert "Distancia" in outcome.detail, "the detail names the column asked for"


def test_a_missing_alternative_column_does_not_matter_when_the_main_has_a_value():
    # Arrange: the same wrong alternative, for a run that has its time.
    config = tracao_config_with(**{"or": [{"column": "Distancia", "unit": "m"}]})

    # Act: build the line for car 2's second run.
    outcome = line_for(tracao_table(), 2, 2, config)

    # Assert: the alternative is never looked at, so the time is shown.
    assert outcome.text == "23,03 s", "an alternative is read only when it is needed"


def test_a_car_not_in_the_table_is_reported_once_not_searched_for_in_each_column():
    # Arrange: car 77 is not in the Tração table.
    table = tracao_table()

    # Act: build the line.
    outcome = line_for(table, 77, 1)

    # Assert: the car is missing, which no other column could fix.
    assert outcome.problem == PassResultProblem.CAR_NOT_IN_TABLE, "the car is not in the table"


def test_an_alternatives_own_penalties_are_read():
    # Arrange: car 9's first distance carries a cone in the display, and the
    # alternative asks for penalties (the main block does not).
    table = tracao_table()
    cell = row_of_car(table, 9)["cells"][CELL_OF_COLUMN["Distância"]]
    cell["raw"][0] = "15.93 (1 )"
    cell["display"] = "15.93 (1<img class='cone'>)<br /> 22.6"
    config = tracao_config_with(
        **{"or": [{"column": "Distância", "unit": "m", "decimals": 2, "penalties": True}]}
    )
    config["penalties"] = {"cone": {"one": "cone", "other": "cones"}}

    # Act: build the line.
    outcome = line_for(table, 9, 1, config)

    # Assert: the distance, then its penalty by its configured name.
    assert outcome.text == "15,93 m · 1 cone", "the alternative's penalties follow its value"


def test_an_alternatives_own_corrected_column_and_extras_are_used():
    # Arrange: the alternative has a corrected column ("Pontos" stands in for
    # it: 41,5) and an extra; the main block has an extra of its own.
    alternative = {
        "column": "Distância",
        "unit": "m",
        "decimals": 2,
        "corrected_column": "Pontos",
        "extra": [{"column": "Pos", "unit": "º lugar"}],
    }
    config = tracao_config_with(
        extra=[{"column": "Pontos", "unit": "pts", "decimals": 1}], **{"or": [alternative]}
    )

    # Act: build the line for car 9's first run (a distance).
    outcome = line_for(tracao_table(), 9, 1, config)

    # Assert: only the alternative's parts; the main block's extra is not mixed in.
    assert outcome.text == "15,93 m → 41,50 m · 2 º lugar", "the alternative's own line"


def test_the_main_blocks_extras_are_used_when_the_main_column_has_the_value():
    # Arrange: the main block and the alternative each have an extra of their
    # own, and car 9's first run gets a time ("Pontos" has one value per car,
    # so it is read for the first run).
    alternative = {"column": "Distância", "unit": "m", "extra": [{"column": "Pos"}]}
    config = tracao_config_with(
        extra=[{"column": "Pontos", "unit": "pts", "decimals": 1}], **{"or": [alternative]}
    )
    table = set_run(tracao_table(), 9, "Tempo", 1, 21.5)

    # Act: build the line for that run.
    outcome = line_for(table, 9, 1, config)

    # Assert: the time with the main block's extra, and nothing of the alternative's.
    assert outcome.text == "21,50 s · 41,5 pts", "the main column's own line"


def test_a_result_without_or_still_reads_only_its_column():
    # Arrange: Tração configured with "Tempo" alone, as before this feature.
    config = tracao_config_with(**{"or": None})

    # Act: build the line for car 2's first run, which has only a distance.
    outcome = line_for(tracao_table(), 2, 1, config)

    # Assert: no line: without `or` the distance column is never read.
    assert outcome.text is None, "one column, one place to look"
    assert outcome.problem == PassResultProblem.NO_RESULT_YET, "an empty time is no result yet"


def test_alternatives_work_when_each_run_is_a_row():
    # Arrange: the same runs written one row per run (runs mode "rows"):
    # car 2's first row has a distance, its second row a time.
    table = tracao_table()
    first_run = row_of_car(table, 2)
    second_run = {"position": 1, "team": first_run["team"], "cells": []}
    for cell in first_run["cells"]:
        second_run["cells"].append(dict(cell))
    first_run["cells"][CELL_OF_COLUMN["Distância"]] = {"raw": 15.81, "display": "15.81"}
    first_run["cells"][CELL_OF_COLUMN["Tempo"]] = {"raw": None, "display": ""}
    second_run["cells"][CELL_OF_COLUMN["Distância"]] = {"raw": "-", "display": "-"}
    second_run["cells"][CELL_OF_COLUMN["Tempo"]] = {"raw": 23.03, "display": "23.03"}
    table["rows"].insert(1, second_run)
    config = tracao_config_with(prova__runs="rows")

    # Act: build both runs' lines.
    stopped = line_for(table, 2, 1, config)
    finished = line_for(table, 2, 2, config)

    # Assert: each row gives the value of the column that has one.
    assert stopped.text == "15,81 m", "the first row has only a distance"
    assert finished.text == "23,03 s", "the second row has only a time"
