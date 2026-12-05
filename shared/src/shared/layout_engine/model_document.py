"""The layout document: the root of a layout file.

    {"name": "ardosia", "version": 1, "engine": 1, "theme": "ardosia",
     "canvas": {"width": 1920, "height": 1080},
     "safe_areas": {"title-safe": {"left": "96px", "right": "96px",
                                   "top": "54px", "bottom": "140px"}},
     "elements": [ … ]}

* ``version`` is the layout's own: every saved change is a new one.
* ``engine`` is the engine version the layout needs
  (shared.layout_engine.versions); a PC whose engine is older never gets it.
* ``canvas`` is the design size "px" lengths are written for. The engine
  draws at the real output size.
* ``safe_areas`` are named rectangles, each a distance from every edge of
  the canvas, that elements can be placed on.
* ``variants`` (optional) replace canvas, safe areas and elements for an
  output of another shape ("9:16"); without a matching one the layout's
  own are used.

read_layout() is the one way in: tokens put in place, the model checked,
then every reference checked (shared.layout_engine.document_checks).
"""

import re

from pydantic import Field, ValidationError

from shared.layout_engine.errors import LayoutDocumentError
from shared.layout_engine.model_elements import Element
from shared.layout_engine.model_values import IdText, LayoutModel, Sides
from shared.layout_engine.theme import Theme, apply_tokens

ASPECT_TEXT = re.compile(r"^(\d+):(\d+)$")


class Canvas(LayoutModel):
    """The design size the layout's pixel lengths are written for."""

    width: int = Field(gt=0)
    height: int = Field(gt=0)


class LayoutVariant(LayoutModel):
    """The layout for an output of another shape."""

    aspect: str = Field(pattern=ASPECT_TEXT.pattern)
    canvas: Canvas
    safe_areas: dict[IdText, Sides] = {}
    elements: list[Element]


class Layout(LayoutModel):
    """A whole layout file."""

    name: IdText
    version: int = Field(ge=1)
    engine: int = Field(ge=1)
    data_version: int = Field(1, ge=1)
    # The name of the theme its tokens and fonts come from.
    theme: IdText
    canvas: Canvas
    safe_areas: dict[IdText, Sides] = {}
    elements: list[Element]
    variants: list[LayoutVariant] = []

    def variant_for(self, frame_width: int, frame_height: int) -> "Layout | LayoutVariant":
        """The variant whose aspect is the frame's shape, else the layout itself."""
        for variant in self.variants:
            across, down = (int(part) for part in ASPECT_TEXT.match(variant.aspect).groups())
            if frame_width * down == frame_height * across:
                return variant
        return self


def explain(error: ValidationError) -> str:
    """A pydantic error as short lines: where in the document, and what is wrong."""
    lines = []
    for problem in error.errors():
        where = ".".join(str(step) for step in problem["loc"]) or "(document)"
        lines.append(f"{where}: {problem['msg']}")
    return "; ".join(lines)


def read_layout(document: dict, theme: Theme) -> Layout:
    """The checked layout for a JSON document and its theme, or LayoutDocumentError."""
    # Imported here: the checks need the models above.
    from shared.layout_engine.document_checks import check_layout

    with_values = apply_tokens(document, theme)
    try:
        layout = Layout.model_validate(with_values)
    except ValidationError as error:
        raise LayoutDocumentError(f"the layout is not valid: {explain(error)}") from error
    check_layout(layout, theme)
    return layout


def read_theme(document: dict) -> Theme:
    """The checked theme for a JSON document, or LayoutDocumentError."""
    try:
        return Theme.model_validate(document)
    except ValidationError as error:
        raise LayoutDocumentError(f"the theme is not valid: {explain(error)}") from error
