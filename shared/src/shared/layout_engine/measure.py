"""Step 2, measure: how big every node is, from the inside out.

* A text is as wide as its runs and as tall as its font's line. Given
  less room than it needs, it shrinks, is cut or wraps, as its
  ``overflow`` says (shared.layout_engine.text_fit).
* A clock is as wide as the widest count it will show, every digit
  taking the width of a "0" plus the letter spacing, so it never changes
  width while it runs.
* An image is the size written for it.
* A box or group is its padding around its children: in a row their
  widths and the gaps between them, in a column their heights. Hidden
  children are simply not there, so the stack closes up.

A row that does not fit the room it has asks its children that can give
way (texts with an overflow rule, stacks) to fit what is left after the
others, first child first.

"Room" is passed down as `available`: the width a node may take (None =
as much as it likes). % lengths are measured against the room the parent
has, since a parent sized by its content has no width of its own yet.
"""

from shared.layout_engine.clock_face import clock_text
from shared.layout_engine.fonts import line_box, load_font
from shared.layout_engine.lengths import LengthContext, parse_length, to_pixels
from shared.layout_engine.model_elements import StackFields
from shared.layout_engine.model_values import AUTO, Sides
from shared.layout_engine.nodes import Edges, Node
from shared.layout_engine.text_fit import fit_text, pixels_of


def optional_pixels(text: str | None, lengths: LengthContext) -> float | None:
    """A length field in pixels; None when it is not given (or "auto")."""
    if text is None or text == AUTO:
        return None
    return to_pixels(parse_length(text), lengths)


def smallest(*limits: float | None) -> float | None:
    """The smallest of the limits that are given; None when none is."""
    given = [limit for limit in limits if limit is not None]
    return min(given) if given else None


def within(value: float, least: float | None, most: float | None) -> float:
    """`value` kept between a minimum and a maximum, each optional."""
    if most is not None:
        value = min(value, most)
    if least is not None:
        value = max(value, least)
    return value


def padding_edges(padding: str | Sides, lengths: LengthContext) -> Edges:
    """A padding field (one length, or one per side) in pixels."""
    if isinstance(padding, Sides):
        return Edges(
            top=to_pixels(parse_length(padding.top), lengths),
            right=to_pixels(parse_length(padding.right), lengths),
            bottom=to_pixels(parse_length(padding.bottom), lengths),
            left=to_pixels(parse_length(padding.left), lengths),
        )
    every_side = to_pixels(parse_length(padding), lengths)
    return Edges(every_side, every_side, every_side, every_side)


def measure(node: Node, parent_width: float, parent_height: float, available: float | None) -> None:
    """Set the node's width and height (and those of everything in it)."""
    lengths = LengthContext(node.scale, parent_width, parent_height, node.font_px)
    if node.kind == "text":
        measure_text(node, lengths, available)
    elif node.kind == "clock":
        measure_clock(node)
    elif node.kind == "image":
        node.width = optional_pixels(node.element.width, lengths)
        node.height = optional_pixels(node.element.height, lengths)
    else:
        measure_stack(node, lengths, available)


def measure_text(node: Node, lengths: LengthContext, available: float | None) -> None:
    """A text: its runs fitted into the room it has."""
    element = node.element
    own_width = optional_pixels(element.width, lengths)
    room = smallest(own_width, available, optional_pixels(element.max_width, lengths))
    node.fitted = fit_text(
        node.runs, node.font_px, room, node.scale, element.overflow, node.lone_run
    )
    line = line_box(load_font(node.font_path, node.fitted.font_px))
    node.ascent = line.ascent
    node.width = node.fitted.width if own_width is None else own_width
    node.height = line.height * len(node.fitted.lines)


def clock_slot_widths(node: Node) -> tuple[float, float]:
    """How wide a digit's slot and the separator's slot are: the glyph plus the spacing."""
    font = load_font(node.font_path, node.font_px)
    spacing = pixels_of(parse_length(node.element.letter_spacing), node.scale, node.font_px)
    return font.getlength("0") + spacing, font.getlength(node.face.separator) + spacing


