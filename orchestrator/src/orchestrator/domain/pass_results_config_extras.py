"""The `extra` columns of a result, in the pass-results configuration (LIVESTACK-47).

A `result` block may end its line with more columns' values for the same
run, "· 8 obstáculos" (Suspensão's obstacles, design §32):

    "extra": [{"column": "Obstáculos",
               "unit": {"one": "obstáculo", "other": "obstáculos"}}]

Moved out of pass_results_config.py with the result's alternatives
(LIVESTACK-89, pass_results_config_alternatives.py): an alternative may
have extras of its own, read by the same function.
"""

from dataclasses import dataclass
from typing import Any

from orchestrator.domain.pass_results_config_values import (
    MAX_COLUMN_LENGTH,
    MAX_UNIT_LENGTH,
    ConfigError,
    PenaltyNames,
    checked_decimals,
    checked_names_by_count,
    checked_object,
    checked_text,
)

# More than this would not fit the pill anyway.
MAX_EXTRAS = 4


@dataclass(frozen=True)
class ExtraSpec:
    """One more column's value at the end of the line: "· 8 obstáculos".

    `unit` is fixed text, or names by count like a penalty's
    ({"one": "obstáculo", "other": "obstáculos"}: "1 obstáculo", "8 obstáculos").
    """

    column: str
    unit: str | PenaltyNames = ""
    decimals: int = 0


def checked_extras(value: Any, path: list[str]) -> tuple[ExtraSpec, ...]:
    """The `extra` list of a result or of an alternative; `path` ends in "extra"."""
    if not isinstance(value, list):
        raise ConfigError(path, "wrong_type", "must be a list […]", expected="list")
    if len(value) > MAX_EXTRAS:
        raise ConfigError(path, "too_many", f"at most {MAX_EXTRAS} items", maximum=MAX_EXTRAS)
    return tuple(
        _extra(item, [*path[:-1], f"{path[-1]}[{index}]"]) for index, item in enumerate(value)
    )


def _extra(value: Any, path: list[str]) -> ExtraSpec:
    entry = checked_object(value, path, allowed={"column", "unit", "decimals"}, required={"column"})
    unit = entry.get("unit", "")
    return ExtraSpec(
        column=checked_text(entry["column"], [*path, "column"], MAX_COLUMN_LENGTH),
        # Text, or names by count like a penalty's: {"one": …, "other": …}.
        unit=(
            checked_names_by_count(unit, [*path, "unit"])
            if isinstance(unit, dict)
            else checked_text(unit, [*path, "unit"], MAX_UNIT_LENGTH, allow_empty=True)
        ),
        decimals=checked_decimals(entry.get("decimals", 0), [*path, "decimals"]),
    )
