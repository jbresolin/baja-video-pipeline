"""Checking the `or` list of a result in the pass-results configuration (LIVESTACK-89).

What this module is for: a prova's result line reads one column. In
Tração a run's value is in one of two columns (a time when the car
finished, a distance when it stopped), so the `result` block may list
other columns to read when its own has no value for the run:

    "result": {"column": "Tempo", "unit": "s", "decimals": 2,
               "or": [{"column": "Distância", "unit": "m", "decimals": 2}]}

What these tests prove: the brief's configuration is read, each
alternative with its own unit and decimals and in the order written; an
alternative may have everything a number result has (penalties, a
corrected column, extras); a configuration without `or` reads exactly as
before; and every bad `or` is refused with the exact place of the bad key
and a problem code the Settings page writes in pt-BR.

What they do not cover: the line built from the table
(test_result_alternatives_text.py), the job, "Testar", the hold and the
outdated flag (test_result_alternatives_job.py), and the pt-BR sentences
(tests/review_ui/test_result_alternatives_page.py).
"""

import pytest

from orchestrator.domain.pass_results_config import ConfigError, parse_config
from orchestrator.domain.pass_results_config_alternatives import ResultAlternative
from orchestrator.domain.pass_results_config_check import config_problems
from orchestrator.domain.pass_results_config_extras import ExtraSpec
from tests.orchestrator.tracao_data import TRACAO_CONFIG_TEXT, as_text, tracao_config_with

DISTANCE = {"column": "Distância", "unit": "m", "decimals": 2}


def refusal(config: dict) -> ConfigError:
    """Check `config` as a save does and return the error it must cause."""
    with pytest.raises(ConfigError) as caught:
        parse_config(as_text(config))
    return caught.value


def test_the_briefs_tracao_configuration_is_read():
    # Arrange: the configuration João pastes for Tração.
    text = TRACAO_CONFIG_TEXT

    # Act: check and read it, as a save does.
    result = parse_config(text).provas["TRA"].result

    # Assert: the time is the main column, and the distance its one alternative.
    assert (result.column, result.unit, result.decimals) == ("Tempo", "s", 2), "the main column"
    expected = (ResultAlternative(column="Distância", unit="m", decimals=2),)
    assert result.alternatives == expected, "the distance, with its own unit and decimals"


def test_a_result_without_or_has_no_alternatives():
    # Arrange: the same prova without the `or` key, as every configuration before this one.
    config = tracao_config_with(**{"or": None})

    # Act: read it.
    result = parse_config(as_text(config)).provas["TRA"].result

    # Assert: nothing else is read; the result is the one column, as before.
    assert result.alternatives == (), "no `or` means no other column"


def test_alternatives_keep_the_order_they_were_written_in():
    # Arrange: three alternatives, the most the check accepts.
    columns = [{"column": "Distância"}, {"column": "Voltas"}, {"column": "Pontos"}]
    config = tracao_config_with(**{"or": columns})

    # Act: read it.
    result = parse_config(as_text(config)).provas["TRA"].result

    # Assert: the order is the order they will be tried in.
    read_columns = [alternative.column for alternative in result.alternatives]
    assert read_columns == ["Distância", "Voltas", "Pontos"], "tried in the order written"


def test_an_alternative_has_defaults_like_the_main_block():
    # Arrange: an alternative with only its column.
    config = tracao_config_with(**{"or": [{"column": "Distância"}]})

    # Act: read it.
    [alternative] = parse_config(as_text(config)).provas["TRA"].result.alternatives

    # Assert: no unit, no decimals, nothing else: the main block's own defaults.
    assert alternative == ResultAlternative(column="Distância"), "the defaults of a number result"
    assert (alternative.unit, alternative.decimals) == ("", 0), "no unit and whole numbers"
    assert alternative.penalties is False, "penalties are read only when asked"


