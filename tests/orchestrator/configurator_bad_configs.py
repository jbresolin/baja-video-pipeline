"""One refused configuration per rule of the pass-results check (LIVESTACK-77).

What this module is for: the Settings form must show every rule the
configuration check has next to the field it is about. These are the
rules, one bad configuration each, written as the smallest change to a
good example (configurator_data.py), with the place (`path`) and the
problem code the check must answer.

The same table is read by the orchestrator's check tests (the check finds
it, a save refuses it the same way), the review UI's relay tests (the
pt-BR sentence) and the form's own tests in Node (the problem lands next
to the field whose path it names).
"""

import copy
from dataclasses import dataclass

from tests.orchestrator.configurator_data import (
    EXAMPLE_32_NATIONAL,
    EXAMPLE_40_AVF,
    EXAMPLE_43_VERDICT,
    EXAMPLE_50_TRACAO,
    as_text,
)


@dataclass(frozen=True)
class BadConfig:
    """A configuration a save refuses, and where and why."""

    name: str
    text: str
    # The field the problem is about: "provas.MAN.result.decimals".
    path: str
    # The check's problem code: "out_of_range".
    problem: str
    # Why this row is in the table.
    why: str


def _manobrabilidade(change) -> str:
    """The §32 example's Manobrabilidade alone, after `change(prova)`."""
    config = {
        "penalties": copy.deepcopy(EXAMPLE_32_NATIONAL["penalties"]),
        "provas": {"MAN": copy.deepcopy(EXAMPLE_32_NATIONAL["provas"]["MAN"])},
    }
    change(config["provas"]["MAN"])
    return as_text(config)


def _without_clock(prova: dict) -> dict:
    del prova["clock"]
    return prova


def _avf(change) -> str:
    """The §40 AVF example after `change(prova)`."""
    config = copy.deepcopy(EXAMPLE_40_AVF)
    change(config["provas"]["AVF"])
    return as_text(config)


def _suspensao(change) -> str:
    """The §43 Suspensão 1 example after `change(prova)`."""
    config = copy.deepcopy(EXAMPLE_43_VERDICT)
    change(config["provas"]["ST1"])
    return as_text(config)


def _tracao(change) -> str:
    """The §50 Tração example after `change(prova)`."""
    config = copy.deepcopy(EXAMPLE_50_TRACAO)
    change(config["provas"]["TRA"])
    return as_text(config)


def _set(block: dict, **values) -> None:
    block.update(values)


