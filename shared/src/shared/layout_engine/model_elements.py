"""The layout model of the building blocks: box, group, text, image, clock.

    box    a background (colour or gradient), rounded corners, border,
           padding and shadow, holding children in a row or a column
    group  the same stack without any drawing, for placement and timing
    text   runs of letters (shared.layout_engine.model_text)
    image  a picture from an asset or from the data (a logo)
    clock  the one element that changes every frame: digits counting up
           or down, written by ffmpeg

Every element may have an ``id`` (needed to refer to it), a ``show``
condition, sizes, and ``overrides``: fields that take another value while
a condition holds (the name pill's padding without a car number).

Only a top-level element is *placed* (``place``: an anchor point of the
element put on a reference point) and *timed* (``windows``); children
follow their stack. How it is all measured and placed is
shared.layout_engine.arrange.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from shared.layout_engine.conditions import Condition
from shared.layout_engine.model_text import Binding, DataNumber, Overflow, RunSpec, SingleRun
from shared.layout_engine.model_timing import Moment, Window
from shared.layout_engine.model_values import (
    AUTO,
    ColourText,
    CornerRadii,
    IdText,
    LayoutModel,
    LengthText,
    LetterCase,
    Sides,
    SizeText,
)

AnchorPoint = Literal[
    "top-left", "top-center", "top-right",
    "center-left", "center", "center-right",
    "bottom-left", "bottom-center", "bottom-right",
]  # fmt: skip
Direction = Literal["row", "column"]
CrossAlign = Literal["start", "center", "end", "baseline"]
MainAlign = Literal["start", "center", "end"]


class Placement(LayoutModel):
    """Where a top-level element goes: its `anchor` point put on the point `to`, plus an offset.

    `to` is "<what>.<point>": the canvas, a safe area or another element
    by id, and one of the nine points. "10% from the left and 20 px from
    the top" is {"anchor": "top-left", "to": "canvas.top-left", "x": "10%w", "y": "20px"}.
    """

    anchor: AnchorPoint = "top-left"
    to: str = "canvas.top-left"
    x: LengthText = "0px"
    y: LengthText = "0px"


class Override(LayoutModel):
    """Fields of the element that take another value while `when` holds."""

    when: Condition
    set: dict[str, Any] = Field(min_length=1)


class ElementBase(LayoutModel):
    """What every element can say."""

    id: IdText | None = None
    show: Condition | None = None
    overrides: list[Override] = []
    width: SizeText = AUTO
    height: SizeText = AUTO
    min_width: LengthText | None = None
    max_width: LengthText | None = None
    min_height: LengthText | None = None
    max_height: LengthText | None = None
    # The font size "em" lengths are measured against; children inherit it.
    font_size: LengthText | None = None
    # Top-level elements only.
    place: Placement | None = None
    z: int = 0
    windows: list[Window] | None = None


class StackFields(ElementBase):
    """How a box or a group lays out its children."""

    direction: Direction = "row"
    gap: LengthText = "0px"
    # Across the stack: where a child sits in the space the tallest leaves.
    align: CrossAlign = "start"
    # Along the stack: where the children sit when the stack is larger than them.
    justify: MainAlign = "start"
    padding: LengthText | Sides = "0px"
    children: list["Element"] = []


class Gradient(LayoutModel):
    """A two-stop linear gradient, top to bottom or left to right."""

    start: ColourText
    end: ColourText
    direction: Literal["vertical", "horizontal"] = "vertical"


class Border(LayoutModel):
    width: LengthText
    color: ColourText


class Shadow(LayoutModel):
    """A drop shadow: the box's shape, moved by (x, y), blurred, in `color`."""

    x: LengthText = "0px"
    y: LengthText = "0px"
    blur: LengthText = "0px"
    color: ColourText


