"""Lengths in a layout: "20px", "10%w", "5%h", "0.4em", and what they are in real pixels.

Every position, size, padding, gap, radius and font size in a layout is a
length with a unit:

* ``px``  design pixels: pixels of the layout's design canvas (1920×1080
  today). The engine renders at the real output size, so a design pixel
  is ``scale`` real pixels (720 lines: 2/3).
* ``%w`` / ``%h``  per cent of the parent's width / height (of the canvas,
  or of the safe area the element is placed on, at the top level).
* ``em``  a fraction of the element's own font size ("0.04em" letter
  spacing follows the text when it shrinks).

A plain ``0`` is allowed without a unit. Anything else is refused with a
message naming the text, so a typo fails validation instead of drawing
something odd.
"""

import re
from dataclasses import dataclass

from shared.layout_engine.errors import LayoutDocumentError

PIXELS = "px"
PERCENT_OF_WIDTH = "%w"
PERCENT_OF_HEIGHT = "%h"
EM = "em"
_LENGTH_TEXT = re.compile(r"^(-?\d+(?:\.\d+)?)(px|%w|%h|em)$")


@dataclass(frozen=True)
class Length:
    """One length as written: an amount and its unit."""

    amount: float
    unit: str


ZERO = Length(0.0, PIXELS)


@dataclass(frozen=True)
class LengthContext:
    """What a length is measured against, in real pixels."""

    # Real pixels per design pixel (output height / design canvas height).
    scale: float
    # The parent's size, for %w and %h.
    parent_width: float
    parent_height: float
    # The element's own font size, for em.
    font_px: float


def parse_length(value: object) -> Length:
    """ "20px" → Length(20, "px"); 0 → zero pixels; anything else is refused."""
    if isinstance(value, Length):
        return value
    if isinstance(value, int | float) and not isinstance(value, bool) and value == 0:
        return ZERO
    if isinstance(value, str):
        match = _LENGTH_TEXT.match(value.strip())
        if match:
            return Length(float(match.group(1)), match.group(2))
    raise LayoutDocumentError(
        f'{value!r} is not a length: write a number and a unit, like "20px", "10%w", "5%h" '
        'or "0.4em"'
    )


def to_pixels(length: Length, context: LengthContext) -> float:
    """The length in real pixels, measured against `context`."""
    if length.unit == PIXELS:
        return length.amount * context.scale
    if length.unit == PERCENT_OF_WIDTH:
        return length.amount / 100 * context.parent_width
    if length.unit == PERCENT_OF_HEIGHT:
        return length.amount / 100 * context.parent_height
    return length.amount * context.font_px
