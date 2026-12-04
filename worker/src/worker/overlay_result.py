"""The result pill: the passagem's official result under the lower third (LIVESTACK-47).

The orchestrator sends the line ready to draw (ProcessTask.pass_result_text,
e.g. "66 s · 4 cones → 86 s"); the worker never fetches results itself.
Here it becomes text runs, like the role pill's:

    66 s  ·  4 CONES  →  86 s
    words    muted "·"   the arrow, drawn as a shape (worker.overlay_arrow)

with the theme's part gap (--space-3) around each "·" and "→". The words
are Bebas Neue capitals, except the time's unit (in the first part and
after the "→"): it is taken from the line before the capitals and drawn
as typed ("s", "m") in the units' font, Roboto Condensed, smaller
(UNIT_SIZE_RATIO) and muted, like the clock's unit (LIVESTACK-78; before,
a small Bebas capital, LIVESTACK-53). Other words ("CONES") stay full-size
capitals. The pill is
sized like a row of the theme's scoreboard (--board-row-height, --size-board),
so a penalty count stays readable at 1080p, and fits like the other pills:
shrink to 75 %, then cut with an ellipsis (never ending on a "·" or "→").

When the result starts at a moment of the clip (LIVESTACK-75), the pill
is saved as a PNG of its own (write_timed_result) for ffmpeg to lay on
from there (shared.ffmpeg_timed_result).
"""

import re
from pathlib import Path

from shared.ffmpeg_timed_result import TimedResultOverlay
from worker import overlay_tokens as theme
from worker.overlay_arrow import ARROW
from worker.overlay_draw import PillLayout, PlacedImage
from worker.overlay_text import UNIT_SIZE_RATIO, TextRun, fit_runs, runs_width

SEPARATOR = "·"
# A "·" or "→" with the spaces around it; the brackets keep it in the split.
_SEPARATOR_OR_ARROW = re.compile(rf"\s*([{SEPARATOR}{ARROW}])\s*")
# A time with its unit, "66 s" or "66,5 seg": the number (and its space), the unit.
_TIME_WITH_UNIT = re.compile(r"^(\d[\d.,]*\s+)(\S.*)$")


def result_runs(result_text: str) -> list[TextRun]:
    """The result line as runs: words in capitals, a muted "·", and "→" as an arrow run.

    Bebas Neue has no lowercase, so the words are set in capitals
    ("SAÍDAS"); a time's unit is a smaller run after its number, kept as
    typed for the units' font. The line is split before anything is
    capitalised, or the unit's case would be lost. Empty pieces are
    skipped, a "·" or "→" right after another one is left out, and none is
    left at either end.
    """
    runs: list[TextRun] = []
    pieces = _SEPARATOR_OR_ARROW.split(result_text.strip())
    for index, piece in enumerate(pieces):
        # re.split with a group alternates: words, separator, words, ...
        is_separator = index % 2 == 1
        if not is_separator:
            if piece.strip():
                # The time comes first, and the corrected time after the arrow.
                is_time = not runs or runs[-1].arrow
                runs.extend(_word_runs(piece.strip(), is_time))
            continue
        if not runs or _is_separator(runs[-1]):
            continue
        if piece == ARROW:
            runs.append(TextRun(ARROW, gap_before=True, gap_after=True, arrow=True))
        else:
            runs.append(TextRun(SEPARATOR, muted=True, gap_before=True, gap_after=True))
    if runs and _is_separator(runs[-1]):
        runs.pop()
    return runs


def _word_runs(words: str, is_time: bool) -> list[TextRun]:
    """A part's words as one run in capitals; a time's unit as typed, after its number.

    The unit is muted, in the units' font, without the line's letter-spacing,
    as the clock's unit is drawn (worker.overlay_clock).
    """
    tracking = theme.RESULT_TRACKING_EM
    time = _TIME_WITH_UNIT.match(words) if is_time else None
    if time is None:
        return [TextRun(words.upper(), tracking_em=tracking)]
    number, unit_as_typed = time.groups()
    return [
        TextRun(number, tracking_em=tracking),
        TextRun(unit_as_typed, muted=True, size_ratio=UNIT_SIZE_RATIO, in_unit_font=True),
    ]


def _is_separator(run: TextRun) -> bool:
    return run.gap_before and run.gap_after


def layout_result_pill(runs: list[TextRun], max_width: float, scale: float) -> PillLayout:
    """The result pill: --board-row-height tall, --size-board text, --space-4 each side."""
    height = theme.RESULT_PILL_HEIGHT_PX * scale
    padding = theme.RESULT_PILL_PADDING_PX * scale
    runs, font_px = fit_runs(runs, theme.RESULT_FONT_PX * scale, max_width - 2 * padding, scale)
    return PillLayout(
        2 * padding + runs_width(runs, font_px, scale), height, runs, padding, font_px
    )


def write_timed_result(
    result: PlacedImage, *, cut_in_s: float, start_s: float, directory: Path, stem: str
) -> TimedResultOverlay:
    """Save the result pill's own image (LIVESTACK-75) and say how ffmpeg lays it on.

    `result` is OverlayLayout.result (the pill exactly as the clock's
    freeze shows it); `start_s` is ProcessTask.pass_result_start_s. Saved
    as <stem>.result.png, the name the clock's result image has too (a
    clip never has both), so the process task cleans it up the same way.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stem}.result.png"
    result.image.save(path, format="PNG")
    return TimedResultOverlay(
        png=path, position=result.position, cut_in_s=cut_in_s, start_s=start_s
    )
