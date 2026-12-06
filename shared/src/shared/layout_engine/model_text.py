"""The layout model of text: bindings, transforms, runs and overflow.

A text element is a list of *runs*: pieces drawn one after the other on a
common baseline, each with its own font, size, colour and spacing. A
run's text is a literal or a *binding* (a path into the data document
plus named transforms). Three kinds of run:

* a text run:   {"text": {"bind": "team.name"}, "case": "upper"}
* an arrow:     {"arrow": {}}  — the "→" drawn as a shape, for fonts
  without that glyph; its proportions are fractions of the font size
* a repeat:     {"each": "result.parts", "runs": [...]}  — its runs are
  resolved once per entry of a list in the data, ``item.…`` naming the
  entry's fields, with an optional ``separator`` run between entries

How the runs become drawn text is shared.layout_engine.text_runs.
"""

from itertools import pairwise
from typing import Annotated, Literal

from pydantic import BeforeValidator, Discriminator, Field, Tag, model_validator

from shared.layout_engine.conditions import Condition
from shared.layout_engine.model_values import ColourText, LayoutModel, LengthText, LetterCase
from shared.layout_engine.transforms import TRANSFORMS


class TransformSpec(LayoutModel):
    """One named transform with its arguments (shared.layout_engine.transforms)."""

    name: str
    decimals: int | None = Field(None, ge=0, le=6)
    separator: str | None = None
    one: str | None = None
    other: str | None = None
    text: str | None = None

    @model_validator(mode="after")
    def known_name_with_its_arguments(self) -> "TransformSpec":
        if self.name not in TRANSFORMS:
            known = ", ".join(sorted(TRANSFORMS))
            raise ValueError(f"unknown transform {self.name!r}; the registry has: {known}")
        needed = set(TRANSFORMS[self.name][1])
        given = self.model_fields_set - {"name"}
        if given != needed:
            wanted = ", ".join(sorted(needed)) or "no arguments"
            raise ValueError(f"transform {self.name!r} takes exactly: {wanted}")
        return self

    def arguments(self) -> dict:
        """The arguments given, by name."""
        return {name: getattr(self, name) for name in TRANSFORMS[self.name][1]}


def _name_as_transform(value: object) -> object:
    """A transform without arguments may be written as just its name: "upper"."""
    return {"name": value} if isinstance(value, str) else value


Transform = Annotated[TransformSpec, BeforeValidator(_name_as_transform)]


class Binding(LayoutModel):
    """A value taken from the data document: its path, then transforms in order."""

    bind: str
    transforms: list[Transform] = []


class DataNumber(LayoutModel):
    """A whole number taken from the data document (a clock's decimals, its official time)."""

    bind: str


class Stroke(LayoutModel):
    """An outline around the letters."""

    width: LengthText
    color: ColourText


class RunBase(LayoutModel):
    """What every kind of run can say."""

    # None = the text element's colour.
    color: ColourText | None = None
    opacity: float = Field(1.0, ge=0.0, le=1.0)
    # Space before and after the run (around a "·" between parts).
    gap_before: LengthText = "0px"
    gap_after: LengthText = "0px"
    # A separator is never left at the end when the text is cut to fit.
    separator: bool = False
    show: Condition | None = None


class TextRunSpec(RunBase):
    """Letters: a literal or a bound value."""

    text: str | Binding
    # A font of the theme by name; None = the text element's font.
    font: str | None = None
    # The run's size as a fraction of the element's font size (0.75 for a unit).
    size_ratio: float = Field(1.0, gt=0.0, le=4.0)
    # None = the element's letter spacing; "0px" = none for this run.
    letter_spacing: LengthText | None = None
    # None = the element's case.
    case: LetterCase | None = None
    stroke: Stroke | None = None
    # Raised above the common baseline by this much (a superscript); negative = lowered.
    baseline_shift: LengthText = "0px"


class ArrowShape(LayoutModel):
    """The arrow's proportions, as fractions of the font size.

    The defaults were chosen by eye against Bebas Neue's strokes: the shaft
    as thick as its "-", the whole arrow about one and a half capitals long.
    """

    length_em: float = Field(0.6, gt=0.0)
    shaft_em: float = Field(0.10, gt=0.0)
    head_length_em: float = Field(0.26, gt=0.0)
    head_height_em: float = Field(0.36, gt=0.0)


class ArrowRunSpec(RunBase):
    """A "→" drawn as a shape, centred on the capitals' height."""

    arrow: ArrowShape
    separator: bool = True


def _run_kind(value: object) -> str:
    """Which run a JSON object is, by the key only that kind has."""
    keys = value if isinstance(value, dict) else getattr(value, "model_fields_set", set())
    if "arrow" in keys:
        return "arrow"
    if "each" in keys:
        return "each"
    return "text"


SingleRun = Annotated[
    Annotated[TextRunSpec, Tag("text")] | Annotated[ArrowRunSpec, Tag("arrow")],
    Discriminator(_run_kind),
]


class RepeatRunsSpec(LayoutModel):
    """Runs repeated for every entry of a list in the data."""

    # The path of the list ("result.parts").
    each: str
    runs: list[SingleRun] = Field(min_length=1)
    # Drawn between two entries; marked as a separator by the engine.
    separator: SingleRun | None = None
    show: Condition | None = None


RunSpec = Annotated[
    Annotated[TextRunSpec, Tag("text")]
    | Annotated[ArrowRunSpec, Tag("arrow")]
    | Annotated[RepeatRunsSpec, Tag("each")],
    Discriminator(_run_kind),
]

DEFAULT_SHRINK_STEPS = [1.0, 0.95, 0.9, 0.85, 0.8, 0.75]


class Overflow(LayoutModel):
    """What happens when the text is wider than the room it has.

    ``shrink``: the font is tried at each of `steps` (fractions of its
    size) until the text fits; at the last step it is cut with the
    ellipsis. ``ellipsis``: cut at full size. ``wrap``: broken at spaces
    into at most `max_lines` lines, the last one cut if it must be.
    ``none``: drawn as it is, however wide.
    """

    mode: Literal["none", "shrink", "ellipsis", "wrap"] = "none"
    steps: list[float] = DEFAULT_SHRINK_STEPS
    max_lines: int = Field(2, ge=1, le=10)
    ellipsis: str = "…"

    @model_validator(mode="after")
    def steps_go_down_from_full_size(self) -> "Overflow":
        going_down = all(first > second for first, second in pairwise(self.steps))
        if not self.steps or not going_down or self.steps[0] > 1.0 or self.steps[-1] <= 0.0:
            raise ValueError("overflow steps must go down from at most 1.0 and stay above 0")
        return self
