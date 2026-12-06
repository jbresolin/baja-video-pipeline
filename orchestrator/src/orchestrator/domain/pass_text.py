"""The overlay's result line for one passagem (LIVESTACK-47).

The one function that turns the results API's table, the prova's
configuration and the passagem into the text burned into the clip. The
render task, the job page, the "clip no longer matches" check and the
Settings page's "Testar" all ask build_pass_text(), so they always agree.

    car 26, passagem 2 of the 2026 Manobrabilidade → "66 s · 4 cones → 86 s"
    car 2, passagem 1                              → "58 s · 8 cones, 2 saídas de pista → 118 s"
    car 26, passagem 1 (a clean run)               → "59 s"
    car 1, passagem 2 of a Suspensão with an extra → "37,81 s · 8 obstáculos"
                                                      (or "· 1 obstáculo", names by count)
    car 14, attempt 1 at a Suspensão obstacle      → "Passou · 1 cone"
                                                      (a `verdict` result, LIVESTACK-73)

The time, then its penalties by their configured names, then "→" and the
corrected value when it differs from the time (as shown, i.e. after
rounding to the configured decimals), then each `extra` column's value
for the same run. An extra with no value for the run is left out; the
time alone is still the result. Numbers are written the Brazilian way
(decimal comma), with exactly the configured decimals.

A `verdict` result (LIVESTACK-73) starts with the run's word as
configured and its count instead of the time ("Passou · 1 cone"; read by
pass_verdict.py), then the `extra` columns as above. It has no unit,
penalties or corrected value (the configuration refuses them).

Whichever column has a value (LIVESTACK-89, design §50): a number result
may list alternatives under `or` (Tração: "Tempo", or else "Distância").
The main column is read first, then each alternative in order, and the
first that has a value for the run makes the whole line, with its own
unit, decimals, penalties, corrected column and extras:

    car 2, passagem 2 of Tração (it finished)    → "23,03 s"   (column "Tempo")
    car 2, passagem 1 (it stopped on the way)    → "15,81 m"   (column "Distância")

"Has no value" is exactly "no result yet" (an empty slot, a dash,
spoilers) or a passagem past the column's list. Anything else stops the
search and is reported as it is: a value that is there but is not a
number, a column the table does not have, a car not in the table. A
judge's typo must be seen, not papered over by another column. When no
column has a value the answer is the main column's, as without `or`.
"""

import logging
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from orchestrator.domain.pass_results_config import (
    ExtraSpec,
    PenaltyNames,
    ProvaPassConfig,
    ResultAlternative,
    ResultSpec,
    VerdictSpec,
)
from orchestrator.domain.pass_verdict import read_verdict
from orchestrator.domain.results_table import (
    ResultsTable,
    RunNumber,
    find_run,
    penalties_in,
    run_number,
)
from shared.models import PassResultProblem

logger = logging.getLogger(__name__)

# The longest line a task carries (shared.models.common.PassResultText).
# The overlay shrinks and cuts long lines anyway; this only keeps a
# configuration with many long penalty names from breaking the task.
MAX_TEXT_LENGTH = 300
ELLIPSIS = "…"
PART_SEPARATOR = " · "
PENALTY_SEPARATOR = ", "
CORRECTED_ARROW = " → "

# Penalty kinds already logged as unknown, so a busy job page does not log
# the same warning on every view.
_logged_unknown_kinds: set[str] = set()


@dataclass(frozen=True)
class PassText:
    """The line, or why there is none."""

    text: str | None = None
    problem: PassResultProblem | None = None
    detail: str | None = None
    # Icon classes the configuration has no names for (shown by class name).
    unknown_penalties: tuple[str, ...] = ()
    # The column the line's value came from: the result's own, or the
    # alternative's that had one (LIVESTACK-89). None without a line.
    column: str | None = None


def format_number(value: Decimal, decimals: int) -> str:
    """66 → "66"; 59.44 with 1 decimal → "59,4"; 59.45 → "59,5" (half up, as people round)."""
    step = Decimal(1).scaleb(-decimals)
    return str(value.quantize(step, rounding=ROUND_HALF_UP)).replace(".", ",")


def with_unit(number_text: str, unit: str) -> str:
    return f"{number_text} {unit}" if unit else number_text


def extra_text(value: Decimal, extra: ExtraSpec) -> str:
    """An extra column's value with its unit: "8 obstáculos", "1 obstáculo".

    A unit given as names by count takes "one" when the number *as shown*
    is exactly 1 (so 0, 2 and 1,5 take "other"), like penalty names.
    """
    shown = format_number(value, extra.decimals)
    unit = extra.unit
    if isinstance(unit, PenaltyNames):
        is_one = Decimal(shown.replace(",", ".")) == 1
        unit = unit.one if is_one else unit.other
    return with_unit(shown, unit)


def run_value(
    table: ResultsTable, config: ProvaPassConfig, column: str, car_number: int, passagem: int
) -> RunNumber:
    """One column's value for the car's passagem, as a number (or why there is none).

    Also what the running clock reads for its official time (LIVESTACK-48).
    """
    lookup = find_run(table, config.runs, column, car_number, passagem)
    if lookup.cell is None:
        return RunNumber(problem=lookup.problem, detail=lookup.detail)
    return run_number(lookup.cell.raw)


