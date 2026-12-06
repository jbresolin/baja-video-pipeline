"""Drawing the shapes of an overlay with Pillow: boxes, shadows and the arrow.

Shapes are drawn several times larger and scaled down (SUPERSAMPLE), so
their corners and slanted edges come out smooth. A box's corners land on
whole pixels (its edges are rounded to them); what is inside keeps its
fractional position.

paste_rounded_box is the plain box every pill of the first layout is: one
colour, one radius. paste_styled_box draws the rest of what a box can
have (a gradient, a border, a radius per corner) the same way, from a
shape mask.
"""

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from shared.layout_engine.colours import Rgba
from shared.layout_engine.fonts import cap_height
from shared.layout_engine.model_text import ArrowShape

# Shapes are drawn this many times larger and scaled down, for smooth edges.
SUPERSAMPLE = 4
Radii = tuple[float, float, float, float]  # top-left, top-right, bottom-right, bottom-left


def whole_pixel_box(left: float, top: float, width: float, height: float):
    """A box's edges rounded to whole pixels: (left, top, width, height)."""
    box_left, box_top = round(left), round(top)
    return box_left, box_top, round(left + width) - box_left, round(top + height) - box_top


def paste_rounded_box(
    canvas: Image.Image,
    left: float,
    top: float,
    width: float,
    height: float,
    radius: float,
    fill: Rgba,
) -> None:
    """A rounded rectangle of one colour with smooth corners, laid onto the canvas."""
    box_left, box_top, box_width, box_height = whole_pixel_box(left, top, width, height)
    if box_width <= 0 or box_height <= 0:
        return
    big = Image.new("RGBA", (box_width * SUPERSAMPLE, box_height * SUPERSAMPLE), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, big.width - 1, big.height - 1), radius=radius * SUPERSAMPLE, fill=fill
    )
    box = big.resize((box_width, box_height), Image.Resampling.LANCZOS)
    canvas.alpha_composite(box, dest=(box_left, box_top))


def shape_mask(width: int, height: int, radii: Radii, inset: float = 0.0) -> Image.Image:
    """A box's shape, white on black, each corner with its own radius, `inset` pixels in."""
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    left, top, right, bottom = inset, inset, width - 1 - inset, height - 1 - inset
    if right <= left or bottom <= top:
        return mask
    draw.rectangle((left, top, right, bottom), fill=255)
    top_left, top_right, bottom_right, bottom_left = (max(radius - inset, 0.0) for radius in radii)
    # Each corner: clear its square, then put back the quarter circle that belongs to the box.
    corners = [
        (top_left, left, top, 180, 270),
        (top_right, right - 2 * top_right, top, 270, 360),
        (bottom_right, right - 2 * bottom_right, bottom - 2 * bottom_right, 0, 90),
        (bottom_left, left, bottom - 2 * bottom_left, 90, 180),
    ]
    for radius, circle_left, circle_top, start, end in corners:
        if radius <= 0:
            continue
        circle = (circle_left, circle_top, circle_left + 2 * radius, circle_top + 2 * radius)
        square_left = circle_left if start in (180, 90) else circle_left + radius
        square_top = circle_top if start in (180, 270) else circle_top + radius
        draw.rectangle((square_left, square_top, square_left + radius, square_top + radius), fill=0)
        draw.pieslice(circle, start, end, fill=255)
    return mask


def gradient_fill(size: tuple[int, int], start: Rgba, end: Rgba, direction: str) -> Image.Image:
    """An image going from `start` to `end`: top to bottom, or left to right."""
    ramp = Image.linear_gradient("L")
    if direction == "horizontal":
        ramp = ramp.rotate(90)
    ramp = ramp.resize(size)
    return Image.composite(Image.new("RGBA", size, end), Image.new("RGBA", size, start), ramp)


