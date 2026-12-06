"""Step 4, draw: a placed node and everything in it, onto a transparent canvas.

In drawing order: a box's shadow, the box, then its children on top. A
clock's digits are not drawn here: ffmpeg writes them on every frame
(shared.layout_engine.ffmpeg_clock), and a still frame gets them from
shared.layout_engine.still.

Text is drawn letter by letter: each one where the text before it ends
(measured, so the font's kerning is kept), plus the letter spacing after
every letter, as browsers add it. All runs of a line share its baseline.
The text goes on a transparent layer of its own that is then laid over
the canvas, so the letters' soft edges blend with a translucent box
instead of replacing it.
"""

from PIL import Image, ImageDraw

from shared.layout_engine.colours import parse_colour, with_opacity
from shared.layout_engine.draw_shapes import (
    draw_arrow,
    gradient_fill,
    paste_rounded_box,
    paste_shadow,
    paste_styled_box,
)
from shared.layout_engine.fonts import load_font
from shared.layout_engine.lengths import LengthContext, parse_length, to_pixels
from shared.layout_engine.model_elements import Gradient
from shared.layout_engine.model_values import CornerRadii
from shared.layout_engine.nodes import Node
from shared.layout_engine.text_fit import arrow_width, pixels_of, run_font
from shared.layout_engine.text_runs import Run


def draw_node(canvas: Image.Image, node: Node) -> None:
    """Draw the node, then everything inside it on top."""
    if node.kind == "box":
        draw_box(canvas, node)
    elif node.kind == "text":
        draw_text(canvas, node)
    elif node.kind == "image":
        draw_image(canvas, node)
    for child in node.children:
        draw_node(canvas, child)


def corner_radii(node: Node) -> tuple[float, float, float, float]:
    """The box's radius per corner in pixels: top-left, top-right, bottom-right, bottom-left."""
    lengths = LengthContext(node.scale, node.width, node.height, node.font_px)
    radius = node.element.radius
    if isinstance(radius, CornerRadii):
        corners = (radius.top_left, radius.top_right, radius.bottom_right, radius.bottom_left)
        return tuple(to_pixels(parse_length(corner), lengths) for corner in corners)
    same = to_pixels(parse_length(radius), lengths)
    return (same, same, same, same)


def draw_box(canvas: Image.Image, node: Node) -> None:
    """A box's shadow, background and border."""
    element = node.element
    lengths = LengthContext(node.scale, node.width, node.height, node.font_px)
    radii = corner_radii(node)
    if element.shadow is not None:
        shadow = element.shadow
        paste_shadow(
            canvas,
            node.left + to_pixels(parse_length(shadow.x), lengths),
            node.top + to_pixels(parse_length(shadow.y), lengths),
            node.width,
            node.height,
            radii,
            to_pixels(parse_length(shadow.blur), lengths),
            with_opacity(parse_colour(shadow.color), element.opacity),
        )
    background = element.background
    is_plain = (
        isinstance(background, str)
        and element.border is None
        and not isinstance(element.radius, CornerRadii)
    )
    if is_plain:
        fill = with_opacity(parse_colour(background), element.opacity)
        paste_rounded_box(canvas, node.left, node.top, node.width, node.height, radii[0], fill)
        return
    if background is None and element.border is None:
        return
    fill = None
    if isinstance(background, Gradient):
        start = with_opacity(parse_colour(background.start), element.opacity)
        end = with_opacity(parse_colour(background.end), element.opacity)
        fill = gradient_fill((256, 256), start, end, background.direction)
    elif background is not None:
        fill = with_opacity(parse_colour(background), element.opacity)
    border = element.border
    paste_styled_box(
        canvas,
        node.left,
        node.top,
        node.width,
        node.height,
        radii,
        fill,
        border_width=to_pixels(parse_length(border.width), lengths) if border else 0.0,
        border_colour=parse_colour(border.color) if border else None,
    )


def draw_text(canvas: Image.Image, node: Node) -> None:
    """Every line of a text node, drawn on a layer of its own and laid over the canvas."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    for line, baseline in zip(node.fitted.lines, node.baselines, strict=True):
        draw_line(layer, line, node.left, baseline, node)
    canvas.alpha_composite(layer)


def draw_line(surface: Image.Image, runs: list[Run], x: float, baseline: int, node: Node) -> None:
    """One line's runs from x on, on `baseline`."""
    font_px = node.fitted.font_px
    line_font = load_font(node.font_path, font_px)
    draw = ImageDraw.Draw(surface)
    for run in runs:
        x += pixels_of(run.gap_before, node.scale, font_px)
        if run.arrow is not None:
            # A font without a "→" glyph: draw the shape, then step past it.
            draw_arrow(surface, x, baseline, line_font, font_px, run.colour, run.arrow)
            x += arrow_width(run, font_px)
        else:
            x += draw_letters(draw, run, x, baseline, font_px, node.scale)
        x += pixels_of(run.gap_after, node.scale, font_px)


def draw_letters(
    draw: ImageDraw.ImageDraw, run: Run, x: float, baseline: int, font_px: float, scale: float
) -> float:
    """Draw one run's letters from x on; return how far the line moved on."""
    own_px = font_px * run.size_ratio
    font = run_font(run, font_px)
    spacing = pixels_of(run.letter_spacing, scale, own_px)
    y = baseline - pixels_of(run.baseline_shift, scale, own_px)
    stroke = {}
    if run.stroke_width is not None:
        stroke_px = round(pixels_of(run.stroke_width, scale, own_px))
        stroke = {"stroke_width": stroke_px, "stroke_fill": run.stroke_colour}
    for index, letter in enumerate(run.text):
        # Measuring the text before it keeps the font's kerning; the letter
        # spacing is added after every letter, as browsers do.
        offset = font.getlength(run.text[:index]) + index * spacing
        draw.text((x + offset, y), letter, font=font, fill=run.colour, anchor="ls", **stroke)
    return font.getlength(run.text) + len(run.text) * spacing


def draw_image(canvas: Image.Image, node: Node) -> None:
    """An image fitted into its node's box: whole inside it (contain) or filling it (cover)."""
    box_left, box_top = round(node.left), round(node.top)
    box_width = round(node.left + node.width) - box_left
    box_height = round(node.top + node.height) - box_top
    if box_width <= 0 or box_height <= 0:
        return
    with Image.open(node.image_path) as opened:
        picture = opened.convert("RGBA")
    across, down = box_width / picture.width, box_height / picture.height
    ratio = max(across, down) if node.element.fit == "cover" else min(across, down)
    size = (max(round(picture.width * ratio), 1), max(round(picture.height * ratio), 1))
    picture = picture.resize(size, Image.Resampling.LANCZOS)
    # Centred on the box; what a "cover" picture has outside it is cut away.
    offset_x, offset_y = (box_width - size[0]) // 2, (box_height - size[1]) // 2
    fitted = Image.new("RGBA", (box_width, box_height), (0, 0, 0, 0))
    fitted.paste(picture, (offset_x, offset_y))
    if node.element.opacity < 1.0:
        alpha = fitted.getchannel("A").point(lambda value: round(value * node.element.opacity))
        fitted.putalpha(alpha)
    canvas.alpha_composite(fitted, dest=(box_left, box_top))
