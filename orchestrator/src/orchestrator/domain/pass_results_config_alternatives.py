"""The `or` alternatives of a result, in the pass-results configuration (LIVESTACK-89).

In Tração a run has either a time (the car completed the course, column
"Tempo") or a distance (it stopped on the way, column "Distância"): one
of the two columns has a value and the other is empty, run by run. A
`result` block may say which other columns to read when its own has no
value for the run:

    "result": {"column": "Tempo", "unit": "s", "decimals": 2,
               "or": [{"column": "Distância", "unit": "m", "decimals": 2}]}

The main column is tried first, then each alternative in the order
written; the first with a value is the one shown, with its own unit and
decimals ("23,03 s" or "15,81 m"). An alternative has `column` and may
have `unit`, `decimals`, `penalties`, `corrected_column` and `extra`,
each meaning what it means in the main block.

Refused here (pass_results_config.py calls these checks):

    `or` next to `verdict`        not_with_verdict (refused_key "or"): a word
                                  is not a number, the two are read differently
    `verdict` in an alternative   alternative_with_verdict
    an empty list                 no_alternatives: say nothing instead
    more than MAX_ALTERNATIVES    too_many
    a column used twice           same_column: the second could never be shown
    any other key                 unknown_key (the timing keys included: when
                                  the line appears is the main block's to say)
    a `clock` block in the prova  alternatives_not_with_clock: the clock stops
                                  on one column's time

How the line is then built is in pass_text.py.
"""

from dataclasses import dataclass
from typing import Any

from orchestrator.domain.pass_results_config_extras import ExtraSpec, checked_extras
from orchestrator.domain.pass_results_config_values import (
    MAX_COLUMN_LENGTH,
    MAX_UNIT_LENGTH,
    ConfigError,
    checked_bool,
    checked_decimals,
    checked_object,
    checked_text,
)

# A run has one result; three other places to look for it is already more
# than any prova seen (Tração has one).
MAX_ALTERNATIVES = 3
# The keys of one alternative.
ALTERNATIVE_KEYS = frozenset(
    {"column", "unit", "decimals", "penalties", "corrected_column", "extra"}
)


@dataclass(frozen=True)
class ResultAlternative:
    """Another column to show when the ones before it have no value for the run.

    The same fields, with the same meaning, as the number part of ResultSpec.
    """

    column: str
    unit: str = ""
    decimals: int = 0
    penalties: bool = False
    corrected_column: str | None = None
    extra: tuple[ExtraSpec, ...] = ()


def checked_alternatives(
    result_entry: dict, path: list[str], main_column: str
) -> tuple[ResultAlternative, ...]:
    """The `or` list of a `result` block; () when the block has none.

    `path` is the result block's ("provas.TRA.result"); `main_column` is
    its own column, already checked. Raises ConfigError for everything
    the module docstring lists except the clock, which the prova checks.
    """
    if "or" not in result_entry:
        return ()
    or_path = [*path, "or"]
    if "verdict" in result_entry:
        raise ConfigError(
            or_path,
            "not_with_verdict",
            "'or' does not apply to a verdict",
            refused_key="or",
        )
    value = result_entry["or"]
    if not isinstance(value, list):
        raise ConfigError(or_path, "wrong_type", "must be a list […]", expected="list")
    if not value:
        raise ConfigError(
            or_path, "no_alternatives", "needs at least one alternative, or leave 'or' out"
        )
    if len(value) > MAX_ALTERNATIVES:
        raise ConfigError(
            or_path,
            "too_many",
            f"at most {MAX_ALTERNATIVES} items",
            maximum=MAX_ALTERNATIVES,
        )
    alternatives: list[ResultAlternative] = []
    columns_already_read = [main_column]
    for index, item in enumerate(value):
        item_path = [*path, f"or[{index}]"]
        alternative = _alternative(item, item_path)
        if alternative.column in columns_already_read:
            raise ConfigError(
                [*item_path, "column"],
                "same_column",
                "this column is already read before this alternative",
                column=alternative.column,
            )
        columns_already_read.append(alternative.column)
        alternatives.append(alternative)
    return tuple(alternatives)


def refuse_alternatives_with_clock(result_entry: dict, result_path: list[str]) -> None:
    """An `or` list in the result of a prova that has a clock: refused.

    The clock counts up to one column's official time and the result
    appears when it stops (design §36); a run whose value is in another
    column has no time to stop on. Does nothing without an `or` key.
    """
    if "or" in result_entry:
        raise ConfigError(
            [*result_path, "or"],
            "alternatives_not_with_clock",
            "'or' does not apply to a prova with a clock: the clock reads one column",
            refused_key="or",
        )


def _alternative(value: Any, path: list[str]) -> ResultAlternative:
    if isinstance(value, dict) and "verdict" in value:
        # Said as what it is, not as an unknown key: a verdict is a real key
        # of the main block, so "unknown" would send the admin looking for a typo.
        raise ConfigError(
            [*path, "verdict"],
            "alternative_with_verdict",
            "an alternative is a number: 'verdict' does not apply to it",
        )
    entry = checked_object(value, path, allowed=set(ALTERNATIVE_KEYS), required={"column"})
    corrected = entry.get("corrected_column")
    return ResultAlternative(
        column=checked_text(entry["column"], [*path, "column"], MAX_COLUMN_LENGTH),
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
    )