def paste_styled_box(
    canvas: Image.Image,
    left: float,
    top: float,
    width: float,
    height: float,
    radii: Radii,
    fill: Image.Image | Rgba | None,
    border_width: float = 0.0,
    border_colour: Rgba | None = None,
) -> None:
    """A box with a gradient, a border or a radius per corner, laid onto the canvas.

    `fill` is a colour, an image to stretch over the box (a gradient), or
    None for a box that is only its border.
    """
    box_left, box_top, box_width, box_height = whole_pixel_box(left, top, width, height)
    if box_width <= 0 or box_height <= 0:
        return
    big_size = (box_width * SUPERSAMPLE, box_height * SUPERSAMPLE)
    big_radii = tuple(radius * SUPERSAMPLE for radius in radii)
    outer = shape_mask(*big_size, big_radii)
    big = Image.new("RGBA", big_size, (0, 0, 0, 0))
    if fill is not None:
        filling = fill.resize(big_size) if isinstance(fill, Image.Image) else None
        filling = filling or Image.new("RGBA", big_size, fill)
        filling.putalpha(ImageChops.multiply(filling.getchannel("A"), outer))
        big.alpha_composite(filling)
    if border_colour is not None and border_width > 0:
        inner = shape_mask(*big_size, big_radii, inset=border_width * SUPERSAMPLE)
        ring = ImageChops.subtract(outer, inner)
        edge = Image.new("RGBA", big_size, border_colour)
        edge.putalpha(ImageChops.multiply(edge.getchannel("A"), ring))
        big.alpha_composite(edge)
    box = big.resize((box_width, box_height), Image.Resampling.LANCZOS)
    canvas.alpha_composite(box, dest=(box_left, box_top))


def paste_shadow(
    canvas: Image.Image,
    left: float,
    top: float,
    width: float,
    height: float,
    radii: Radii,
    blur: float,
    colour: Rgba,
) -> None:
    """A box's shape in `colour`, blurred, laid onto the canvas (the box is drawn over it)."""
    box_left, box_top, box_width, box_height = whole_pixel_box(left, top, width, height)
    if box_width <= 0 or box_height <= 0:
        return
    # Room around the shape for the blur to spread into.
    margin = math.ceil(blur * 3)
    size = (box_width + 2 * margin, box_height + 2 * margin)
    shape = Image.new("L", size, 0)
    shape.paste(shape_mask(box_width, box_height, radii), (margin, margin))
    shape = shape.filter(ImageFilter.GaussianBlur(blur)) if blur > 0 else shape
    shadow = Image.new("RGBA", size, colour)
    shadow.putalpha(ImageChops.multiply(shadow.getchannel("A"), shape))
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(shadow, (box_left - margin, box_top - margin))
    canvas.alpha_composite(layer)


def arrow_points(
    x: float, centre_y: float, font_px: float, shape: ArrowShape
) -> list[tuple[float, float]]:
    """The arrow's outline, clockwise from the shaft's top-left corner, at (x, centre_y)."""
    length = shape.length_em * font_px
    half_shaft = shape.shaft_em * font_px / 2
    half_head = shape.head_height_em * font_px / 2
    head_start = x + length - shape.head_length_em * font_px
    return [
        (x, centre_y - half_shaft),
        (head_start, centre_y - half_shaft),
        (head_start, centre_y - half_head),
        (x + length, centre_y),  # the tip
        (head_start, centre_y + half_head),
        (head_start, centre_y + half_shaft),
        (x, centre_y + half_shaft),
    ]


def draw_arrow(
    layer: Image.Image,
    x: float,
    baseline: float,
    text_font: ImageFont.FreeTypeFont,
    font_px: float,
    colour: Rgba,
    shape: ArrowShape,
) -> None:
    """Draw the arrow with its left end at x, centred on the capitals of the text on `baseline`."""
    centre_y = baseline - cap_height(text_font) / 2
    points = arrow_points(x, centre_y, font_px, shape)
    # A small box around the arrow, on whole pixels; the shape inside keeps
    # its fractional position (drawn SUPERSAMPLE times larger).
    left = math.floor(min(px for px, _ in points))
    top = math.floor(min(py for _, py in points))
    width = math.ceil(max(px for px, _ in points)) - left + 1
    height = math.ceil(max(py for _, py in points)) - top + 1
    big = Image.new("RGBA", (width * SUPERSAMPLE, height * SUPERSAMPLE), (0, 0, 0, 0))
    big_points = [((px - left) * SUPERSAMPLE, (py - top) * SUPERSAMPLE) for px, py in points]
    ImageDraw.Draw(big).polygon(big_points, fill=colour)
    small = big.resize((width, height), Image.Resampling.LANCZOS)
    layer.alpha_composite(small, dest=(left, top))
