"""The first layout file reproduces every golden image, pixel for pixel (LIVESTACK-80).

Background for a beginner: a "golden image" is a picture a person looked
at and approved, kept in the repository (tests/worker/golden/). Until
LIVESTACK-80 the clip overlay was drawn by code written for each pill.
Now it is drawn by the layout engine (shared.layout_engine) from a layout
file and a theme (worker/src/worker/overlay_theme/). The look must not
have changed at all: not one pixel, in any of the approved pictures.

What these tests prove: for every golden image drawn with Pillow alone
(the lower thirds, the result lines, the general videos, the clock at
three moments, the speed), the engine's frame has exactly the bytes of
the approved file: every channel of every pixel, alpha included. And
every file in the golden folder is covered by a test, so a new golden
image cannot be forgotten.

What they do not cover: the two frames of a vertical video
(overlay-clock-vertical-*.png). ffmpeg scales and blurs the picture
behind the overlay there, which may round differently on another
processor, so they keep their own test with a small tolerance
(test_clock_framings_real_ffmpeg.py). On the machine these were
developed on they are byte-identical too.

The other golden tests (test_overlay*.py) compare the same pictures with
a tolerance for font smoothing; this one allows none. A failure here is
a bug in the engine or in the layout file, never a reason to refresh a
golden image.
"""

import pytest
from PIL import Image

from shared.pass_clock import microseconds
from tests.worker.framing_golden import FRAMING_GOLDEN_CASES
from tests.worker.overlay_golden import (
    ABORT_GOLDEN_CASES,
    CLOCK_GOLDEN_CASES,
    GENERAL_GOLDEN_CASES,
    GOLDEN_CASES,
    GOLDEN_CUT_IN_S,
    GOLDEN_PATH,
    GOLDEN_TEXT,
    RESULT_GOLDEN_CASES,
    SPEED_GOLDEN_CASES,
    frame_at,
    render_clock_frame,
    render_speed_frame,
)

# Every still golden image: the file → the overlay text it shows. They are
# clips without a clock, so any frame is the picture; the first is taken.
STILL_GOLDENS = {
    GOLDEN_PATH: GOLDEN_TEXT,
    **{path: text for text, path in GOLDEN_CASES.values()},
    **{path: text for text, path in RESULT_GOLDEN_CASES.values()},
    **{path: text for text, path in GENERAL_GOLDEN_CASES.values()},
}
# Every golden frame with a clock: the file → (text, the clock's count, speed shown).
CLOCK_GOLDENS = {
    **{path: (text, units, False) for text, units, path in CLOCK_GOLDEN_CASES.values()},
    **{path: (text, units, shown) for text, units, shown, path in SPEED_GOLDEN_CASES.values()},
}
FRAMED_GOLDENS = {path for _framing, path in FRAMING_GOLDEN_CASES.values()}
# The frames of a run not completed (LIVESTACK-91), at the abort mark; their
# own test is tests/worker/test_aborted_run_overlay.py.
ABORT_GOLDENS = {path for _text, path in ABORT_GOLDEN_CASES.values()}


def differing_pixels(drawn: Image.Image, golden: Image.Image) -> int:
    """How many pixels differ at all, in any channel (alpha included); 0 = identical."""
    drawn_bytes, golden_bytes = drawn.convert("RGBA").tobytes(), golden.convert("RGBA").tobytes()
    if drawn_bytes == golden_bytes:
        return 0
    # Four bytes per pixel: red, green, blue, alpha.
    count = 0
    for start in range(0, len(golden_bytes), 4):
        if drawn_bytes[start : start + 4] != golden_bytes[start : start + 4]:
            count += 1
    return count


@pytest.mark.parametrize("golden_path", sorted(STILL_GOLDENS), ids=lambda path: path.stem)
def test_each_still_overlay_is_the_golden_image_pixel_for_pixel(golden_path):
    # Arrange: the approved picture and the overlay text it shows.
    text = STILL_GOLDENS[golden_path]
    golden = Image.open(golden_path)

    # Act: the engine's frame of that clip (its first: nothing in it changes).
    drawn = frame_at(text, microseconds(GOLDEN_CUT_IN_S))

    # Assert: the same size and not one differing pixel.
    assert drawn.size == golden.size == (1920, 1080), "the whole 1920×1080 frame"
    assert differing_pixels(drawn, golden) == 0, f"{golden_path.name} must be reproduced exactly"


@pytest.mark.parametrize("golden_path", sorted(CLOCK_GOLDENS), ids=lambda path: path.stem)
def test_each_clock_frame_is_the_golden_image_pixel_for_pixel(golden_path):
    # Arrange: the approved frame, its overlay text, the count its clock
    # shows and whether the speed is on in it.
    text, units, speed_shown = CLOCK_GOLDENS[golden_path]
    golden = Image.open(golden_path)

    # Act: the engine's frame at the moment the clock shows that count
    # (with the speed: a frame at or after the speed mark).
    if text.speed is not None:
        drawn = render_speed_frame(text, units, speed_shown)
    else:
        drawn = render_clock_frame(text, units)

    # Assert: not one differing pixel: pills, unit, digits, result, speed.
    assert drawn.size == golden.size == (1920, 1080), "the whole 1920×1080 frame"
    assert differing_pixels(drawn, golden) == 0, f"{golden_path.name} must be reproduced exactly"


def test_every_golden_image_in_the_folder_is_covered():
    # Arrange: every PNG in the golden folder.
    in_the_folder = set(GOLDEN_PATH.parent.glob("*.png"))

    # Act: the files the tests above (and the framing test) compare.
    covered = set(STILL_GOLDENS) | set(CLOCK_GOLDENS) | FRAMED_GOLDENS | ABORT_GOLDENS

    # Assert: the same set: 13 stills, 7 clock frames, 2 framed frames, 2 aborted runs.
    assert covered == in_the_folder, "a golden image without a test, or a test without its image"
    counts = (len(STILL_GOLDENS), len(CLOCK_GOLDENS), len(FRAMED_GOLDENS), len(ABORT_GOLDENS))
    assert counts == (13, 7, 2, 2)
