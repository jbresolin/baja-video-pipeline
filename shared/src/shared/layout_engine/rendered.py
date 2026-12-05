"""What the engine hands to ffmpeg: the overlay of one clip as saved layers.

A RenderedOverlay is the finished product of the engine for one clip: a
list of layers in drawing order, each a PNG on disk with the place it
goes, the windows it is on for, and the clocks ffmpeg writes on top of
it. shared.layout_engine.ffmpeg_graph turns it into filter-graph steps;
shared.ffmpeg puts those into the render command.

Nothing here needs Pillow, so the code that only builds command lines
(and the services that never draw) can import it.
"""

from dataclasses import dataclass, field
from pathlib import Path

from shared.layout_engine.clock_face import ClockFace
from shared.layout_engine.colours import Rgba
from shared.layout_engine.timing import ClipTimes, OpenWindow


@dataclass(frozen=True)
class ClockDigits:
    """Everything ffmpeg needs to write one clock's digits on every frame."""

    face: ClockFace
    font_path: Path
    font_px: float
    colour: Rgba
    # The digits end here (right-aligned), on this baseline, in frame pixels.
    text_right: float
    baseline: int


@dataclass(frozen=True)
class RenderedLayer:
    """One still picture of the overlay, saved, and when and where it is laid on."""

    png: Path
    # Its top-left corner in the frame.
    position: tuple[int, int]
    size: tuple[int, int]
    # A frame-sized picture that is on for the whole clip.
    full_frame: bool
    windows: list[OpenWindow]
    clocks: list[ClockDigits] = field(default_factory=list)


@dataclass(frozen=True)
class RenderedOverlay:
    """One clip's whole overlay: its layers in drawing order, and the clip's cut."""

    layers: list[RenderedLayer]
    clip: ClipTimes
    frame_size: tuple[int, int]

    def files(self) -> list[Path]:
        """Every file the overlay wrote, for cleaning up after the render."""
        return [layer.png for layer in self.layers]


def full_frame_layer(png: Path, frame_size: tuple[int, int] = (0, 0)) -> RenderedLayer:
    """A frame-sized picture on for the whole clip (an overlay made outside the engine)."""
    return RenderedLayer(png, (0, 0), frame_size, full_frame=True, windows=[OpenWindow()])
