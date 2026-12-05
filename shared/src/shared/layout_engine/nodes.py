"""A Node: one visible element of one clip's overlay, as it is worked out step by step.

The engine turns a layout into a picture in four steps, each filling in
more of the same tree of nodes:

1. resolve  (shared.layout_engine.resolve)  which elements show for this
   data, and with what content: the text's runs, the clock's numbers,
   the image's file;
2. measure  (shared.layout_engine.measure)  how big each one is;
3. place    (shared.layout_engine.place)    where each one goes;
4. draw     (shared.layout_engine.draw)     the pixels.

All sizes and positions are real pixels of the output frame, as
fractions: they are only rounded where something is drawn, as before.
"""

from dataclasses import dataclass, field
from pathlib import Path

from shared.layout_engine.assets import AssetStore
from shared.layout_engine.clock_face import ClockFace
from shared.layout_engine.text_fit import FittedText
from shared.layout_engine.text_runs import Run
from shared.layout_engine.theme import Theme
from shared.layout_engine.timing import Moments


@dataclass(frozen=True)
class RenderContext:
    """What every step needs to know about the render: the theme, the files, the data."""

    theme: Theme
    assets: AssetStore
    # The data document as nested dictionaries.
    data: dict
    # Real pixels per design pixel.
    scale: float
    moments: Moments


@dataclass(frozen=True)
class Edges:
    """A distance per side, in pixels (padding)."""

    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    left: float = 0.0


@dataclass
class Node:
    """One visible element. Fields are filled in by the step named beside them."""

    # --- resolve ---
    # The layout's element, with the overrides that hold applied.
    element: object
    # Its font size: what "em" means for it, and a text's size before fitting.
    font_px: float
    scale: float
    children: list["Node"] = field(default_factory=list)
    # Text: its runs, its font file, and the run a lone ellipsis is drawn as.
    runs: list[Run] = field(default_factory=list)
    font_path: Path | None = None
    lone_run: Run | None = None
    # Clock: its numbers for this clip.
    face: ClockFace | None = None
    # Image: its file.
    image_path: Path | None = None

    # --- measure ---
    width: float = 0.0
    height: float = 0.0
    padding: Edges = Edges()
    gap: float = 0.0
    # Text: the runs as fitted, and the font size they ended at.
    fitted: FittedText | None = None
    # Text and clock: how far below the node's top its (first) baseline is.
    ascent: float | None = None

    # --- place ---
    left: float = 0.0
    top: float = 0.0
    # Text and clock: the baseline of each line, on whole pixels.
    baselines: list[int] = field(default_factory=list)

    @property
    def id(self) -> str | None:
        return self.element.id

    @property
    def kind(self) -> str:
        return self.element.type

    @property
    def right(self) -> float:
        return self.left + self.width

    @property
    def bottom(self) -> float:
        return self.top + self.height

    def find(self, element_id: str) -> "Node | None":
        """The node with this id, here or below; None when it is not shown."""
        if self.id == element_id:
            return self
        for child in self.children:
            found = child.find(element_id)
            if found is not None:
                return found
        return None

    def every_node(self) -> list["Node"]:
        """This node and every node below it, in drawing order."""
        return [self, *(node for child in self.children for node in child.every_node())]
