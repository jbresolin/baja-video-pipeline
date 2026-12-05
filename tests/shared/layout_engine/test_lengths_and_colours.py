"""Lengths ("20px", "10%w", "0.4em") and colours as a layout writes them.

What this module is for: every size and position in a layout is a length
with a unit, and every colour a text. shared.layout_engine.lengths and
shared.layout_engine.colours read them and turn them into real pixels
and (red, green, blue, alpha).

What these tests prove: each unit is measured against the right thing
(the output scale, the parent, the font size), a typo is refused with a
message that shows the bad text, and the three ways to write a colour
give the colour meant.

What they do not cover: where lengths are used (placement, stacks: their
own test files).
"""

import pytest

from shared.layout_engine.colours import ffmpeg_colour, parse_colour, with_opacity
from shared.layout_engine.errors import LayoutDocumentError
from shared.layout_engine.lengths import Length, LengthContext, parse_length, to_pixels

# A 720-line output of a 1080-line design (scale 2/3), inside a parent of
# 600×300 real pixels, for an element whose font is 30 px.
CONTEXT = LengthContext(scale=2 / 3, parent_width=600.0, parent_height=300.0, font_px=30.0)

# Each row: a length as written, what it is in real pixels in CONTEXT, and why the row exists.
LENGTH_ROWS = [
    # Design pixels follow the output's scale: 96 px at 720 lines is 64.
    pytest.param("96px", 64.0, id="design-pixels-scale-with-the-output"),
    # Per cent of the parent's width: "10% from the left".
    pytest.param("10%w", 60.0, id="percent-of-the-parents-width"),
    # Per cent of the parent's height.
    pytest.param("50%h", 150.0, id="percent-of-the-parents-height"),
    # em is of the element's own font size: letter spacing follows the text.
    pytest.param("0.1em", 3.0, id="em-of-the-font-size"),
    # Negative lengths move the other way (an offset up or to the left).
    pytest.param("-20px", -20 * 2 / 3, id="negative-offset"),
    # A plain zero needs no unit.
    pytest.param(0, 0.0, id="plain-zero"),
]


@pytest.mark.parametrize(("written", "expected_pixels"), LENGTH_ROWS)
def test_each_unit_is_measured_against_the_right_thing(written, expected_pixels):
    # Arrange: the length as the layout writes it (in the parametrize row).

    # Act: read it and measure it in the context above.
    pixels = to_pixels(parse_length(written), CONTEXT)

    # Assert: the real pixels the row expects.
    assert pixels == pytest.approx(expected_pixels), f"{written!r} must be {expected_pixels} px"


# Each row: something that is not a length, and why it must be refused.
BAD_LENGTH_ROWS = [
    # A number without a unit could be pixels or per cent: say which.
    pytest.param("20", id="no-unit"),
    # A bare "%" does not say of what: "%w" or "%h".
    pytest.param("10%", id="percent-of-nothing"),
    # Units this engine does not have.
    pytest.param("2rem", id="unknown-unit"),
    # Not a number at all.
    pytest.param("wide", id="a-word"),
    # A non-zero number without a unit.
    pytest.param(20, id="bare-number"),
]


@pytest.mark.parametrize("written", BAD_LENGTH_ROWS)
def test_what_is_not_a_length_is_refused_with_the_text_in_the_message(written):
    # Arrange: the bad text (in the parametrize row).

    # Act and assert: reading it raises, and the message shows what was written.
    with pytest.raises(LayoutDocumentError) as refused:
        parse_length(written)
    assert repr(written) in str(refused.value), "the message must show the bad text"


def test_a_length_read_once_is_kept_as_it_is():
    # Arrange: a length already read.
    length = Length(20.0, "px")

    # Act: read it again.
    again = parse_length(length)

    # Assert: the very same value comes back.
    assert again is length, "an already-read length is not read again"


# Each row: a colour as written, its (red, green, blue, alpha), and why the row exists.
COLOUR_ROWS = [
    # The plain form: opaque.
    pytest.param("#e8ecf4", (0xE8, 0xEC, 0xF4, 255), id="hex"),
    # Two more hex digits are the alpha.
    pytest.param("#e8ecf480", (0xE8, 0xEC, 0xF4, 0x80), id="hex-with-alpha"),
    # CSS's form, as BajaOvrLay's tokens write the slate panel: 84 % opaque.
    pytest.param("rgb(20 25 48 / 0.84)", (20, 25, 48, 214), id="css-rgb-with-alpha"),
    # The same form without an alpha is opaque.
    pytest.param("rgb(20 25 48)", (20, 25, 48, 255), id="css-rgb"),
]


@pytest.mark.parametrize(("written", "expected"), COLOUR_ROWS)
def test_each_way_to_write_a_colour_gives_the_colour_meant(written, expected):
    # Arrange: the colour as the layout writes it (in the parametrize row).

    # Act: read it.
    colour = parse_colour(written)

    # Assert: red, green, blue and alpha, each 0 to 255.
    assert colour == expected, f"{written!r} must be {expected}"


@pytest.mark.parametrize("written", ["blue", "#12345", "rgb(300 0 0)", "rgb(1 2 3 / 2)"])
def test_what_is_not_a_colour_is_refused(written):
    # Arrange: a colour name, a hex one digit short, a channel above 255
    # and an alpha above 1 (in the parametrize list).

    # Act and assert: each is refused.
    with pytest.raises(LayoutDocumentError):
        parse_colour(written)


def test_opacity_multiplies_the_colours_own_alpha():
    # Arrange: the slate panel, already 84 % opaque (alpha 214).
    panel = parse_colour("rgb(20 25 48 / 0.84)")

    # Act: draw it at half opacity, and at full opacity.
    half, full = with_opacity(panel, 0.5), with_opacity(panel, 1.0)

    # Assert: half of 214 is 107; full opacity changes nothing.
    assert half == (20, 25, 48, 107), "the alpha is multiplied, the colour kept"
    assert full == panel, "an opacity of 1 leaves the colour as it is"


def test_ffmpeg_takes_a_colour_as_hex_with_its_alpha():
    # Arrange: the theme's text colour.
    text_colour = (242, 244, 248, 255)

    # Act: write it the way drawtext's fontcolor wants it.
    written = ffmpeg_colour(text_colour)

    # Assert: 0x, then red, green, blue and alpha in hex.
    assert written == "0xf2f4f8ff", "ffmpeg's colour form is 0xRRGGBBAA"
