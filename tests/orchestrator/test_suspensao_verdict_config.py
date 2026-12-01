"""Checking a `verdict` result in the pass-results configuration (LIVESTACK-73).

What this module is for: a prova's result line usually starts with a
number (a time). Suspensão's obstacle provas have a word instead, "SIM"
or "NÃO" (passed the obstacle or not), with the cones touched in brackets:
"SIM (1 )". The `result` block may now say what each word shows, and how
to name the number in brackets:

    "result": {"column": "Passou Obstáculo 1",
               "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
               "count": {"one": "cone", "other": "cones"}}

What these tests prove: the brief's configuration is read, with the words
stored so that case, accents and spaces do not matter; `count` is
optional; and every bad verdict block is refused with the exact place of
the bad key and a problem code the Settings page writes in pt-BR. Keys
that only make sense for a number (unit, decimals, penalties,
corrected_column) and a `clock` block are refused next to a verdict.

What they do not cover: the text built from the table
(test_suspensao_verdict_text.py), and the pt-BR sentences
(tests/review_ui/test_suspensao_verdict_page.py).
"""

import copy
import json

import pytest

from orchestrator.domain.pass_results_config import ConfigError, PenaltyNames, parse_config
from tests.orchestrator.suspensao_data import SUSPENSAO_CONFIG


def st1_with(**changes) -> str:
    """The brief's configuration with keys of ST1's `result` block changed, as typed text.

    A value of None removes the key. Keys of the prova itself (such as
    "clock") are given with a "prova__" prefix.
    """
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    prova = config["provas"]["ST1"]
    for name, value in changes.items():
        if name.startswith("prova__"):
            place = prova
            key = name.removeprefix("prova__")
        else:
            place = prova["result"]
            key = name
        if value is None:
            del place[key]
        else:
            place[key] = value
    return json.dumps(config, ensure_ascii=False)


def refusal(text: str) -> ConfigError:
    """Parse `text` and return the error it must cause."""
    with pytest.raises(ConfigError) as caught:
        parse_config(text)
    return caught.value


def test_the_briefs_configuration_is_read():
    # Arrange: the configuration João pastes for ST1, ST2 and ST3.
    text = json.dumps(SUSPENSAO_CONFIG, ensure_ascii=False)

    # Act: check and read it, as a save does.
    config = parse_config(text)

    # Assert: each obstacle reads its own column, with the words and the cone names.
    for obstacle, prova_id in enumerate(["ST1", "ST2", "ST3"], start=1):
        result = config.provas[prova_id].result
        assert result.column == f"Passou Obstáculo {obstacle}", f"{prova_id} reads its own column"
        assert config.provas[prova_id].resultado == "SUS", "all three share the SUS table"
        verdict = result.verdict
        assert verdict is not None, f"{prova_id} has a verdict result"
        assert verdict.shown_for_word("SIM") == "Passou", "SIM shows 'Passou'"
        assert verdict.shown_for_word("NÃO") == "Não passou", "NÃO shows 'Não passou'"
        assert verdict.count_names == PenaltyNames(one="cone", other="cones"), "cones by count"


# Each row: a word as the judges might write it, and why the row exists.
WORD_SPELLINGS = [
    # Exactly as configured.
    pytest.param("NÃO", id="as-configured"),
    # Without the accent: some keyboards and judges skip it.
    pytest.param("NAO", id="no-accent"),
    # Lower case, with the accent.
    pytest.param("não", id="lower-case"),
    # Mixed case without the accent.
    pytest.param("Nao", id="mixed-case"),
    # Spaces around it, which a typed cell may carry.
    pytest.param("  não ", id="surrounding-spaces"),
]


@pytest.mark.parametrize("spelling", WORD_SPELLINGS)
def test_case_accents_and_spaces_do_not_matter_when_matching_a_word(spelling):
    # Arrange: the brief's configuration, whose word is "NÃO".
    verdict = parse_config(st1_with()).provas["ST1"].result.verdict

    # Act: look up the word as written this way.
    shown = verdict.shown_for_word(spelling)

    # Assert: it is the same word.
    assert shown == "Não passou", f"{spelling!r} must match the configured 'NÃO'"


def test_a_word_not_in_the_map_shows_nothing():
    # Arrange: the brief's configuration (SIM and NÃO only).
    verdict = parse_config(st1_with()).provas["ST1"].result.verdict

    # Act: look up a word nobody configured.
    shown = verdict.shown_for_word("TALVEZ")

    # Assert: no text for it (the result line then says why).
    assert shown is None, "an unknown word has nothing to show"


def test_count_is_optional():
    # Arrange: the brief's configuration without the count names.
    text = st1_with(count=None)

    # Act: read it.
    verdict = parse_config(text).provas["ST1"].result.verdict

    # Assert: the words are read, and the number in brackets will not be shown.
    assert verdict.shown_for_word("SIM") == "Passou", "the words are still read"
    assert verdict.count_names is None, "without count, no number is shown"


def test_an_extra_column_may_follow_a_verdict():
    # Arrange: ST1 with an extra column, as a number result may have.
    text = st1_with(extra=[{"column": "Passagens", "unit": "tentativas"}])

    # Act: read it.
    result = parse_config(text).provas["ST1"].result

    # Assert: the extra is kept; it is added after the verdict, as after a time.
    assert [extra.column for extra in result.extra] == ["Passagens"], "the extra is kept"


