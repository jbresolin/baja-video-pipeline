"""The result line as parts: from the text the orchestrator sends to structured data.

The orchestrator sends the passagem's official result ready to read
(ProcessTask.pass_result_text, e.g. "66 s · 4 cones → 86 s"). The layout
styles its pieces differently (the time's unit small and muted, the "·"
muted, the "→" drawn as a shape), so the data document carries the line
as parts in reading order (shared.layout_engine.data_document.ResultPart):

    66 s        value      number "66", unit "s" (as typed: "s", "m")
    ·           separator
    4 cones     text
    →           arrow
    86 s        value

Only the first part, and the part after an arrow, are read as a value: a
number, a space and its unit ("66 s", "11,32 m"). Anything else is text
("4 cones", "passou"). Empty pieces are skipped, a "·" or "→" right after
another one is left out, and none is left at either end.
"""

import re

from shared.layout_engine.data_document import ResultPart

SEPARATOR = "·"
ARROW = "→"
# A "·" or "→" with the spaces around it; the brackets keep it in the split.
_SEPARATOR_OR_ARROW = re.compile(rf"\s*([{SEPARATOR}{ARROW}])\s*")
# A time with its unit, "66 s" or "66,5 seg": the number, the space, the unit.
_VALUE_WITH_UNIT = re.compile(r"^(\d[\d.,]*)\s+(\S.*)$")
_JOINING_KINDS = ("separator", "arrow")


def result_parts(result_text: str) -> list[ResultPart]:
    """The result line split into its parts, in reading order."""
    parts: list[ResultPart] = []
    pieces = _SEPARATOR_OR_ARROW.split(result_text.strip())
    for index, piece in enumerate(pieces):
        # re.split with a group alternates: words, separator, words, ...
        is_joining = index % 2 == 1
        if not is_joining:
            if piece.strip():
                # The time comes first, and the corrected time after the arrow.
                may_be_value = not parts or parts[-1].kind == "arrow"
                parts.append(_words_part(piece.strip(), may_be_value))
            continue
        if not parts or parts[-1].kind in _JOINING_KINDS:
            continue
        parts.append(ResultPart(kind="arrow" if piece == ARROW else "separator"))
    if parts and parts[-1].kind in _JOINING_KINDS:
        parts.pop()
    return parts


def _words_part(words: str, may_be_value: bool) -> ResultPart:
    """One piece of the line: a value with its unit when it reads as one, else text."""
    value = _VALUE_WITH_UNIT.match(words) if may_be_value else None
    if value is None:
        return ResultPart(kind="text", text=words)
    number, unit_as_typed = value.groups()
    return ResultPart(kind="value", number=number, unit=unit_as_typed)
