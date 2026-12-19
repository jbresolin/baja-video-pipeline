"""The pass-results configuration: which provas show a result line, and how (LIVESTACK-47).

One JSON document, edited as text on the admin Settings page and stored
as typed (app_settings key "pass_results_config"). It is checked here on
every save; a bad one is refused with the path of the bad key and the old
one stays in force. Shape (docs/design.md §32 has a commented example):

    {
      "penalties": {                      # penalty icon class → its names
        "cone": {"one": "cone", "other": "cones"},
        "gate": {"one": "saída de pista", "other": "saídas de pista"}
      },
      "provas": {
        "MAN": {                          # the results API's prova id
          "resultado": "MAN",             # → resultado "<event>_MAN"; default: the key
          "runs": "list_columns",         # or "rows" (one row per run)
          "show_by_default": true,        # the job page's toggle, until a reviewer sets it
          "abort_text": "NÃO CONCLUIU",   # LIVESTACK-91, optional, below
          "result": {"column": "Tempo", "unit": "s", "decimals": 0,
                     "penalties": true, "corrected_column": "Tempo Corrigido",
                     "extra": [{"column": "Obstáculos",
                                "unit": {"one": "obstáculo", "other": "obstáculos"}}]},
          "clock": {"column": "Tempo", "decimals": 1,   # read by LIVESTACK-48
                    "unit": "s"}          # after the digits, default "s" (LIVESTACK-53)
        },
        "AVF": {                          # LIVESTACK-67: a clock plus the top speed
          "resultado": "ACE",
          "clock": {"column": "Aceleração", "decimals": 2, "unit": "s"},
          "speed": {"resultado": "VEL",   # another table of the same prova (required)
                    "column": "Velocidade",
                    "unit": "km/h",       # default "" (no unit)
                    "decimals": 1,        # 0–3, default 0
                    "seconds_before_end": 3}  # LIVESTACK-68, optional, below
        },
        "ST1": {                          # LIVESTACK-73: a word, not a number
          "resultado": "SUS",
          "result": {"column": "Passou Obstáculo 1",
                     "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
                     "count": {"one": "cone", "other": "cones"},   # optional
                     "from_mark": true}   # LIVESTACK-75, optional, below
        }
      }
    }

A `speed` block needs a `clock` block: the speed is drawn under the clock
(docs/design.md §40). Run n of the speed column pairs with run n of the
clock column, read the prova's `runs` way. Without `seconds_before_end`
the speed appears from the frame the reviewer marks ("Velocidade" on the
job page); with it (a number of seconds, more than 0 and at most 30,
decimals allowed) it is shown for the last N seconds of the cut clip and
no mark is used (LIVESTACK-68, docs/design.md §42).

A `verdict` result (LIVESTACK-73, docs/design.md §43) reads the run's
value as a word with an optional count in brackets, "SIM (1 )", and shows
the word's text and the count named by `count`, zero left out: "Passou ·
1 cone", "Passou". Words match ignoring case, accents and spaces. With a
verdict, `unit`, `decimals`, `penalties`, `corrected_column` and a `clock`
block are refused (they need a number); `extra` columns still follow.
The checks are in pass_results_config_verdict.py.

When the result appears (LIVESTACK-75, docs/design.md §45), only in a
prova without a clock: `"seconds_before_end": N` in the `result` block
shows it for the last N seconds of the clip, `"from_mark": true` from the
reviewer's "Resultado" mark; neither = the whole clip. Both, or either
next to a `clock` block, are refused. The checks are in
pass_results_config_result_start.py.

Whichever column has a value (LIVESTACK-89, docs/design.md §50): a number
result may list other columns under `"or"`, read in order when its own
has no value for the run (Tração: "Tempo", or else "Distância"), each
with its own unit and decimals. Never with a verdict or a clock. The
checks are in pass_results_config_alternatives.py.

A run that was not completed (LIVESTACK-91, docs/design.md §54): any
configured prova may say what the clip shows from the reviewer's abort
mark on, `"abort_text"` (text, not empty, at most 60 characters, drawn
exactly as typed, upper or lower case); left out, "NÃO CONCLUIU".

Keys starting with "_" are ignored anywhere, so a "_comment" can say why
something is set (JSON has no comments). Any other unknown key is an
error: a typo such as "show_by_defalt" would otherwise be silently ignored.
An empty text means "nothing configured".
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from orchestrator.domain.pass_results_config_alternatives import (
    ResultAlternative,
    checked_alternatives,
    refuse_alternatives_with_clock,
)
from orchestrator.domain.pass_results_config_extras import ExtraSpec, checked_extras
from orchestrator.domain.pass_results_config_result_start import (
    WHOLE_CLIP,
    ResultStartSpec,
    checked_result_start,
    refuse_result_start_with_clock,
)
from orchestrator.domain.pass_results_config_values import (
    MAX_COLUMN_LENGTH,
    MAX_UNIT_LENGTH,
    ConfigError,
    PenaltyNames,
    checked_bool,
    checked_decimals,
    checked_names_by_count,
    checked_object,
    checked_seconds_before_end,
    checked_text,
    map_entries,
)
from orchestrator.domain.pass_results_config_verdict import (
    VerdictSpec,
    checked_verdict,
    refuse_clock_with_verdict,
)
from shared.models import ABORT_TEXT_MAX_LENGTH, DEFAULT_ABORT_TEXT

PROVA_ID = re.compile(r"^[A-Za-z0-9]{1,3}$")
# Icon class names as the results API writes them (<img class='cone'>).
PENALTY_CLASS = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
RUNS_MODES = ("list_columns", "rows")


@dataclass(frozen=True)
class ResultSpec:
    """What the result line shows: a column's value, its penalties, the corrected value,
    then the `extra` columns' values.

    With `verdict` (LIVESTACK-73) the value is a word ("SIM (1 )") shown
    as configured ("Passou · 1 cone") instead of a number; unit, decimals,
    penalties and corrected_column are then refused, so they keep their
    defaults. `start` (LIVESTACK-75) says when the line appears in a prova
    without a clock: the whole clip, the last N s, or from the mark.
    `alternatives` (LIVESTACK-89, the `or` list) are the columns read, in
    order, when this one has no value for the run.
    """

    column: str
    unit: str = ""
    decimals: int = 0
    penalties: bool = False
    corrected_column: str | None = None
    extra: tuple[ExtraSpec, ...] = ()
    verdict: VerdictSpec | None = None
    start: ResultStartSpec = WHOLE_CLIP
    alternatives: tuple[ResultAlternative, ...] = ()


@dataclass(frozen=True)
class ClockSpec:
    """The running clock's official time (LIVESTACK-48 reads it; validated here)."""

    column: str
    decimals: int = 0
    # Written after the digits, "66,0 s" (LIVESTACK-53); "" = none.
    unit: str = "s"