BAD_CONFIGS = [
    BadConfig(
        "not JSON", '{"provas": {"MAN": ', "", "not_json",
        "text that is not JSON at all: the check says where it stops",
    ),
    BadConfig(
        "decimals as text", _manobrabilidade(lambda p: _set(p["result"], decimals="2")),
        "provas.MAN.result.decimals", "wrong_type",
        "a number typed in quotes in the JSON view",
    ),
    BadConfig(
        "a misspelt key", _manobrabilidade(lambda p: _set(p["result"], colum="Tempo")),
        "provas.MAN.result.colum", "unknown_key",
        "a typo must never be ignored silently",
    ),
    BadConfig(
        "no column", _manobrabilidade(lambda p: p["result"].pop("column")),
        "provas.MAN.result.column", "missing_key",
        "the result's column is required",
    ),
    BadConfig(
        "empty column", _manobrabilidade(lambda p: _set(p["result"], column="")),
        "provas.MAN.result.column", "empty_text",
        "a new prova's form starts with an empty column",
    ),
    BadConfig(
        "unit too long", _manobrabilidade(lambda p: _set(p["result"], unit="segundos longos")),
        "provas.MAN.result.unit", "too_long",
        "units are at most 12 characters (they must fit the pill)",
    ),
    BadConfig(
        "decimals out of range", _manobrabilidade(lambda p: _set(p["result"], decimals=7)),
        "provas.MAN.result.decimals", "out_of_range",
        "decimals go from 0 to 3",
    ),
    BadConfig(
        "five extras",
        _manobrabilidade(lambda p: _set(p["result"], extra=[{"column": "Tempo"}] * 5)),
        "provas.MAN.result.extra", "too_many",
        "at most 4 extra columns fit the pill",
    ),
    BadConfig(
        "runs mode unknown", _manobrabilidade(lambda p: _set(p, runs="linhas")),
        "provas.MAN.runs", "not_one_of",
        "the runs mode is one of two words",
    ),
    BadConfig(
        "table id with a dash", _manobrabilidade(lambda p: _set(p, resultado="M-N")),
        "provas.MAN.resultado", "bad_id",
        "a results table id is 1 to 3 letters or digits, nothing else",
    ),
    BadConfig(
        "penalty icon name",
        as_text({"penalties": {"cone!": {"one": "cone", "other": "cones"}}, "provas": {}}),
        "penalties.cone!", "bad_name",
        "the shared penalty names: an icon class has no '!'",
    ),
    BadConfig(
        "nothing to show", as_text({"provas": {"MAN": {"resultado": "MAN"}}}),
        "provas.MAN", "nothing_to_show",
        "a prova with neither a result nor a clock",
    ),
    BadConfig(
        "speed without a clock",
        _avf(lambda p: (p.pop("clock"), _set(p, result={"column": "Aceleração"}))),
        "provas.AVF.speed", "speed_needs_clock",
        "the speed is drawn under the clock, so it needs one",
    ),
    BadConfig(
        "speed N too big", _avf(lambda p: _set(p["speed"], seconds_before_end=45)),
        "provas.AVF.speed.seconds_before_end", "more_than_and_at_most",
        "N is more than 0 and at most 30 seconds",
    ),
    BadConfig(
        "unit with a verdict", _suspensao(lambda p: _set(p["result"], unit="s")),
        "provas.ST1.result.unit", "not_with_verdict",
        "a word has no unit",
    ),
    BadConfig(
        "clock with a verdict",
        _suspensao(lambda p: _set(p, clock={"column": "Passou Obstáculo 1"})),
        "provas.ST1.clock", "not_with_verdict",
        "a word has no time to stop a clock on",
    ),
    BadConfig(
        "count without a verdict",
        _manobrabilidade(lambda p: _set(p["result"], count={"one": "cone", "other": "cones"})),
        "provas.MAN.result.count", "count_needs_verdict",
        "the count names the number in a verdict's brackets",
    ),
    BadConfig(
        "verdict without words", _suspensao(lambda p: _set(p["result"], verdict={})),
        "provas.ST1.result.verdict", "empty_verdict",
        "switching a result to 'Passou / não passou' starts with no words",
    ),
    BadConfig(
        "the same word twice",
        _suspensao(lambda p: _set(p["result"], verdict={"SIM": "Passou", "sim": "Passou"})),
        "provas.ST1.result.verdict.sim", "same_verdict_word",
        "case and accents do not count, so the second word could never be used",
    ),
    BadConfig(
        "from the mark and before the end",
        _suspensao(lambda p: _set(p["result"], from_mark=True, seconds_before_end=3)),
        "provas.ST1.result.from_mark", "not_both",
        "a result has one start",
    ),
    BadConfig(
        "a start next to a clock",
        _manobrabilidade(lambda p: _set(p["result"], from_mark=True)),
        "provas.MAN.result.from_mark", "not_with_clock",
        "with a clock the result appears when it stops",
    ),
    BadConfig(
        "an empty list of alternatives", _tracao(lambda p: p["result"].update({"or": []})),
        "provas.TRA.result.or", "no_alternatives",
        "an `or` that names no column: the key should be left out instead",
    ),
    BadConfig(
        "an alternative repeating the main column",
        _tracao(lambda p: p["result"].update({"or": [{"column": "Tempo"}]})),
        "provas.TRA.result.or[0].column", "same_column",
        "it is only tried when that very column is empty, so it could never be shown",
    ),
    BadConfig(
        "a verdict in an alternative",
        _tracao(lambda p: p["result"].update(
            {"or": [{"column": "Distância", "verdict": {"SIM": "Passou"}}]})),
        "provas.TRA.result.or[0].verdict", "alternative_with_verdict",
        "an alternative is always a number",
    ),
    BadConfig(
        "alternatives next to a clock",
        _tracao(lambda p: _set(p, clock={"column": "Tempo", "decimals": 2})),
        "provas.TRA.result.or", "alternatives_not_with_clock",
        "the clock stops on one column's time",
    ),
]  # fmt: skip

# Every problem code the check has, so a test can say none is missing above.
EVERY_PROBLEM_CODE = {
    "not_json", "wrong_type", "unknown_key", "missing_key", "empty_text", "too_long",
    "out_of_range", "too_many", "not_one_of", "bad_id", "bad_name", "nothing_to_show",
    "speed_needs_clock", "more_than_and_at_most", "not_with_verdict", "count_needs_verdict",
    "empty_verdict", "same_verdict_word", "not_both", "not_with_clock",
    "no_alternatives", "same_column", "alternative_with_verdict", "alternatives_not_with_clock",
}  # fmt: skip
