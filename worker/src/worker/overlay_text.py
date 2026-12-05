"""Measuring and cutting the overlay's text (worker.overlay draws it).

A pill's text is a list of TextRun: pieces drawn one after the other, each
in the normal or the muted colour, with its own letter-spacing, and with
the theme's part gap (--space-3) around the "·" separators (and around the
result pill's "→", which is drawn as a shape: worker.overlay_arrow). The
functions here answer "how wide is this at that font size?", "cut it to
fit" and "shrink, then cut" (fit_runs).
"""

from dataclasses import dataclass, replace
from functools import lru_cache

from PIL import ImageFont

from worker import overlay_tokens as theme
from worker.overlay_arrow import arrow_width

ELLIPSIS = "…"
# Font sizes tried, as fractions of the theme's size, before cutting the text.
SHRINK_STEPS = (1.0, 0.95, 0.9, 0.85, 0.8, 0.75)
# A time's unit in the result line ("11,32 m", "66 s") is drawn this much
# smaller than the line's Bebas Neue, as typed, in Roboto Condensed (the
# units' font, unit_font below; LIVESTACK-78). Before, it was a Bebas capital
# at 0.65 (LIVESTACK-53). The clock's unit uses 0.7 of its 80 px digits
# (worker.overlay_clock.UNIT_FONT_SIZE_RATIO); beside the line's 30 px
# text a 0.7 "s" (x-height 11 px) looked thin and lost, so the result line
# takes 0.75: its "s" is about 57 % of the Bebas digits' height (the
# clock's, 53 %). Proposed on the golden images for João (0.65, 0.7 and 0.8
# were tried). The preview's CSS has the same number (.ovl-unit in
# review_ui/static/css/overlay_preview.css; change both).
UNIT_SIZE_RATIO = 0.75


@dataclass(frozen=True)
class TextRun:
    text: str
    muted: bool = False
    # Letter-spacing as a fraction of the font size (CSS `letter-spacing: 0.06em`).
    tracking_em: float = 0.0
    # The theme's part gap before/after this run (around a "·" separator).
    gap_before: bool = False
    gap_after: bool = False
    # Drawn as the arrow shape (worker.overlay_arrow), not as glyphs; its
    # text is "→" only so the runs still read as the line they stand for.
    arrow: bool = False
    # The run's size as a fraction of the pill's font size, on the same
    # baseline (UNIT_SIZE_RATIO for a unit).
    size_ratio: float = 1.0
    # Drawn in the units' font (Roboto Condensed, which has lowercase
    # letters) instead of Bebas Neue: a time's unit in the result line.
    in_unit_font: bool = False


@lru_cache(maxsize=64)
def font(size_px: float) -> ImageFont.FreeTypeFont:
    """The vendored Bebas Neue at `size_px` (fractional sizes allowed)."""
    return ImageFont.truetype(theme.font_path(), size_px)


@lru_cache(maxsize=16)
def unit_font(size_px: float) -> ImageFont.FreeTypeFont:
    """The vendored Roboto Condensed Medium at `size_px`: the clock's and the speed's units.

    It has lowercase letters, which Bebas Neue lacks (LIVESTACK-76).
    """
    return ImageFont.truetype(theme.unit_font_path(), size_px)


def font_for_run(run: TextRun, font_px: float) -> ImageFont.FreeTypeFont:
    """The font one run is drawn in, at its own size (`font_px` is the pill's).

    Bebas Neue, or Roboto Condensed for a run marked in_unit_font.
    """
    run_px = font_px * run.size_ratio
    if run.in_unit_font:
        return unit_font(run_px)
    return font(run_px)


def run_width(run: TextRun, font_px: float, scale: float) -> float:
    """Width of one run: its glyphs, its letter-spacing after each character, its gaps."""
    if run.arrow:
        width = arrow_width(font_px)
    else:
        run_px = font_px * run.size_ratio
        glyphs = font_for_run(run, font_px).getlength(run.text)
        width = glyphs + len(run.text) * run.tracking_em * run_px
    gap = theme.ROLE_PART_GAP_PX * scale
    return width + gap * (int(run.gap_before) + int(run.gap_after))


def runs_width(runs: list[TextRun], font_px: float, scale: float) -> float:
    return sum(run_width(run, font_px, scale) for run in runs)


def truncate_runs(
    runs: list[TextRun], font_px: float, available: float, scale: float, ellipsis: str = ELLIPSIS
) -> list[TextRun]:
    """The runs cut from the end, with `ellipsis` added, so they fit in `available` pixels.

    Characters are removed from the last run first; a run that loses all its
    text is dropped, and so is a separator left dangling at the end. The
    ellipsis takes the colour of the run it ends. At worst only the
    ellipsis is left.
    """
    kept = list(runs)
    while kept:
        last = kept[-1]
        if last.gap_before and last.gap_after:
            # Never end on a "·" separator (or a "→" arrow).
            kept.pop()
            continue
        candidate = [*kept[:-1], replace(last, text=last.text.rstrip() + ellipsis)]
        if runs_width(candidate, font_px, scale) <= available:
            return candidate
        if len(last.text) <= 1:
            kept.pop()
        else:
            kept[-1] = replace(last, text=last.text[:-1])
    return [TextRun(ellipsis)]


def fit_runs(
    runs: list[TextRun], full_px: float, available: float, scale: float
) -> tuple[list[TextRun], float]:
    """Shrink the font step by step until the runs fit; at 75 % cut them with an ellipsis."""
    for step in SHRINK_STEPS:
        font_px = full_px * step
        if runs_width(runs, font_px, scale) <= available:
            return runs, font_px
    font_px = full_px * SHRINK_STEPS[-1]
    return truncate_runs(runs, font_px, available, scale, ELLIPSIS), font_px