@dataclass(frozen=True)
class SpeedSpec:
    """The top speed under the clock (LIVESTACK-67), from a second table of the prova.

    `resultado` names that table ("VEL" → "26BR_VEL"); run n of `column`
    there pairs with run n of the clock's column. `seconds_before_end`
    (LIVESTACK-68): None = from the reviewer's speed mark; N = for the last
    N seconds of the clip, with no mark.
    """

    resultado: str
    column: str
    unit: str = ""
    decimals: int = 0
    seconds_before_end: float | None = None


@dataclass(frozen=True)
class ProvaPassConfig:
    prova_id: str
    resultado: str
    runs: str = "list_columns"
    show_by_default: bool = True
    result: ResultSpec | None = None
    clock: ClockSpec | None = None
    speed: SpeedSpec | None = None
    # What the clip shows from the abort mark of a run that was not
    # completed (LIVESTACK-91), exactly as typed.
    abort_text: str = DEFAULT_ABORT_TEXT


@dataclass(frozen=True)
class PassResultsConfig:
    penalties: dict[str, PenaltyNames] = field(default_factory=dict)
    provas: dict[str, ProvaPassConfig] = field(default_factory=dict)

    def for_prova(self, prova_id: str | None) -> ProvaPassConfig | None:
        return self.provas.get(prova_id) if prova_id else None


EMPTY_CONFIG = PassResultsConfig()


def parse_config(text: str) -> PassResultsConfig:
    """The configuration in `text`, or ConfigError. Blank text = nothing configured."""
    if not text.strip():
        return EMPTY_CONFIG
    return parse_config_document(read_json(text))


def read_json(text: str) -> Any:
    """The JSON document in `text`, or ConfigError `not_json` with its line and column."""
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ConfigError(
            [], "not_json", f"not JSON: {error.msg}", line=error.lineno, column=error.colno
        ) from error


def parse_config_document(document: Any) -> PassResultsConfig:
    """The configuration in an already-read JSON document, or ConfigError.

    parse_config() reads the text and calls this; the Settings form's check
    (pass_results_config_check.py, LIVESTACK-77) calls it on each part of
    a document, so both give the same answer for the same values.
    """
    top = checked_object(document, [], allowed={"penalties", "provas"}, required={"provas"})
    penalties = {
        name: checked_names_by_count(value, ["penalties", name])
        for name, value in map_entries(top.get("penalties", {}), ["penalties"])
    }
    for name in penalties:
        if not PENALTY_CLASS.match(name):
            raise ConfigError(["penalties", name], "bad_name", "not an icon class name")
    provas = {}
    for prova_id, value in map_entries(top["provas"], ["provas"]):
        if not PROVA_ID.match(prova_id):
            raise ConfigError(["provas", prova_id], "bad_id", "a prova id is 1 to 3 letters/digits")
        provas[prova_id] = _prova(prova_id, value, ["provas", prova_id])
    return PassResultsConfig(penalties=penalties, provas=provas)


# --- One part each ---


