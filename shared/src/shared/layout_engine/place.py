"""Step 3, place: where every node goes, from the outside in.

A top-level node is put where its placement says
(shared.layout_engine.arrange); this module then places what is inside
it. A box or group lays its children along its direction, inside its
padding, with its gap between them:

* ``justify`` says where they sit *along* the stack when it is larger
  than they need: at its start, centred, or at its end;
* ``align`` says where each sits *across* it: start, center, end, or (in
  a row) with their baselines on one line.

A line of text is centred like a browser centres it: by its font's line
box, the baseline then snapped to a whole pixel (shared.layout_engine.fonts).
A clock's digits end at its right edge less the spacing kept after the
last digit, so they line up with text that has the same letter spacing.
"""

from shared.layout_engine.fonts import baseline_y, line_box, load_font
from shared.layout_engine.lengths import parse_length
from shared.layout_engine.nodes import Node
from shared.layout_engine.text_fit import pixels_of


def place(node: Node, left: float, top: float) -> None:
    """Put the node's top-left corner at (left, top) and place everything inside it."""
    node.left, node.top = left, top
    if node.kind == "text":
        font = load_font(node.font_path, node.fitted.font_px)
        line_height = line_box(font).height
        node.baselines = [
            baseline_y(top + line * line_height, font) for line in range(len(node.fitted.lines))
        ]
    elif node.kind == "clock":
        node.baselines = [baseline_y(top, load_font(node.font_path, node.font_px))]
    elif node.children:
        if node.element.direction == "row":
            place_row(node)
        else:
            place_column(node)


def clock_text_right(node: Node) -> float:
    """Where a clock's digits end: its right edge less the spacing after the last digit."""
    spacing = pixels_of(parse_length(node.element.letter_spacing), node.scale, node.font_px)
    return node.left + node.width - spacing


def start_along(inner_start: float, inner_size: float, content_size: float, justify: str) -> float:
    """Where the first child starts along the stack."""
    if justify == "center":
        return inner_start + (inner_size - content_size) / 2
    if justify == "end":
        return inner_start + inner_size - content_size
    return inner_start


def position_across(inner_start: float, inner_size: float, child_size: float, align: str) -> float:
    """Where a child starts across the stack (baseline alignment is handled by the row)."""
    if align == "center":
        return inner_start + inner_size / 2 - child_size / 2
    if align == "end":
        return inner_start + inner_size - child_size
    return inner_start


def place_row(node: Node) -> None:
    """Children left to right, inside the padding."""
    element, padding = node.element, node.padding
    inner_left = node.left + padding.left
    inner_top = node.top + padding.top
    inner_width = node.width - padding.left - padding.right
    inner_height = node.height - padding.top - padding.bottom
    content_width = sum(child.width for child in node.children)
    content_width += node.gap * (len(node.children) - 1)
    x = start_along(inner_left, inner_width, content_width, element.justify)
    highest_ascent = max((child.ascent or 0.0) for child in node.children)
    for child in node.children:
        if element.align == "baseline":
            y = inner_top + (highest_ascent - (child.ascent or 0.0))
        else:
            y = position_across(inner_top, inner_height, child.height, element.align)
        place(child, x, y)
        x = x + child.width + node.gap


def place_column(node: Node) -> None:
    """Children top to bottom, inside the padding."""
    element, padding = node.element, node.padding
    inner_left = node.left + padding.left
    inner_top = node.top + padding.top
    inner_width = node.width - padding.left - padding.right
    inner_height = node.height - padding.top - padding.bottom
    content_height = sum(child.height for child in node.children)
    content_height += node.gap * (len(node.children) - 1)
    y = start_along(inner_top, inner_height, content_height, element.justify)
    for child in node.children:
        # Baselines only line up in a row; in a column "baseline" is "start".
        x = position_across(inner_left, inner_width, child.width, element.align)
        place(child, x, y)
        y = y + child.height + node.gap
