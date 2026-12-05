"""Arranging a whole overlay: every top-level element resolved, measured and placed.

A top-level element is placed by an anchor point of its own put on a
reference point, plus an offset:

    {"anchor": "top-right", "to": "title-safe.top-right"}
    {"anchor": "top-right", "to": "clock.bottom-right", "y": "8px"}

The reference is the canvas, a safe area (a rectangle a given distance
from each edge of the frame) or another element by id. An element placed
on the canvas or on a safe area may be as wide as that rectangle, and
its % lengths are of it. An element placed on another element is hidden
when that element is: the speed under the clock needs the clock.

Elements are arranged in an order that has every reference placed before
what is placed on it (the layout check has refused circles).

The result is an Arrangement: the placed nodes in drawing order, each
with the windows it is on for (shared.layout_engine.timing).
"""

from dataclasses import dataclass, field

from shared.layout_engine.document_checks import CANVAS, owner_of_every_id, split_reference
from shared.layout_engine.lengths import LengthContext, parse_length, to_pixels
from shared.layout_engine.measure import measure
from shared.layout_engine.model_elements import Placement
from shared.layout_engine.model_values import Sides
from shared.layout_engine.nodes import Node, RenderContext
from shared.layout_engine.place import place
from shared.layout_engine.resolve import resolve_element
from shared.layout_engine.timing import ClipTimes, OpenWindow

DEFAULT_PLACEMENT = Placement()


@dataclass(frozen=True)
class Rectangle:
    """A rectangle by its edges, in real pixels."""

    left: float
    top: float
    right: float
    bottom: float

    def point(self, name: str) -> tuple[float, float]:
        """One of its nine points ("top-left", "center", "bottom-right", …)."""
        vertical, _, horizontal = name.partition("-")
        if name == "center":
            vertical = horizontal = "center"
        if horizontal == "left":
            x = self.left
        elif horizontal == "right":
            x = self.right
        else:
            x = self.left + (self.right - self.left) / 2
        if vertical == "top":
            y = self.top
        elif vertical == "bottom":
            y = self.bottom
        else:
            y = self.top + (self.bottom - self.top) / 2
        return x, y


@dataclass
class PlacedElement:
    """A top-level element of the overlay, placed, with the windows it is on for."""

    node: Node
    z: int
    # Where its element is in the layout's list (the drawing order among equal z).
    document_position: int = 0
    windows: list[OpenWindow] = field(default_factory=list)


@dataclass
class Arrangement:
    """One clip's overlay, arranged: what is drawn, where, and when."""

    frame_width: int
    frame_height: int
    scale: float
    clip: ClipTimes
    # In drawing order (document order, then z).
    elements: list[PlacedElement] = field(default_factory=list)

    def find(self, element_id: str) -> Node | None:
        """The placed node with this id; None when it is not shown."""
        for placed in self.elements:
            found = placed.node.find(element_id)
            if found is not None:
                return found
        return None


def safe_area_rectangle(sides: Sides, frame: Rectangle, lengths: LengthContext) -> Rectangle:
    """A safe area: the frame, less its distance from each edge."""
    return Rectangle(
        left=to_pixels(parse_length(sides.left), lengths),
        top=to_pixels(parse_length(sides.top), lengths),
        right=frame.right - to_pixels(parse_length(sides.right), lengths),
        bottom=frame.bottom - to_pixels(parse_length(sides.bottom), lengths),
    )


def in_reference_order(elements: list) -> list:
    """The top-level elements, each after the element its placement refers to."""
    owner = owner_of_every_id(elements)
    by_id = {element.id: element for element in elements if element.id}
    ordered: list = []

    def add(element) -> None:
        if any(element is done for done in ordered):
            return
        target, _ = split_reference((element.place or DEFAULT_PLACEMENT).to)
        referred = by_id.get(owner.get(target, ""))
        if referred is not None and referred is not element:
            add(referred)
        ordered.append(element)

    for element in elements:
        add(element)
    return ordered


def arrange(variant, context: RenderContext, frame_width: int, frame_height: int) -> Arrangement:
    """Resolve, measure and place every top-level element of a layout (or of its variant)."""
    frame = Rectangle(0.0, 0.0, float(frame_width), float(frame_height))
    frame_lengths = LengthContext(context.scale, frame.right, frame.bottom, 0.0)
    areas = {
        name: safe_area_rectangle(sides, frame, frame_lengths)
        for name, sides in variant.safe_areas.items()
    }
    areas[CANVAS] = frame
    arrangement = Arrangement(frame_width, frame_height, context.scale, context.moments.clip)
    document_position = {id(element): index for index, element in enumerate(variant.elements)}
    for element in in_reference_order(variant.elements):
        node = resolve_element(element, context, inherited_font_px=0.0)
        if node is None:
            continue
        # Read after the overrides: a placement may be one of the fields they change.
        placement = node.element.place or DEFAULT_PLACEMENT
        target, point = split_reference(placement.to)
        if target in areas:
            reference = room = areas[target]
        else:
            placed_on = arrangement.find(target)
            if placed_on is None:
                # Placed on an element that is hidden: hidden too.
                continue
            reference = Rectangle(placed_on.left, placed_on.top, placed_on.right, placed_on.bottom)
            room = frame
        room_width, room_height = room.right - room.left, room.bottom - room.top
        measure(node, room_width, room_height, available=room_width)
        lengths = LengthContext(context.scale, room_width, room_height, node.font_px)
        reference_x, reference_y = reference.point(point)
        x = reference_x + to_pixels(parse_length(placement.x), lengths)
        y = reference_y + to_pixels(parse_length(placement.y), lengths)
        anchor_x, anchor_y = Rectangle(0.0, 0.0, node.width, node.height).point(placement.anchor)
        place(node, x - anchor_x, y - anchor_y)
        arrangement.elements.append(PlacedElement(node, element.z, document_position[id(element)]))
    arrangement.elements.sort(key=lambda placed: (placed.z, placed.document_position))
    return arrangement
