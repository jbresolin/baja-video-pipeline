"""When the result line appears, in the pass-results configuration (LIVESTACK-75).

A prova without a clock showed its result for the whole clip: on a
Suspensão clip that gives the outcome away before the car reaches the
obstacle. Its `result` block may now say when the result appears:

    "result": {"column": "Passou Obstáculo 1",
               "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
               "from_mark": true}             # from the reviewer's "Resultado" mark

    "result": {"column": "Tempo", "unit": "s",
               "seconds_before_end": 3}       # for the last 3 s of the clip

Neither key: the whole clip, as before. Both: refused (problem
`not_both`), a result has one start. With a `clock` block in the prova:
refused too (`not_with_clock`), because the result already appears when
the clock stops (design §36). Both refusals go by the key being there,
whatever its value (`"from_mark": false` included), like the verdict's
number-only keys: a configuration never says something the line will
not do. `seconds_before_end` is checked like the speed's (more than 0,
at most 30, decimals allowed).

This module checks the two keys (pass_results_config.py calls it); where
the result then starts is worked out by domain/result_start.py.
"""

from dataclasses import dataclass

from orchestrator.domain.pass_results_config_values import (
    ConfigError,
    checked_bool,
    checked_seconds_before_end,
)

# The `result` keys that say when the result appears.
RESULT_START_KEYS = ("seconds_before_end", "from_mark")


@dataclass(frozen=True)
class ResultStartSpec:
    """When a result appears: the whole clip (the default), the last N s, or from the mark."""

    # N: the result is shown for the last N seconds of the clip. None = not this way.
    seconds_before_end: float | None = None
    # True: the result is shown from the reviewer's "Resultado" mark (the
    # whole clip while there is none).
    from_mark: bool = False


WHOLE_CLIP = ResultStartSpec()


def checked_result_start(result_entry: dict, path: list[str]) -> ResultStartSpec:
    """The `seconds_before_end` or `from_mark` of a `result` block; WHOLE_CLIP without them.

    `path` is the result block's ("provas.ST1.result"). Raises ConfigError
    for a bad value, or when both keys are there.
    """
    has_seconds = "seconds_before_end" in result_entry
    has_mark = "from_mark" in result_entry
    if has_seconds and has_mark:
        raise ConfigError(
            [*path, "from_mark"],
            "not_both",
            "use 'seconds_before_end' or 'from_mark', not both",
            refused_key="from_mark",
            other_key="seconds_before_end",
        )
    if has_seconds:
        seconds = checked_seconds_before_end(
            result_entry["seconds_before_end"], [*path, "seconds_before_end"]
        )
        return ResultStartSpec(seconds_before_end=seconds)
    if has_mark:
        return ResultStartSpec(
            from_mark=checked_bool(result_entry["from_mark"], [*path, "from_mark"])
        )
    return WHOLE_CLIP


def refuse_result_start_with_clock(result_entry: dict, result_path: list[str]) -> None:
    """A start key in the result of a prova that has a clock: refused.

    With a clock the result appears when the clock stops (design §36), so
    a second way to say when would contradict it. Does nothing when the
    result block has neither key.
    """
    for key in RESULT_START_KEYS:
        if key in result_entry:
            raise ConfigError(
                [*result_path, key],
                "not_with_clock",
                f"'{key}' does not apply to a prova with a clock: "
                "the result appears when the clock stops",
                refused_key=key,
            )
