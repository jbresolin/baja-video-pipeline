"""Step 1, resolve: which elements show for this data, and with what content.

For each element of the layout, in order:

* its overrides that hold are applied (shared.layout_engine.overrides);
* its ``show`` condition is asked: if it fails, the element is hidden;
* its content is read from the data: a text's runs, a clock's numbers,
  an image's file.

An element with nothing to show is hidden too, without a condition
having to say so: a text with no runs left, an image whose data names no
picture, a clock whose start moment the clip does not have, and a box or
group whose children are all hidden. A hidden element takes no room: the
stack it is in closes up (shared.layout_engine.measure).
"""

from shared.layout_engine.clock_face import resolve_clock_face
from shared.layout_engine.conditions import condition_holds
from shared.layout_engine.data_fields import is_present, read_field
from shared.layout_engine.errors import LayoutDataError
from shared.layout_engine.lengths import LengthContext, parse_length, to_pixels
from shared.layout_engine.model_elements import (
    ClockElement,
    ImageElement,
    StackFields,
    TextElement,
)
from shared.layout_engine.model_text import Binding
from shared.layout_engine.nodes import Node, RenderContext
from shared.layout_engine.overrides import apply_overrides
from shared.layout_engine.text_runs import font_file, plain_run, resolve_runs


def own_font_px(element, inherited_font_px: float, scale: float) -> float:
    """The element's font size: its own (an "em" of it is of the parent's), else inherited."""
    if element.font_size is None:
        return inherited_font_px
    lengths = LengthContext(scale, 0.0, 0.0, inherited_font_px)
    return to_pixels(parse_length(element.font_size), lengths)


def image_file(element: ImageElement, context: RenderContext):
    """The image's file from the asset store; None when the data names no picture."""
    if isinstance(element.source, Binding):
        reference = read_field(context.data, element.source.bind)
        if not is_present(reference):
            return None
        if not isinstance(reference, str):
            raise LayoutDataError(f"{element.source.bind} must name an asset, got {reference!r}")
    else:
        reference = element.source.asset
    return context.assets.path_of(reference)


def resolve_element(element, context: RenderContext, inherited_font_px: float) -> Node | None:
    """The node for one element and everything in it; None when it is hidden."""
    element = apply_overrides(element, context.data)
    if element.show is not None and not condition_holds(element.show, context.data):
        return None
    font_px = own_font_px(element, inherited_font_px, context.scale)
    node = Node(element=element, font_px=font_px, scale=context.scale)
    if isinstance(element, TextElement):
        node.runs = resolve_runs(element, context.data, context.theme, context.assets)
        node.font_path = font_file(context.theme, context.assets, element.font)
        node.lone_run = plain_run(element, "", context.theme, context.assets)
        return node if node.runs else None
    if isinstance(element, ClockElement):
        node.face = resolve_clock_face(element, context.data, context.moments)
        node.font_path = font_file(context.theme, context.assets, element.font)
        return node if node.face is not None else None
    if isinstance(element, ImageElement):
        node.image_path = image_file(element, context)
        return node if node.image_path is not None else None
    if isinstance(element, StackFields):
        resolved = [resolve_element(child, context, font_px) for child in element.children]
        node.children = [child for child in resolved if child is not None]
        # A box written without children is a plain shape and always shows.
        if element.children and not node.children:
            return None
    return node