def _prova(prova_id: str, value: Any, path: list[str]) -> ProvaPassConfig:
    entry = checked_object(
        value,
        path,
        allowed={
            "resultado",
            "runs",
            "show_by_default",
            "result",
            "clock",
            "speed",
            "abort_text",
        },
        required=set(),
    )
    resultado = checked_text(entry.get("resultado", prova_id), [*path, "resultado"], 3)
    if not PROVA_ID.match(resultado):
        raise ConfigError([*path, "resultado"], "bad_id", "a resultado id is 1 to 3 letters/digits")
    runs = entry.get("runs", "list_columns")
    if runs not in RUNS_MODES:
        raise ConfigError(
            [*path, "runs"], "not_one_of", f"must be one of {RUNS_MODES}", choices=list(RUNS_MODES)
        )
    result = _result(entry["result"], [*path, "result"]) if "result" in entry else None
    clock = _clock(entry["clock"], [*path, "clock"]) if "clock" in entry else None
    if result is None and clock is None:
        raise ConfigError(path, "nothing_to_show", "needs a 'result' or a 'clock' block")
    if result is not None and result.verdict is not None and clock is not None:
        refuse_clock_with_verdict([*path, "clock"])
    if result is not None and clock is not None:
        # With a clock the result appears when it stops (LIVESTACK-75).
        refuse_result_start_with_clock(entry["result"], [*path, "result"])
        # And the clock stops on one column's time (LIVESTACK-89).
        refuse_alternatives_with_clock(entry["result"], [*path, "result"])
    speed = _speed(entry["speed"], [*path, "speed"]) if "speed" in entry else None
    if speed is not None and clock is None:
        # The speed pill sits under the clock and is drawn only with it.
        raise ConfigError([*path, "speed"], "speed_needs_clock", "needs a 'clock' block too")
    return ProvaPassConfig(
        prova_id=prova_id,
        resultado=resultado,
        runs=runs,
        show_by_default=checked_bool(
            entry.get("show_by_default", True), [*path, "show_by_default"]
        ),
        result=result,
        clock=clock,
        speed=speed,
        abort_text=checked_text(
            entry.get("abort_text", DEFAULT_ABORT_TEXT),
            [*path, "abort_text"],
            ABORT_TEXT_MAX_LENGTH,
        ),
    )


def _result(value: Any, path: list[str]) -> ResultSpec:
    entry = checked_object(
        value,
        path,
        allowed={
            "column",
            "unit",
            "decimals",
            "penalties",
            "corrected_column",
            "extra",
            "verdict",
            "count",
            "seconds_before_end",
            "from_mark",
            "or",
        },
        required={"column"},
    )
    # First, so a number-only key next to a verdict is refused as that,
    # not as whatever else may be wrong with its value.
    verdict = checked_verdict(entry, path)
    corrected = entry.get("corrected_column")
    column = checked_text(entry["column"], [*path, "column"], MAX_COLUMN_LENGTH)
    return ResultSpec(
        column=column,
        unit=checked_text(
            entry.get("unit", ""), [*path, "unit"], MAX_UNIT_LENGTH, allow_empty=True
        ),
        decimals=checked_decimals(entry.get("decimals", 0), [*path, "decimals"]),
        penalties=checked_bool(entry.get("penalties", False), [*path, "penalties"]),
        corrected_column=(
            None
            if corrected is None
            else checked_text(corrected, [*path, "corrected_column"], MAX_COLUMN_LENGTH)
        ),
        extra=checked_extras(entry.get("extra", []), [*path, "extra"]),
        verdict=verdict,
        start=checked_result_start(entry, path),
        alternatives=checked_alternatives(entry, path, column),
    )


def _clock(value: Any, path: list[str]) -> ClockSpec:
    entry = checked_object(value, path, allowed={"column", "decimals", "unit"}, required={"column"})
    return ClockSpec(
        column=checked_text(entry["column"], [*path, "column"], MAX_COLUMN_LENGTH),
        decimals=checked_decimals(entry.get("decimals", 0), [*path, "decimals"]),
        unit=checked_text(
            entry.get("unit", "s"), [*path, "unit"], MAX_UNIT_LENGTH, allow_empty=True
        ),
    )


def _speed(value: Any, path: list[str]) -> SpeedSpec:
    entry = checked_object(
        value,
        path,
        allowed={"resultado", "column", "unit", "decimals", "seconds_before_end"},
        required={"resultado", "column"},
    )
    resultado = checked_text(entry["resultado"], [*path, "resultado"], 3)
    if not PROVA_ID.match(resultado):
        raise ConfigError([*path, "resultado"], "bad_id", "a resultado id is 1 to 3 letters/digits")
    return SpeedSpec(
        resultado=resultado,
        column=checked_text(entry["column"], [*path, "column"], MAX_COLUMN_LENGTH),
        unit=checked_text(
            entry.get("unit", ""), [*path, "unit"], MAX_UNIT_LENGTH, allow_empty=True
        ),
        decimals=checked_decimals(entry.get("decimals", 0), [*path, "decimals"]),
        seconds_before_end=(
            checked_seconds_before_end(entry["seconds_before_end"], [*path, "seconds_before_end"])
            if "seconds_before_end" in entry
            else None
        ),
    )
