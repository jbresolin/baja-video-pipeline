"""The overlay's frame at one moment, drawn with Pillow alone.

The render lays the layers on with ffmpeg; this module answers "what does
the overlay look like at time t?" without ffmpeg: every layer that is on
at that moment is laid onto a transparent frame, with its fade's alpha
and its slide's offset, and each clock's digits are written as ffmpeg
writes them (same font, colour and place, right-aligned). It is what the
golden images are made of, and what a preview of a layout will show.

The moment is given in whole microseconds of the source video, so a test
can ask for the exact frame a clock stops on.
"""

from PIL import Image, ImageDraw

from shared.layout_engine.clock_face import clock_text, clock_units_at
from shared.layout_engine.fonts import load_font
from shared.layout_engine.layers import Layer
from shared.layout_engine.timing import ClipTimes
from shared.layout_engine.transitions import alpha_at, offset_at


def with_alpha(picture: Image.Image, alpha: float) -> Image.Image:
    """The picture with its own alpha multiplied by `alpha` (1 leaves it as it is)."""
    if alpha >= 1.0:
        return picture
    faded = picture.copy()
    faded.putalpha(picture.getchannel("A").point(lambda value: round(value * alpha)))
    return faded


def compose_frame(
    layers: list[Layer], clip: ClipTimes, frame_size: tuple[int, int], source_us: int
) -> Image.Image:
    """The overlay at `source_us` (microseconds of the source video), on a transparent frame."""
    frame = Image.new("RGBA", frame_size, (0, 0, 0, 0))
    for layer in layers:
        alpha = alpha_at(layer.windows, clip, source_us)
        if alpha <= 0.0:
            continue
        shift_x, shift_y = offset_at(layer.windows, clip, source_us)
        # Each part goes on a frame-sized sheet first, so a sliding layer
        # may be partly outside the frame.
        sheet = Image.new("RGBA", frame_size, (0, 0, 0, 0))
        x, y = layer.position
        sheet.paste(layer.image, (round(x + shift_x), round(y + shift_y)))
        frame.alpha_composite(with_alpha(sheet, alpha))
        for digits in layer.clocks:
            text = clock_text(digits.face, clock_units_at(digits.face, source_us))
            sheet = Image.new("RGBA", frame_size, (0, 0, 0, 0))
            ImageDraw.Draw(sheet).text(
                (digits.text_right + shift_x, digits.baseline + shift_y),
                text,
                font=load_font(digits.font_path, digits.font_px),
                fill=digits.colour,
                anchor="rs",
            )
            frame.alpha_composite(with_alpha(sheet, alpha))
    return frame
