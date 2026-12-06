"""The small value types every part of the layout model is built from.

A layout is JSON, so lengths and colours arrive as text ("20px",
"#f2f4f8"). The model keeps them as that text, checked once when the
document is read (a typo fails there, with the field's name), and the
engine turns them into numbers where it uses them
(shared.layout_engine.lengths, shared.layout_engine.colours). Keeping the
text means a model can be written back to JSON exactly as it was read.

LayoutModel is the base of every model: unknown keys are refused, so a
misspelt field is an error instead of being silently ignored.
"""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict

from shared.layout_engine.colours import parse_colour
from shared.layout_engine.lengths import parse_length

AUTO = "auto"
# Ids are used in references like "clock.bottom-right", so no dots, and
# these words already mean something there.
_ID_TEXT = re.compile(r"^[a-z][a-z0-9-]*$")
RESERVED_IDS = ("canvas", "clip", "marks", "item")


class LayoutModel(BaseModel):
    """Base of the layout models: unknown keys refused, values never changed after reading."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _zero_as_pixels(value: object) -> object:
    """A plain 0 is allowed without a unit; it is kept as "0px"."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value == 0:
        return "0px"
    return value


def _checked_length(text: str) -> str:
    parse_length(text)
    return text


def _checked_size(text: str) -> str:
    if text != AUTO:
        parse_length(text)
    return text


def _checked_colour(text: str) -> str:
    parse_colour(text)
    return text


def _checked_id(text: str) -> str:
    if not _ID_TEXT.match(text) or text in RESERVED_IDS:
        raise ValueError(
            f"{text!r} is not a usable id: lowercase letters, digits and dashes, starting with "
            f"a letter, and not one of {', '.join(RESERVED_IDS)}"
        )
    return text


# A length as text: "20px", "10%w", "5%h", "0.4em" (or a plain 0).
LengthText = Annotated[str, BeforeValidator(_zero_as_pixels), AfterValidator(_checked_length)]
# A width or height: a length, or "auto" (as big as the content).
SizeText = Annotated[str, BeforeValidator(_zero_as_pixels), AfterValidator(_checked_size)]
# A colour as text: "#rrggbb", "#rrggbbaa" or "rgb(r g b / a)".
ColourText = Annotated[str, AfterValidator(_checked_colour)]
# An element's id, a safe area's name.
IdText = Annotated[str, AfterValidator(_checked_id)]

# How letters are set: as the data has them, or all capitals, and so on.
LetterCase = Literal["as-is", "upper", "lower", "title"]


class Sides(LayoutModel):
    """A length per side (padding, a safe area's distance from each edge)."""

    top: LengthText = "0px"
    right: LengthText = "0px"
    bottom: LengthText = "0px"
    left: LengthText = "0px"


class CornerRadii(LayoutModel):
    """A corner radius per corner, for a box that is not rounded the same all round."""

    top_left: LengthText = "0px"
    top_right: LengthText = "0px"
    bottom_right: LengthText = "0px"
    bottom_left: LengthText = "0px"
