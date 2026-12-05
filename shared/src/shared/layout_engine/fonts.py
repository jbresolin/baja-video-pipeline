"""Loading fonts for measuring and drawing, by file and size.

Pillow needs a font object per (file, size); making one reads the file,
so they are kept (a clip's overlay asks for the same few again and
again). Sizes may be fractional: text shrinks in steps of 5 %.

line_box() is the height a line of text takes in a stack, and where its
baseline sits in it: the font's ascent plus descent, as a browser's flex
row centres a line. baseline_y() snaps the baseline to a whole pixel the
way a browser does, so every piece of text on a line shares it exactly.
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont


@lru_cache(maxsize=128)
def load_font(path: Path, size_px: float) -> ImageFont.FreeTypeFont:
    """The font file at `size_px` (fractional sizes allowed)."""
    return ImageFont.truetype(str(path), size_px)


@dataclass(frozen=True)
class LineBox:
    """A line of text in a font: its height, and how far down its baseline is."""

    height: float
    ascent: float


def line_box(font: ImageFont.FreeTypeFont) -> LineBox:
    """The font's line: ascent plus descent tall, the baseline `ascent` below its top."""
    ascent, descent = font.getmetrics()
    return LineBox(height=ascent + descent, ascent=ascent)


def baseline_y(line_top: float, font: ImageFont.FreeTypeFont) -> int:
    """The baseline of a line whose box starts at `line_top`, on a whole pixel (half up)."""
    return math.floor(line_top + line_box(font).ascent + 0.5)


def cap_height(font: ImageFont.FreeTypeFont) -> float:
    """Height of the font's capitals above the baseline, in pixels."""
    _, top, _, _ = font.getbbox("H", anchor="ls")
    return -top
