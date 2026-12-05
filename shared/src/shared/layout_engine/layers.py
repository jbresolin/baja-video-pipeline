"""From an arrangement to the layers ffmpeg lays on: still pictures with their windows.

Everything that does not change during a clip is drawn once, as PNGs:

* Top-level elements next to each other in drawing order that are on for
  the same windows, with no transition, are merged into one layer: fewer
  pictures for ffmpeg to lay on, and the drawing order is kept.
* A layer that is on for the whole clip is a frame-sized picture laid at
  the frame's corner, with no time test at all.
* Any other layer is cut down to the smallest box with even edges around
  what it draws (4:2:0 video keeps colour per 2×2 pixels, so a picture
  laid on with even edges lands on whole colour samples).

A clock inside a layer is not in the picture: its digits are handed on
as ClockDigits for ffmpeg to write over the layer on every frame.
"""

import math
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from shared.layout_engine.arrange import Arrangement, PlacedElement
from shared.layout_engine.colours import parse_colour
from shared.layout_engine.draw import draw_node
from shared.layout_engine.lengths import LengthContext, parse_length, to_pixels
from shared.layout_engine.nodes import Node
from shared.layout_engine.place import clock_text_right
from shared.layout_engine.rendered import ClockDigits, RenderedLayer, RenderedOverlay
from shared.layout_engine.timing import ClipTimes, OpenWindow, is_whole_clip

Region = tuple[int, int, int, int]  # x, y, width, height


@dataclass
class Layer:
    """One picture of the overlay, drawn, before it is saved."""

    # The id of its first element: the file is named after it.
    name: str
    image: Image.Image
    position: tuple[int, int]
    full_frame: bool
    windows: list[OpenWindow]
    clocks: list[ClockDigits] = field(default_factory=list)


def even_region(left: float, top: float, right: float, bottom: float) -> Region:
    """The smallest box with even edges around a shape given by its edges: (x, y, width, height)."""
    x0 = math.floor(left) // 2 * 2
    y0 = math.floor(top) // 2 * 2
    x1 = math.ceil(right)
    y1 = math.ceil(bottom)
    return x0, y0, x1 - x0 + (x1 - x0) % 2, y1 - y0 + (y1 - y0) % 2


def ink_box(node: Node) -> tuple[float, float, float, float]:
    """The box a node draws in: its own, grown by its shadow. (left, top, right, bottom)."""
    left, top, right, bottom = node.left, node.top, node.right, node.bottom
    shadow = getattr(node.element, "shadow", None)
    if shadow is not None:
        lengths = LengthContext(node.scale, node.width, node.height, node.font_px)
        spread = 3 * to_pixels(parse_length(shadow.blur), lengths)
        shift_x = to_pixels(parse_length(shadow.x), lengths)
        shift_y = to_pixels(parse_length(shadow.y), lengths)
        left = min(left, left + shift_x - spread)
        top = min(top, top + shift_y - spread)
        right = max(right, right + shift_x + spread)
        bottom = max(bottom, bottom + shift_y + spread)
    return left, top, right, bottom


def region_around(nodes: list[Node], frame_size: tuple[int, int]) -> Region:
    """The even box around everything the nodes (and what is in them) draw, inside the frame."""
    boxes = [ink_box(inner) for node in nodes for inner in node.every_node()]
    left = max(min(box[0] for box in boxes), 0.0)
    top = max(min(box[1] for box in boxes), 0.0)
    right = min(max(box[2] for box in boxes), float(frame_size[0]))
    bottom = min(max(box[3] for box in boxes), float(frame_size[1]))
    return even_region(left, top, right, bottom)


def clock_digits_of(node: Node) -> list[ClockDigits]:
    """The digits ffmpeg writes for every clock in a node's tree."""
    digits = []
    for inner in node.every_node():
        if inner.kind != "clock":
            continue
        digits.append(
            ClockDigits(
                face=inner.face,
                font_path=inner.font_path,
                font_px=inner.font_px,
                colour=parse_colour(inner.element.color),
                text_right=clock_text_right(inner),
                baseline=inner.baselines[0],
            )
        )
    return digits


def merge_groups(elements: list[PlacedElement]) -> list[list[PlacedElement]]:
    """Neighbours in drawing order with the same windows and no transition, grouped."""
    groups: list[list[PlacedElement]] = []
    for placed in elements:
        if not placed.windows:
            # No window is ever open for it in this clip: not drawn.
            continue
        animated = any(window.has_transition() for window in placed.windows)
        previous = groups[-1][-1] if groups else None
        same_as_previous = (
            previous is not None
            and previous.windows == placed.windows
            and not animated
            and not any(window.has_transition() for window in previous.windows)
        )
        if same_as_previous:
            groups[-1].append(placed)
        else:
            groups.append([placed])
    return groups


def draw_layers(arrangement: Arrangement) -> list[Layer]:
    """Every layer of the overlay, drawn, in drawing order."""
    frame_size = (arrangement.frame_width, arrangement.frame_height)
    layers = []
    for position, group in enumerate(merge_groups(arrangement.elements)):
        nodes = [placed.node for placed in group]
        canvas = Image.new("RGBA", frame_size, (0, 0, 0, 0))
        for node in nodes:
            draw_node(canvas, node)
        windows = group[0].windows
        clocks = [digits for node in nodes for digits in clock_digits_of(node)]
        name = nodes[0].id or f"layer{position + 1}"
        if is_whole_clip(windows):
            layers.append(Layer(name, canvas, (0, 0), True, windows, clocks))
            continue
        x, y, width, height = region_around(nodes, frame_size)
        picture = canvas.crop((x, y, x + width, y + height))
        layers.append(Layer(name, picture, (x, y), False, windows, clocks))
    return layers


def save_layers(
    layers: list[Layer], clip: ClipTimes, frame_size: tuple[int, int], directory: Path, stem: str
) -> RenderedOverlay:
    """Save every layer as `<stem>.<layer name>.png` in `directory`, for ffmpeg."""
    directory.mkdir(parents=True, exist_ok=True)
    rendered = []
    for layer in layers:
        path = directory / f"{stem}.{layer.name}.png"
        layer.image.save(path, format="PNG")
        rendered.append(
            RenderedLayer(
                png=path,
                position=layer.position,
                size=layer.image.size,
                full_frame=layer.full_frame,
                windows=layer.windows,
                clocks=layer.clocks,
            )
        )
    return RenderedOverlay(rendered, clip, frame_size)