def test_a_number_result_has_no_verdict():
    # Arrange: a plain number result, as before LIVESTACK-73.
    text = json.dumps({"provas": {"MAN": {"result": {"column": "Tempo", "unit": "s"}}}})

    # Act: read it.
    result = parse_config(text).provas["MAN"].result

    # Assert: no verdict, so the line is built from the number as before.
    assert result.verdict is None, "a result without 'verdict' is a number result"


# Each row: the change to ST1, the path and problem of the refusal, and why the row exists.
BAD_VERDICT_BLOCKS = [
    # The verdict must be a map from word to text, not a list.
    pytest.param(
        {"verdict": ["SIM", "NÃO"]}, "provas.ST1.result.verdict", "wrong_type", id="not-a-map"
    ),
    # An empty map could never show anything.
    pytest.param({"verdict": {}}, "provas.ST1.result.verdict", "empty_verdict", id="empty-map"),
    # A map with only "_comment" keys is empty too.
    pytest.param(
        {"verdict": {"_comment": "nada"}},
        "provas.ST1.result.verdict",
        "empty_verdict",
        id="only-comments",
    ),
    # The text shown for a word must be text in quotes.
    pytest.param(
        {"verdict": {"SIM": True}},
        "provas.ST1.result.verdict.SIM",
        "wrong_type",
        id="shown-not-text",
    ),
    # And not empty: the line would have nothing to say.
    pytest.param(
        {"verdict": {"SIM": "  "}}, "provas.ST1.result.verdict.SIM", "empty_text", id="shown-empty"
    ),
    # A word made only of spaces matches nothing.
    pytest.param(
        {"verdict": {" ": "Passou"}}, "provas.ST1.result.verdict. ", "empty_text", id="blank-word"
    ),
    # A very long shown text would not fit the pill.
    pytest.param(
        {"verdict": {"SIM": "P" * 61}},
        "provas.ST1.result.verdict.SIM",
        "too_long",
        id="shown-too-long",
    ),
    # "NÃO" and "Nao" are the same word once accents and case are ignored:
    # the second one would never be used, so it is a mistake.
    pytest.param(
        {"verdict": {"NÃO": "Não passou", "Nao": "Reprovado"}},
        "provas.ST1.result.verdict.Nao",
        "same_verdict_word",
        id="same-word-twice",
    ),
    # count names the number in brackets of a verdict; without one it means nothing.
    pytest.param(
        {"verdict": None}, "provas.ST1.result.count", "count_needs_verdict", id="count-alone"
    ),
    # count needs both names, like a penalty's.
    pytest.param(
        {"count": {"one": "cone"}}, "provas.ST1.result.count.other", "missing_key", id="count-half"
    ),
    # A unit is for a number ("37,81 s"), not for a word.
    pytest.param({"unit": "s"}, "provas.ST1.result.unit", "not_with_verdict", id="unit"),
    # Decimals are for a number too, even the default 0 written out.
    pytest.param({"decimals": 0}, "provas.ST1.result.decimals", "not_with_verdict", id="decimals"),
    # Penalties come from the display icons of a time; a verdict has its own count.
    pytest.param(
        {"penalties": True}, "provas.ST1.result.penalties", "not_with_verdict", id="penalties"
    ),
    # A corrected time compares numbers; a word has none.
    pytest.param(
        {"corrected_column": "Tempo Corrigido"},
        "provas.ST1.result.corrected_column",
        "not_with_verdict",
        id="corrected-column",
    ),
    # A running clock needs an official time; a passed/not passed result has none.
    pytest.param(
        {"prova__clock": {"column": "Passou Obstáculo 1"}},
        "provas.ST1.clock",
        "not_with_verdict",
        id="clock",
    ),
]


@pytest.mark.parametrize(("changes", "path", "problem"), BAD_VERDICT_BLOCKS)
def test_a_bad_verdict_block_is_refused_with_its_place_and_problem(changes, path, problem):
    # Arrange: the brief's ST1 with this mistake.
    text = st1_with(**changes)

    # Act: try to read it, as a save does.
    error = refusal(text)

    # Assert: refused, pointing at the bad key, with the code the page writes in pt-BR.
    assert error.details()["path"] == path, f"the error must point at {path}"
    assert error.problem == problem, f"the problem code must be {problem}"


def test_a_key_refused_next_to_a_verdict_is_named_for_the_sentence():
    # Arrange: ST1 with a unit, which a verdict does not use.
    text = st1_with(unit="s")

    # Act: try to read it.
    error = refusal(text)

    # Assert: the details name the key, so the page can say which one does not apply.
    assert error.details()["refused_key"] == "unit", "the page's sentence names the refused key"


def test_the_same_word_twice_is_named_for_the_sentence():
    # Arrange: "SIM" and "sim" in one map.
    text = st1_with(verdict={"SIM": "Passou", "sim": "Passou de novo"})

    # Act: try to read it.
    error = refusal(text)

    # Assert: the details carry the repeated word as typed.
    assert error.details()["word"] == "sim", "the page's sentence names the repeated word"