class BoxElement(StackFields):
    type: Literal["box"]
    background: ColourText | Gradient | None = None
    opacity: float = Field(1.0, ge=0.0, le=1.0)
    radius: LengthText | CornerRadii = "0px"
    border: Border | None = None
    shadow: Shadow | None = None


class GroupElement(StackFields):
    type: Literal["group"]


class TextElement(ElementBase):
    type: Literal["text"]
    # A font of the theme, by name.
    font: str
    color: ColourText
    opacity: float = Field(1.0, ge=0.0, le=1.0)
    letter_spacing: LengthText = "0px"
    case: LetterCase = "as-is"
    runs: list[RunSpec] = Field(min_length=1)
    # A run drawn between every two visible runs (the "·" of the role line).
    between: SingleRun | None = None
    overflow: Overflow = Overflow()


class AssetSource(LayoutModel):
    """A picture named by its content hash ("sha256:…")."""

    asset: str


class ImageElement(ElementBase):
    type: Literal["image"]
    # A fixed asset, or one named by the data (event.logo); absent data = hidden.
    source: AssetSource | Binding
    # contain: the whole picture inside the box; cover: the box filled, the rest cut.
    fit: Literal["contain", "cover"] = "contain"
    opacity: float = Field(1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def has_a_fixed_size(self) -> "ImageElement":
        if AUTO in (self.width, self.height):
            raise ValueError("an image needs a width and a height (its box; `fit` does the rest)")
        return self


class ClockFreeze(LayoutModel):
    """Where the clock stops: at a count (`units`) or at a moment (`at`); give one."""

    units: int | DataNumber | None = None
    at: Moment | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> "ClockFreeze":
        if (self.units is None) == (self.at is None):
            raise ValueError('a clock\'s freeze needs exactly one of "units" and "at"')
        return self


class ClockFormat(LayoutModel):
    """How the count is written."""

    separator: str = Field(",", min_length=1, max_length=1)
    # "never": seconds only ("75,3"); "always": "1:15,3" (and "0:09,9");
    # "past-60s": seconds up to 59, minutes from 60 on.
    minutes: Literal["never", "always", "past-60s"] = "never"
    # The least digits before the separator (2 = "09,9"): leading zeros.
    whole_digits: int = Field(1, ge=1, le=4)


class ClockElement(ElementBase):
    type: Literal["clock"]
    font: str
    color: ColourText
    # Room kept after every digit when the clock is sized (ffmpeg writes
    # the digits without it, right-aligned, so they never shift).
    letter_spacing: LengthText = "0px"
    counts: Literal["up", "down"] = "up"
    # The moment the count starts from.
    start: Moment
    # Counting down: the count at the start, in units of the last decimal.
    from_units: int | DataNumber | None = None
    freeze: ClockFreeze | None = None
    # Digits after the separator; a unit of the count is one of the last digit.
    decimals: int | DataNumber = 0
    format: ClockFormat = ClockFormat()
    # The count the box is sized for (the widest it gets), so it never
    # changes width while it runs. None = the freeze count (up) or the
    # starting count (down).
    sized_for_units: int | DataNumber | None = None

    def widest_units(self) -> "int | DataNumber | None":
        """The count the clock is sized for: as given, else where it starts or stops."""
        freeze_units = self.freeze.units if self.freeze is not None else None
        for candidate in (self.sized_for_units, self.from_units, freeze_units):
            if candidate is not None:
                return candidate
        return None

    @model_validator(mode="after")
    def can_be_sized(self) -> "ClockElement":
        if self.counts == "down" and self.from_units is None:
            raise ValueError("a clock counting down needs from_units (where it starts)")
        if self.widest_units() is None:
            raise ValueError(
                "the clock cannot be sized: give sized_for_units (the widest count it shows)"
            )
        return self


Element = Annotated[
    BoxElement | GroupElement | TextElement | ImageElement | ClockElement,
    Field(discriminator="type"),
]
BoxElement.model_rebuild()
GroupElement.model_rebuild()