def test_an_alternative_may_have_penalties_a_corrected_column_and_extras():
    # Arrange: an alternative with everything a number result may have.
    full = {
        **DISTANCE,
        "penalties": True,
        "corrected_column": "Distância Corrigida",
        "extra": [{"column": "Carga", "unit": "kg"}],
    }
    config = tracao_config_with(**{"or": [full]})

    # Act: read it.
    [alternative] = parse_config(as_text(config)).provas["TRA"].result.alternatives

    # Assert: each key is kept, meaning what it means in the main block.
    assert alternative.penalties is True, "the alternative's own penalties"
    assert alternative.corrected_column == "Distância Corrigida", "its own corrected column"
    assert alternative.extra == (ExtraSpec(column="Carga", unit="kg"),), "its own extras"


def test_alternatives_work_with_the_results_timing_keys():
    # Arrange: Tração's result shown only for the last 3 s of the clip (design §45).
    config = tracao_config_with(seconds_before_end=3)

    # Act: read it.
    result = parse_config(as_text(config)).provas["TRA"].result

    # Assert: both are kept: when the line appears, and which columns it reads.
    assert result.start.seconds_before_end == 3, "the timing key still applies"
    assert len(result.alternatives) == 1, "and so does the alternative"


def test_a_comment_key_inside_an_alternative_is_ignored():
    # Arrange: a note next to the alternative's column ("_" keys are comments).
    config = tracao_config_with(**{"or": [{**DISTANCE, "_nota": "quando o carro para"}]})

    # Act: read it.
    [alternative] = parse_config(as_text(config)).provas["TRA"].result.alternatives

    # Assert: read as if the note were not there.
    assert alternative.column == "Distância", "a comment changes nothing"


# Each row: the changes to the brief's configuration, the place the check
# must name, the problem code, and (in the comment above it) why the row exists.
BAD_OR_BLOCKS = [
    # `or` next to a verdict in the main block: a word is not a number, and
    # the two are read in different ways.
    pytest.param(
        {
            "unit": None,
            "decimals": None,
            "verdict": {"SIM": "Passou"},
        },
        "provas.TRA.result.or",
        "not_with_verdict",
        id="or-next-to-a-verdict",
    ),
    # A verdict inside an alternative: an alternative is always a number.
    pytest.param(
        {"or": [{"column": "Distância", "verdict": {"SIM": "Passou"}}]},
        "provas.TRA.result.or[0].verdict",
        "alternative_with_verdict",
        id="verdict-in-an-alternative",
    ),
    # An empty list says "read other columns" and names none: leave `or` out instead.
    pytest.param({"or": []}, "provas.TRA.result.or", "no_alternatives", id="empty-or"),
    # Four alternatives: one more than the three allowed.
    pytest.param(
        {"or": [{"column": name} for name in ["Distância", "Voltas", "Pontos", "Carga"]]},
        "provas.TRA.result.or",
        "too_many",
        id="four-alternatives",
    ),
    # An alternative reading the main column again: it could never be shown,
    # because it is only tried when that very column has no value.
    pytest.param(
        {"or": [{"column": "Tempo", "unit": "s"}]},
        "provas.TRA.result.or[0].column",
        "same_column",
        id="repeats-the-main-column",
    ),
    # Two alternatives reading the same column: the second could never be shown.
    pytest.param(
        {"or": [DISTANCE, {"column": "Distância", "unit": "cm"}]},
        "provas.TRA.result.or[1].column",
        "same_column",
        id="repeats-another-alternative",
    ),
    # A misspelt key inside an alternative: a typo must never be ignored silently.
    pytest.param(
        {"or": [{"column": "Distância", "unidade": "m"}]},
        "provas.TRA.result.or[0].unidade",
        "unknown_key",
        id="unknown-key-in-an-alternative",
    ),
    # A timing key inside an alternative: when the line appears is said once,
    # in the main block, whichever column gives the value.
    pytest.param(
        {"or": [{"column": "Distância", "from_mark": True}]},
        "provas.TRA.result.or[0].from_mark",
        "unknown_key",
        id="timing-key-in-an-alternative",
    ),
    # An alternative inside an alternative: the list is flat.
    pytest.param(
        {"or": [{"column": "Distância", "or": [{"column": "Voltas"}]}]},
        "provas.TRA.result.or[0].or",
        "unknown_key",
        id="or-inside-an-alternative",
    ),
    # An alternative without its column: there is nothing to read.
    pytest.param(
        {"or": [{"unit": "m"}]},
        "provas.TRA.result.or[0].column",
        "missing_key",
        id="alternative-without-a-column",
    ),
    # `or` written as one object instead of a list of them.
    pytest.param({"or": DISTANCE}, "provas.TRA.result.or", "wrong_type", id="or-not-a-list"),
    # An alternative that is a column name in quotes instead of an object.
    pytest.param(
        {"or": ["Distância"]}, "provas.TRA.result.or[0]", "wrong_type", id="alternative-as-text"
    ),
    # An alternative's own values are checked like the main block's: decimals go from 0 to 3.
    pytest.param(
        {"or": [{"column": "Distância", "decimals": 7}]},
        "provas.TRA.result.or[0].decimals",
        "out_of_range",
        id="alternative-decimals-out-of-range",
    ),
    # A clock in the prova: the clock counts up to one column's time, and a
    # run whose value is in another column has no time to stop on.
    pytest.param(
        {"prova__clock": {"column": "Tempo", "decimals": 2}},
        "provas.TRA.result.or",
        "alternatives_not_with_clock",
        id="or-with-a-clock",
    ),
]