def measure_clock(node: Node) -> None:
    """A clock: room for the widest count, each digit as wide as a "0"."""
    face = node.face
    font = load_font(node.font_path, node.font_px)
    digit_slot, separator_slot = clock_slot_widths(node)
    widest = clock_text(face, face.sized_for_units)
    whole = widest.split(face.separator)[0] if face.decimals else widest
    width = sum(character.isdigit() for character in whole) * digit_slot
    if ":" in whole:
        spacing = digit_slot - font.getlength("0")
        width += font.getlength(":") + spacing
    if face.decimals:
        width += separator_slot + face.decimals * digit_slot
    line = line_box(font)
    node.width, node.height, node.ascent = width, line.height, line.ascent


def measure_stack(node: Node, lengths: LengthContext, available: float | None) -> None:
    """A box or group: its padding around its children in a row or a column."""
    element = node.element
    node.padding = padding_edges(element.padding, lengths)
    node.gap = to_pixels(parse_length(element.gap), lengths)
    own_width = optional_pixels(element.width, lengths)
    own_height = optional_pixels(element.height, lengths)
    most_width = optional_pixels(element.max_width, lengths)
    limit = own_width if own_width is not None else smallest(available, most_width)
    inner_limit = None if limit is None else limit - node.padding.left - node.padding.right
    inner_height = 0.0
    if own_height is not None:
        inner_height = own_height - node.padding.top - node.padding.bottom
    for child in node.children:
        measure(child, inner_limit or 0.0, inner_height, inner_limit)
    if element.direction == "row" and inner_limit is not None:
        squeeze_row(node, inner_limit, inner_height)
    widths = [child.width for child in node.children]
    heights = [child.height for child in node.children]
    in_a_row = element.direction == "row"
    if own_width is None:
        # Added from the left edge on, in drawing order: padding, children, gaps, padding.
        inner_end = (
            along(node.padding.left, widths, node.gap)
            if in_a_row
            else node.padding.left + max(widths, default=0.0)
        )
        least = optional_pixels(element.min_width, lengths)
        node.width = within(inner_end + node.padding.right, least, most_width)
    else:
        node.width = own_width
    if own_height is None:
        inner_end = (
            node.padding.top + row_height(node)
            if in_a_row
            else along(node.padding.top, heights, node.gap)
        )
        least = optional_pixels(element.min_height, lengths)
        most = optional_pixels(element.max_height, lengths)
        node.height = within(inner_end + node.padding.bottom, least, most)
    else:
        node.height = own_height


def along(start: float, sizes: list[float], gap: float) -> float:
    """Sizes laid one after the other from `start`, a gap between them: where the last ends."""
    end = start
    for position, size in enumerate(sizes):
        end = end + size if position == 0 else end + gap + size
    return end


def row_height(node: Node) -> float:
    """How tall a row's children are together."""
    if not node.children:
        return 0.0
    if node.element.align == "baseline":
        # The tallest part above the shared baseline plus the tallest below it.
        above = max((child.ascent or 0.0) for child in node.children)
        below = max(child.height - (child.ascent or 0.0) for child in node.children)
        return above + below
    return max(child.height for child in node.children)


def can_give_way(node: Node) -> bool:
    """Whether a node can take less room than it would like."""
    if node.kind == "text":
        return node.element.overflow.mode != "none"
    return isinstance(node.element, StackFields)


def squeeze_row(node: Node, inner_limit: float, inner_height: float) -> None:
    """Make a row that is too wide fit: children that can give way get what the others leave."""
    widths = [child.width for child in node.children]
    if along(0.0, widths, node.gap) <= inner_limit:
        return
    gaps = node.gap * (len(node.children) - 1)
    for child in node.children:
        if not can_give_way(child):
            continue
        room = inner_limit
        for other in node.children:
            if other is not child:
                room = room - other.width
        room = room - gaps
        measure(child, inner_limit, inner_height, max(room, 0.0))
