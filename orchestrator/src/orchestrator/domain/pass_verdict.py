"""Reading a run's verdict: "SIM (1 )" → "Passou" and "1 cone" (LIVESTACK-73).

Suspensão's obstacle columns hold, per attempt, a word and the cones
touched in brackets: "SIM (1 )", "NÃO (0 )", or null for an attempt not
run yet. For a prova whose `result` block has a `verdict`
(pass_results_config_verdict.py), pass_text.build_pass_text() asks
read_verdict() for the two parts of the line and joins them with "·":

    "SIM (0 )"  → "Passou"                 (zero is left out)
    "SIM (1 )"  → "Passou", "1 cone"
    "NÃO (2 )"  → "Não passou", "2 cones"
    "SIM"       → "Passou"                 (no brackets: the word alone)

Without `count` names the number is not shown. A null slot and the texts
that mean "no result" for a time ("-", "SPOILERS", …) mean "no result
yet" here too, so the wait for the official result (design §38) and the
outdated flag (§25) work unchanged. Anything else that is not a
configured word with an optional whole number in brackets is
`not_a_verdict`, with a detail quoting what was found.
"""

import re
from dataclasses import dataclass
from typing import Any

from orchestrator.domain.pass_results_config_verdict import VerdictSpec
from orchestrator.domain.results_table import means_no_result
from shared.models import PassResultProblem

# A word (anything without brackets), then optionally a bracketed part.
# The bracketed part is checked separately, so a bad count gets its own
# detail. Spaces are already collapsed when this is used.
WORD_AND_BRACKETS = re.compile(r"^(?P<word>[^()]+?) ?(?:\((?P<inside>[^()]*)\))?$")
WHOLE_NUMBER = re.compile(r"^[0-9]+$")


@dataclass(frozen=True)
class RunVerdict:
    """A run's verdict in words, or why there is none."""

    # The word's configured text ("Passou"), or None with a problem.
    shown: str | None = None
    # The count with its name ("1 cone"), or None (zero, no brackets, no names).
    count_words: str | None = None
    problem: PassResultProblem | None = None
    # English, for the page and "Testar": what was found.
    detail: str | None = None


def read_verdict(raw: Any, spec: VerdictSpec) -> RunVerdict:
    """The run's raw value as the verdict's words, or why it has none."""
    if raw is None:
        return RunVerdict(problem=PassResultProblem.NO_RESULT_YET, detail="empty")
    if isinstance(raw, bool | list | dict):
        return _not_a_verdict(f"{raw!r} is not a word")
    text = " ".join(str(raw).split())
    if means_no_result(text):
        return RunVerdict(problem=PassResultProblem.NO_RESULT_YET, detail=repr(text))

    match = WORD_AND_BRACKETS.match(text)
    if match is None:
        return _not_a_verdict(f"{text!r} is not a word with an optional count in brackets")
    word = match.group("word")
    shown = spec.shown_for_word(word)
    if shown is None:
        return _not_a_verdict(f"the word {word!r} is not in the verdict map (value {text!r})")

    inside = match.group("inside")
    if inside is None:
        # No brackets: the word alone.
        return RunVerdict(shown=shown)
    count_text = inside.strip()
    if not WHOLE_NUMBER.match(count_text):
        return _not_a_verdict(f"{text!r}: the brackets do not hold one whole number")
    count = int(count_text)
    if count == 0 or spec.count_names is None:
        return RunVerdict(shown=shown)
    return RunVerdict(shown=shown, count_words=f"{count} {spec.count_names.for_count(count)}")


def _not_a_verdict(detail: str) -> RunVerdict:
    return RunVerdict(problem=PassResultProblem.NOT_A_VERDICT, detail=detail)