@pytest.mark.parametrize(("changes", "path", "problem"), BAD_OR_BLOCKS)
def test_a_bad_or_block_is_refused_at_its_place(changes, path, problem):
    # Arrange: the brief's configuration with one thing wrong.
    config = tracao_config_with(**changes)

    # Act: check it, as a save does.
    error = refusal(config)

    # Assert: the place of the bad key, and the code the page turns into a sentence.
    assert ".".join(error.path) == path, f"the problem must be reported at {path}"
    assert error.problem == problem, f"the problem code must be {problem}"


@pytest.mark.parametrize(("changes", "path", "problem"), BAD_OR_BLOCKS)
def test_the_settings_forms_check_finds_the_same_problem(changes, path, problem):
    # Arrange: the same bad configuration, as the form's JSON box holds it.
    text = as_text(tracao_config_with(**changes))

    # Act: the check the form asks while the admin edits (the save's own, part by part).
    problems = config_problems(text)

    # Assert: the form is told the same place and code, so it can show it by the field.
    found = [(".".join(error.path), error.problem) for error in problems]
    assert found == [(path, problem)], "the form's check and a save must agree"


def test_too_many_alternatives_says_how_many_are_allowed():
    # Arrange: four alternatives.
    names = ["Distância", "Voltas", "Pontos", "Carga"]
    config = tracao_config_with(**{"or": [{"column": name} for name in names]})

    # Act: check it.
    error = refusal(config)

    # Assert: the details carry the limit, which the pt-BR sentence quotes.
    assert error.details()["maximum"] == 3, "at most three alternatives"


def test_a_repeated_column_is_named_in_the_details():
    # Arrange: the alternative reads the main column again.
    config = tracao_config_with(**{"or": [{"column": "Tempo"}]})

    # Act: check it.
    error = refusal(config)

    # Assert: the details name the column, which the pt-BR sentence quotes.
    assert error.details()["column"] == "Tempo", "the repeated column is named"


def test_a_clock_without_or_is_still_accepted():
    # Arrange: Tração with a clock and no alternatives, as a prova could always have.
    config = tracao_config_with(**{"or": None, "prova__clock": {"column": "Tempo"}})

    # Act: read it.
    prova = parse_config(as_text(config)).provas["TRA"]

    # Assert: accepted: only the two together are refused.
    assert prova.clock is not None, "a clock alone is fine"
    assert prova.result.alternatives == (), "and there is no alternative"
