"""Colours in a layout, as text, and as the (red, green, blue, alpha) Pillow draws with.

Three ways to write one, the ones the first theme uses and their obvious
neighbour:

    "#f2f4f8"                 opaque
    "#f2f4f8cc"               with alpha as two more hex digits
    "rgb(30 34 40 / 0.86)"    CSS's form, the alpha a fraction of 1

An element's ``opacity`` (0 to 1) multiplies the colour's own alpha.
"""

import re

from shared.layout_engine.errors import LayoutDocumentError

Rgba = tuple[int, int, int, int]

_HEX = re.compile(r"^#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?$")
_RGB = re.compile(r"^rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*(?:/\s*([\d.]+)\s*)?\)$")
TRANSPARENT: Rgba = (0, 0, 0, 0)


def parse_colour(text: str) -> Rgba:
    """A colour as written in a layout → (red, green, blue, alpha), each 0..255."""
    if isinstance(text, str):
        hex_match = _HEX.match(text.strip())
        if hex_match:
            digits, alpha = hex_match.groups()
            red, green, blue = (int(digits[start : start + 2], 16) for start in (0, 2, 4))
            return (red, green, blue, int(alpha, 16) if alpha else 255)
        rgb_match = _RGB.match(text.strip())
        if rgb_match:
            red, green, blue, alpha = rgb_match.groups()
            opacity = float(alpha) if alpha is not None else 1.0
            channels = (int(red), int(green), int(blue))
            if max(channels) <= 255 and 0.0 <= opacity <= 1.0:
                return (*channels, round(opacity * 255))
    raise LayoutDocumentError(
        f'{text!r} is not a colour: write "#rrggbb", "#rrggbbaa" or "rgb(r g b / a)"'
    )


def with_opacity(colour: Rgba, opacity: float) -> Rgba:
    """The colour with its alpha multiplied by `opacity` (1.0 leaves it as it is)."""
    if opacity == 1.0:
        return colour
    red, green, blue, alpha = colour
    return (red, green, blue, round(alpha * opacity))


def ffmpeg_colour(colour: Rgba) -> str:
    """(242, 244, 248, 255) → "0xf2f4f8ff", how ffmpeg's drawtext takes a colour."""
    return "0x" + "".join(f"{channel:02x}" for channel in colour)