def build_pass_text(
    table: ResultsTable,
    config: ProvaPassConfig,
    penalty_names: dict[str, PenaltyNames],
    car_number: int,
    passagem: int,
) -> PassText:
    spec = config.result
    if spec is None:
        return PassText(problem=PassResultProblem.NOT_CONFIGURED, detail="no 'result' block")
    if spec.verdict is not None:
        return _verdict_line(table, config, spec, car_number, passagem)
    # The main column first, then each alternative in the order written
    # (LIVESTACK-89); without `or` this is the main column alone, as before.
    main_outcome: PassText | None = None
    for reading in columns_to_read(spec):
        outcome = _number_line(table, config, reading, penalty_names, car_number, passagem)
        if not _column_has_no_value(outcome):
            # A line, or a problem that another column must not hide.
            return outcome
        if main_outcome is None:
            main_outcome = outcome
    # No column has a value for the run: what the main column says, as without `or`.
    return main_outcome


def columns_to_read(spec: ResultSpec) -> list[ResultAlternative]:
    """A number result's columns in the order they are tried: its own, then its `or` list.

    The main block is written as an alternative so that one function
    builds the line for whichever column has the value.
    """
    main = ResultAlternative(
        column=spec.column,
        unit=spec.unit,
        decimals=spec.decimals,
        penalties=spec.penalties,
        corrected_column=spec.corrected_column,
        extra=spec.extra,
    )
    return [main, *spec.alternatives]


def _column_has_no_value(outcome: PassText) -> bool:
    """True when a column simply has nothing for the run, so the next one is tried.

    An empty slot, a dash, spoilers (`no_result_yet`) or a passagem past
    the column's list (`no_such_run`). Every other problem is a real one.
    """
    return outcome.problem in (PassResultProblem.NO_RESULT_YET, PassResultProblem.NO_SUCH_RUN)


def _verdict_line(
    table: ResultsTable, config: ProvaPassConfig, spec: ResultSpec, car_number: int, passagem: int
) -> PassText:
    """A verdict result's whole line, "Passou · 1 cone · 2 tentativas" (LIVESTACK-73)."""
    lookup = find_run(table, config.runs, spec.column, car_number, passagem)
    if lookup.cell is None:
        return PassText(problem=lookup.problem, detail=lookup.detail)
    start = _verdict_start(lookup.cell.raw, spec.verdict)
    if start.text is None:
        return start
    text = start.text + _extras_text(table, config, spec.extra, car_number, passagem)
    return PassText(text=_shortened(text), column=spec.column)


def _number_line(
    table: ResultsTable,
    config: ProvaPassConfig,
    reading: ResultAlternative,
    penalty_names: dict[str, PenaltyNames],
    car_number: int,
    passagem: int,
) -> PassText:
    """The whole line from one column, "66 s · 4 cones → 86 s", or why that column has none."""
    lookup = find_run(table, config.runs, reading.column, car_number, passagem)
    if lookup.cell is None:
        return PassText(problem=lookup.problem, detail=lookup.detail)
    time = run_number(lookup.cell.raw)
    if time.value is None:
        return PassText(problem=time.problem, detail=time.detail)
    shown_time = format_number(time.value, reading.decimals)
    text = with_unit(shown_time, reading.unit)

    unknown: list[str] = []
    if reading.penalties:
        words = []
        for kind, count in penalties_in(lookup.cell.display):
            names = penalty_names.get(kind)
            if names is None:
                unknown.append(kind)
                _log_unknown_kind(kind, config.prova_id)
                words.append(f"{count} {kind}")
            else:
                words.append(f"{count} {names.for_count(count)}")
        if words:
            text += PART_SEPARATOR + PENALTY_SEPARATOR.join(words)

    if reading.corrected_column:
        corrected = run_value(table, config, reading.corrected_column, car_number, passagem)
        # No corrected value yet: the time alone is still the official time.
        if corrected.value is not None:
            shown_corrected = format_number(corrected.value, reading.decimals)
            if shown_corrected != shown_time:
                text += CORRECTED_ARROW + with_unit(shown_corrected, reading.unit)
    text += _extras_text(table, config, reading.extra, car_number, passagem)
    return PassText(text=_shortened(text), unknown_penalties=tuple(unknown), column=reading.column)


def _verdict_start(raw, verdict: VerdictSpec) -> PassText:
    """A verdict result's start, "Passou · 1 cone", or why there is none (LIVESTACK-73)."""
    words = read_verdict(raw, verdict)
    if words.shown is None:
        return PassText(problem=words.problem, detail=words.detail)
    if words.count_words is None:
        return PassText(text=words.shown)
    return PassText(text=words.shown + PART_SEPARATOR + words.count_words)


def _extras_text(
    table: ResultsTable,
    config: ProvaPassConfig,
    extras: tuple[ExtraSpec, ...],
    car_number: int,
    passagem: int,
) -> str:
    """ "· <value> <unit>" for each of `extras` with a value for the run; "" for none."""
    text = ""
    for extra in extras:
        value = run_value(table, config, extra.column, car_number, passagem)
        if value.value is not None:
            text += PART_SEPARATOR + extra_text(value.value, extra)
    return text


def _shortened(text: str) -> str:
    """The line cut to MAX_TEXT_LENGTH, ending in "…" when it was cut."""
    if len(text) > MAX_TEXT_LENGTH:
        return text[: MAX_TEXT_LENGTH - 1].rstrip() + ELLIPSIS
    return text


def _log_unknown_kind(kind: str, prova_id: str) -> None:
    if kind not in _logged_unknown_kinds:
        _logged_unknown_kinds.add(kind)
        logger.warning(
            "results API penalty icon %r (prova %s) has no name in the pass-results"
            " configuration; shown by its class name",
            kind,
            prova_id,
        )
