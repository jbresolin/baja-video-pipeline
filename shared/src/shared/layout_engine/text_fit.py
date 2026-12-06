"""Measuring text, and making it fit the room it has.

A line of text is a list of runs (shared.layout_engine.text_runs). Its
width at a font size is each run's letters, plus its letter spacing after
every letter (as a browser adds it), plus the gaps around it.

When the line is wider than its room, the element's ``overflow`` decides:

* shrink    try the font at each step (100 %, 95 %, … 75 %) until the
            line fits; at the last step cut it with an ellipsis
* ellipsis  cut it at full size
* wrap      break it at spaces into at most N lines, the last cut if needed
* none      leave it as it is

Cutting removes letters from the end, drops a run that lost them all and
never leaves a separator ("·", "→") dangling before the ellipsis.
"""

from dataclasses import dataclass, replace

from PIL import ImageFont

from shared.layout_engine.fonts import load_font
from shared.layout_engine.lengths import Length, LengthContext, to_pixels
from shared.layout_engine.model_text import Overflow
from shared.layout_engine.text_runs import Run


@dataclass(frozen=True)
class FittedText:
    """A text element's runs after fitting: line by line, and the font size they ended at."""

    lines: list[list[Run]]
    font_px: float
    # The widest line.
    width: float


def run_font(run: Run, font_px: float) -> ImageFont.FreeTypeFont:
    """The font one run is drawn in, at its own size (`font_px` is the element's)."""
    return load_font(run.font_path, font_px * run.size_ratio)


def pixels_of(length: Length, scale: float, font_px: float) -> float:
    """A run's length in real pixels: "px" by the scale, "em" by the given font size."""
    return to_pixels(length, LengthContext(scale, 0.0, 0.0, font_px))


def arrow_width(run: Run, font_px: float) -> float:
    """How wide an arrow run is at this font size (its gaps not included)."""
    return run.arrow.length_em * font_px


def run_width(run: Run, font_px: float, scale: float) -> float:
    """Width of one run: its letters, its letter spacing after each one, its gaps."""
    if run.arrow is not None:
        width = arrow_width(run, font_px)
    else:
        own_px = font_px * run.size_ratio
        letters = run_font(run, font_px).getlength(run.text)
        width = letters + len(run.text) * pixels_of(run.letter_spacing, scale, own_px)
    gaps = pixels_of(run.gap_before, scale, font_px) + pixels_of(run.gap_after, scale, font_px)
    return width + gaps


def runs_width(runs: list[Run], font_px: float, scale: float) -> float:
    """Width of a whole line."""
    return sum(run_width(run, font_px, scale) for run in runs)


def truncate_runs(
    runs: list[Run], font_px: float, available: float, scale: float, ellipsis: str, lone: Run
) -> list[Run]:
    """The runs cut from the end, with `ellipsis` added, so they fit in `available` pixels.

    Letters are removed from the last run first; a run that loses all its
    letters is dropped, and so is a separator left at the end. The
    ellipsis takes the look of the run it ends. At worst only the
    ellipsis is left, as the run `lone`.
    """
    kept = list(runs)
    while kept:
        last = kept[-1]
        if last.separator or last.arrow is not None:
            kept.pop()
            continue
        candidate = [*kept[:-1], replace(last, text=last.text.rstrip() + ellipsis)]
        if runs_width(candidate, font_px, scale) <= available:
            return candidate
        if len(last.text) <= 1:
            kept.pop()
        else:
            kept[-1] = replace(last, text=last.text[:-1])
    return [replace(lone, text=ellipsis)]


def words_of(runs: list[Run]) -> list[Run]:
    """The runs split at spaces, each word keeping the space after it (for wrapping)."""
    words: list[Run] = []
    for run in runs:
        if run.arrow is not None or run.separator or " " not in run.text:
            words.append(run)
            continue
        pieces = run.text.split(" ")
        for position, piece in enumerate(pieces):
            is_last = position == len(pieces) - 1
            text = piece if is_last else piece + " "
            if text:
                # Only the first piece keeps the gap before, only the last the gap after.
                gap_before = run.gap_before if position == 0 else replace(run.gap_before, amount=0)
                gap_after = run.gap_after if is_last else replace(run.gap_after, amount=0)
                words.append(replace(run, text=text, gap_before=gap_before, gap_after=gap_after))
    return words


def wrapped_lines(
    runs: list[Run], font_px: float, available: float, scale: float, overflow: Overflow, lone: Run
) -> list[list[Run]]:
    """The runs broken at spaces into at most `max_lines` lines; the last cut if it must be."""
    lines: list[list[Run]] = [[]]
    for word in words_of(runs):
        fits = runs_width([*lines[-1], word], font_px, scale) <= available
        if lines[-1] and not fits and len(lines) < overflow.max_lines:
            lines.append([])
        lines[-1].append(word)
    if runs_width(lines[-1], font_px, scale) > available:
        lines[-1] = truncate_runs(lines[-1], font_px, available, scale, overflow.ellipsis, lone)
    return lines


def fit_text(
    runs: list[Run],
    full_px: float,
    available: float | None,
    scale: float,
    overflow: Overflow,
    lone: Run,
) -> FittedText:
    """The runs made to fit `available` pixels the way `overflow` says (None = any width)."""

    def fitted(lines: list[list[Run]], font_px: float) -> FittedText:
        return FittedText(lines, font_px, max(runs_width(line, font_px, scale) for line in lines))

    fits_as_it_is = available is None or runs_width(runs, full_px, scale) <= available
    if overflow.mode == "none" or fits_as_it_is:
        return fitted([runs], full_px)
    if overflow.mode == "wrap":
        return fitted(wrapped_lines(runs, full_px, available, scale, overflow, lone), full_px)
    steps = overflow.steps if overflow.mode == "shrink" else [1.0]
    for step in steps:
        font_px = full_px * step
        if runs_width(runs, font_px, scale) <= available:
            return fitted([runs], font_px)
    font_px = full_px * steps[-1]
    cut = truncate_runs(runs, font_px, available, scale, overflow.ellipsis, lone)
    return fitted([cut], font_px)
