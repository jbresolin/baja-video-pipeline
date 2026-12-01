"""The `verdict` result of the pass-results configuration (LIVESTACK-73).

Suspensão's obstacle provas record a word per attempt, not a number:
"SIM (1 )" (passed, touching 1 cone), "NÃO (2 )" (not passed, 2 cones).
A prova's `result` block may say what each word shows and how to name the
number in brackets:

    "result": {"column": "Passou Obstáculo 1",
               "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
               "count": {"one": "cone", "other": "cones"}}     # optional

This module checks those two keys (pass_results_config.py calls it) and
holds VerdictSpec, what the text builder (pass_verdict.py) reads. Words
are stored by verdict_word_key(), so "NÃO", "Nao" and " não " are the same
word; two configured words that are the same that way are refused, since
the second could never be used.

Keys that need a number make no sense next to a word: `unit`, `decimals`,
`penalties`, `corrected_column` in the same block and a `clock` block in
the prova are refused (problem `not_with_verdict`, with the `refused_key`), even
when they hold their default value, so a configuration never says
something the line will not do.
"""

import unicodedata
from dataclasses import dataclass
from typing import Any

from orchestrator.domain.pass_results_config_values import (
    MAX_NAME_LENGTH,
    ConfigError,
    PenaltyNames,
    checked_names_by_count,
    checked_text,
    map_entries,
)

# The `result` keys that only make sense for a number.
NUMBER_ONLY_KEYS = ("unit", "decimals", "penalties", "corrected_column")


@dataclass(frozen=True)
class VerdictSpec:
    """A result that is a word: what each word shows, and the names of its count."""

    # verdict_word_key(word) → the text shown: {"sim": "Passou", "nao": "Não passou"}.
    shown_by_word_key: dict[str, str]
    # Names of the number in brackets ("1 cone", "2 cones"); None = not shown.
    count_names: PenaltyNames | None = None

    def shown_for_word(self, word: str) -> str | None:
        """The text for `word` as the judges wrote it, or None when it is not configured."""
        return self.shown_by_word_key.get(verdict_word_key(word))


def verdict_word_key(word: str) -> str:
    """How words are compared: "NÃO", "Nao" and " não " all become "nao".

    Accents are removed (each letter split from its accent, the accents
    dropped), then lower case, then single spaces with none around.
    """
    split_from_accents = unicodedata.normalize("NFKD", word)
    letters = "".join(
        character for character in split_from_accents if not unicodedata.combining(character)
    )
    return " ".join(letters.casefold().split())


def checked_verdict(result_entry: dict, path: list[str]) -> VerdictSpec | None:
    """The `verdict` and `count` of a `result` block, or None for a number result.

    `path` is the result block's ("provas.ST1.result"). Raises ConfigError
    for a bad verdict map, a bad count, a count without a verdict, or a
    number-only key next to a verdict.
    """
    if "verdict" not in result_entry:
        if "count" in result_entry:
            raise ConfigError(
                [*path, "count"], "count_needs_verdict", "'count' needs a 'verdict' next to it"
            )
        return None
    for key in NUMBER_ONLY_KEYS:
        if key in result_entry:
            raise ConfigError(
                [*path, key],
                "not_with_verdict",
                f"'{key}' does not apply to a verdict",
                refused_key=key,
            )
    shown_by_word_key = _verdict_words(result_entry["verdict"], [*path, "verdict"])
    count_names = None
    if "count" in result_entry:
        count_names = checked_names_by_count(result_entry["count"], [*path, "count"])
    return VerdictSpec(shown_by_word_key=shown_by_word_key, count_names=count_names)


def refuse_clock_with_verdict(clock_path: list[str]) -> None:
    """A `clock` block next to a verdict result: there is no time to stop the clock on."""
    raise ConfigError(
        clock_path,
        "not_with_verdict",
        "a verdict result has no time for a clock",
        refused_key="clock",
    )


def _verdict_words(value: Any, path: list[str]) -> dict[str, str]:
    """The verdict map, checked, keyed by verdict_word_key(); "_comment" keys left out."""
    entries = map_entries(value, path)
    if not entries:
        raise ConfigError(path, "empty_verdict", "needs at least one word")
    shown_by_word_key: dict[str, str] = {}
    for word, shown in entries:
        word_path = [*path, word]
        checked_text(word, word_path, MAX_NAME_LENGTH)
        key = verdict_word_key(word)
        if key in shown_by_word_key:
            raise ConfigError(
                word_path,
                "same_verdict_word",
                "the same word as another one (case, accents and spaces do not count)",
                word=word,
            )
        shown_by_word_key[key] = checked_text(shown, word_path, MAX_NAME_LENGTH)
    return shown_by_word_key
