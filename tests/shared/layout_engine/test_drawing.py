"""The pixels: boxes, text, images and the frame at a moment.

What this module is for: shared.layout_engine.draw and .draw_shapes turn
placed elements into pixels with Pillow, and shared.layout_engine.still
lays the layers that are on at a moment onto one transparent frame (what
the golden images and a preview are made of).

What these tests prove, by looking at pixels of small made-up layouts:
  * a box: its colour and opacity, rounded corners (one radius, or one
    per corner), a gradient, a border, a shadow under it;
  * text is drawn in its colour inside its box;
  * the arrow run is a flat shape, a run can be raised above the
    baseline, and a stroke outlines the letters;
  * an image is fitted whole (contain) or fills its box (cover), from an
    asset or from the data, and is hidden when the data names none;
  * the frame at a moment shows only the layers that are on, a fading
    layer at its alpha, and the clock's digits at that moment's count.

What they do not cover: the look of the real overlay (the worker's
golden images compare every pixel of it).
"""

import pytest
from PIL import Image

from shared.layout_engine.assets import FolderAssets, asset_reference
from shared.layout_engine.engine import arrange_overlay, draw_overlay
from shared.layout_engine.errors import MissingAssetError
from shared.layout_engine.still import compose_frame
from shared.layout_engine.text_fit import run_width
from tests.shared.layout_engine.samples import (
    SAMPLE_DATA,
    arrange_sample,
    box_element,
    read_sample,
    sample_theme,
    text_element,
)
from tests.shared.layout_engine.test_clock import clock_element

SLATE = (0x14, 0x19, 0x30, 255)
WHITE = (255, 255, 255, 255)
CLEAR = (0, 0, 0, 0)


def drawn(elements: list[dict], data: dict | None = None) -> Image.Image:
    """The frame (1920×1080) of a sample layout whose elements are all on for the whole clip."""
    layers = draw_overlay(arrange_sample(elements, data))
    frame = Image.new("RGBA", (1920, 1080), CLEAR)
    for layer in layers:
        frame.alpha_composite(layer.image)
    return frame


def plain_box(**fields) -> dict:
    """A 200×100 slate box at (100, 100); `fields` change it."""
    element = {
        "type": "box",
        "background": "#141930",
        "width": "200px",
        "height": "100px",
        "place": {"x": "100px", "y": "100px"},
    }
    element.update(fields)
    return element


# --- Boxes ---


def test_a_box_is_its_colour_inside_and_nothing_outside():
    # Arrange and act: draw a plain box.
    frame = drawn([plain_box()])

    # Assert: slate inside, transparent just outside each edge.
    assert frame.getpixel((200, 150)) == SLATE, "the box's own colour"
    assert frame.getpixel((99, 150)) == CLEAR and frame.getpixel((300, 150)) == CLEAR
    assert frame.getpixel((200, 99)) == CLEAR and frame.getpixel((200, 200)) == CLEAR


def test_opacity_and_a_translucent_colour_both_reach_the_alpha():
    # Arrange and act: a box at half opacity, and one in an 84 % opaque colour.
    half = drawn([plain_box(opacity=0.5)])
    panel = drawn([plain_box(background="rgb(20 25 48 / 0.84)")])

    # Assert: alpha 128 (half of 255, rounded) and 214 (0.84 × 255).
    assert half.getpixel((200, 150))[3] == 128
    assert panel.getpixel((200, 150))[3] == 214


def test_a_radius_rounds_every_corner_smoothly():
    # Arrange and act: the box with a 20 px radius.
    frame = drawn([plain_box(radius="20px")])

    # Assert: the very corner pixel is cut away, a pixel well inside the
    # corner's circle is solid, and the curve between them is smoothed.
    assert frame.getpixel((100, 100))[3] == 0, "the corner is rounded off"
    assert frame.getpixel((115, 115)) == SLATE, "inside the curve"
    edge_alphas = {frame.getpixel((x, 101))[3] for x in range(100, 125)}
    assert any(0 < alpha < 255 for alpha in edge_alphas), "the curve has soft edge pixels"


def test_each_corner_can_have_its_own_radius():
    # Arrange and act: only the top-left corner rounded (30 px).
    frame = drawn([plain_box(radius={"top_left": "30px"})])

    # Assert: that corner is cut, the other three are square.
    assert frame.getpixel((101, 101))[3] == 0, "top-left is rounded"
    assert frame.getpixel((298, 101)) == SLATE, "top-right is square"
    assert frame.getpixel((298, 198)) == SLATE, "bottom-right is square"
    assert frame.getpixel((101, 198)) == SLATE, "bottom-left is square"


def test_a_gradient_goes_from_its_start_colour_to_its_end_colour():
    # Arrange and act: black at the top to white at the bottom, then left to right.
    vertical = drawn([plain_box(background={"start": "#000000", "end": "#ffffff"})])
    horizontal = drawn(
        [plain_box(background={"start": "#000000", "end": "#ffffff", "direction": "horizontal"})]
    )

    # Assert: dark where it starts, light where it ends, in between half way.
    assert vertical.getpixel((200, 102))[0] < 30 and vertical.getpixel((200, 197))[0] > 225
    assert 100 < vertical.getpixel((200, 150))[0] < 155, "about half way in the middle"
    assert horizontal.getpixel((102, 150))[0] < 30 and horizontal.getpixel((297, 150))[0] > 225


def test_a_border_is_a_ring_of_its_colour_around_the_fill():
    # Arrange and act: a slate box with a 4 px white border.
    frame = drawn([plain_box(border={"width": "4px", "color": "#ffffff"})])

    # Assert: white on the edge, slate past the border's width.
    # (White within a shade: the shape is drawn large and scaled down.)
    assert min(frame.getpixel((101, 150))) >= 250, "the border"
    assert min(frame.getpixel((200, 101))) >= 250, "all the way round"
    inside = frame.getpixel((110, 150))
    assert all(abs(a - b) <= 3 for a, b in zip(inside, SLATE, strict=True)), "the fill inside it"


def test_a_shadow_is_drawn_under_and_beside_the_box():
    # Arrange and act: a shadow 10 px down and to the right, blurred 4 px, black.
    frame = drawn([plain_box(shadow={"x": "10px", "y": "10px", "blur": "4px", "color": "#000000"})])

    # Assert: below the box's bottom edge there is dark, translucent shadow;
    # the box itself is untouched on top of it.
    below = frame.getpixel((200, 205))
    assert below[:3] == (0, 0, 0) and below[3] > 100, "the shadow shows beyond the box"
    assert frame.getpixel((200, 150)) == SLATE, "the box is drawn over its shadow"
    assert frame.getpixel((200, 95))[3] == 0, "nothing above: the shadow went down"


# --- Text ---


def text_in_a_box(**text_fields) -> list[dict]:
    """White "BAJA" at 80 px in an opaque slate box."""
    words = text_element("BAJA", font_size="80px", **text_fields)
    return [box_element([words], padding="20px", place={"x": "100px", "y": "100px"})]


def test_text_is_drawn_in_its_colour_inside_its_box():
    # Arrange and act: draw the word.
    frame = drawn(text_in_a_box())

    # Assert: the box holds both its own colour and pure white letter pixels.
    colours = {colour for _count, colour in frame.getcolors(maxcolors=100_000)}
    assert WHITE in colours, "solid white inside the letters"
    assert SLATE in colours, "the box around them"


def test_the_arrow_run_is_a_flat_shape_not_a_letter():
    # Arrange: "1 → 2" with the arrow drawn as a shape, at 60 px.
    element = text_element("1 ", font_size="60px", id="words")
    element["runs"] += [{"arrow": {}, "gap_before": "12px", "gap_after": "12px"}, {"text": "2"}]
    arrangement = arrange_sample([{**element, "place": {"x": "100px", "y": "100px"}}])
    node = arrangement.find("words")
    [layer] = draw_overlay(arrangement)

    # Act: find the ink between the "1 " and the "2" (the arrow's place).
    one, arrow, _two = node.fitted.lines[0]
    arrow_left = node.left + run_width(one, 60.0, 1.0) + 12
    arrow_right = arrow_left + arrow.arrow.length_em * 60
    area = layer.image.crop(
        (int(arrow_left), int(node.top), int(arrow_right) + 1, int(node.bottom))
    )
    left, top, right, bottom = area.getchannel("A").getbbox()

    # Assert: about as long as the arrow's length says (0.6 em = 36 px) and
    # flat (its head is 0.36 em = 22 px tall; a capital letter is 42 px).
    assert right - left >= 34, "as long as the shape's length"
    assert bottom - top <= 24, "flat: far lower than a capital letter"


def test_a_run_can_be_raised_above_the_baseline():
    # Arrange: "m" then a small "2" as a superscript (raised by 0.5 em of its own size).
    plain = text_element("m", font_size="60px")
    plain["runs"].append({"text": "2", "size_ratio": 0.5})
    raised = text_element("m", font_size="60px")
    raised["runs"].append({"text": "2", "size_ratio": 0.5, "baseline_shift": "0.5em"})

    # Act: draw both and find where the "2" (right of the "m") has its ink.
    def ink_top_of_the_two(element: dict) -> int:
        arrangement = arrange_sample([{**element, "id": "words"}])
        node = arrangement.find("words")
        # The last 8 px of the line hold only the "2" (it is about 12 px wide).
        two_left = int(node.right - 8)
        frame = drawn([element])
        return frame.crop((two_left, 0, int(node.right) + 1, 200)).getchannel("A").getbbox()[1]

    # Assert: the raised "2" starts 15 px higher (0.5 em of its 30 px).
    assert ink_top_of_the_two(plain) - ink_top_of_the_two(raised) == 15


def test_a_stroke_outlines_the_letters():
    # Arrange and act: white letters with a 3 px red outline.
    outlined = text_element("BAJA", font_size="80px")
    outlined["runs"][0]["stroke"] = {"width": "3px", "color": "#ff0000"}
    frame = drawn([outlined])

    # Assert: both the fill and the outline colour are in the picture.
    colours = {colour for _count, colour in frame.getcolors(maxcolors=100_000)}
    assert WHITE in colours and (255, 0, 0, 255) in colours, "white letters, red outline"


# --- Images ---


@pytest.fixture
def logo_store(tmp_path):
    """An asset folder with one picture: a 200×100 red logo with a blue left half."""
    logo = Image.new("RGBA", (200, 100), (255, 0, 0, 255))
    logo.paste((0, 0, 255, 255), (0, 0, 100, 100))
    path = tmp_path / "logo.png"
    logo.save(path)
    return FolderAssets(tmp_path), asset_reference(path)


def frame_with_image(store, element: dict, data: dict) -> Image.Image:
    """The frame of a layout holding one image element, drawn with `store`'s assets."""
    layout = read_sample([{**element, "id": "logo", "place": {"x": "100px", "y": "100px"}}])
    arrangement = arrange_overlay(
        layout, sample_theme(), store, data,
        frame_width=1920, frame_height=1080, cut_in_s=0.0, cut_out_s=10.0,
    )  # fmt: skip
    frame = Image.new("RGBA", (1920, 1080), CLEAR)
    for layer in draw_overlay(arrangement):
        frame.alpha_composite(layer.image)
    return frame


def test_contain_shows_the_whole_picture_inside_the_box(logo_store):
    # Arrange: the 2:1 logo in a 100×100 box, fit "contain".
    store, reference = logo_store
    element = {"type": "image", "source": {"asset": reference}, "width": "100px", "height": "100px"}

    # Act: draw it.
    frame = frame_with_image(store, element, SAMPLE_DATA)

    # Assert: scaled to 100×50 and centred: empty above and below, both halves visible.
    assert frame.getpixel((150, 110))[3] == 0, "room left above the picture"
    assert frame.getpixel((110, 150))[:3] == (0, 0, 255), "its blue left half"
    assert frame.getpixel((190, 150))[:3] == (255, 0, 0), "its red right half"


def test_cover_fills_the_box_and_cuts_what_does_not_fit(logo_store):
    # Arrange: the same logo, fit "cover".
    store, reference = logo_store
    element = {
        "type": "image", "source": {"asset": reference},
        "width": "100px", "height": "100px", "fit": "cover",
    }  # fmt: skip

    # Act: draw it.
    frame = frame_with_image(store, element, SAMPLE_DATA)

    # Assert: the box is full top to bottom; the picture's middle is shown
    # (blue then red), its outer quarters cut away.
    assert frame.getpixel((150, 102))[3] == 255, "no room left above"
    assert frame.getpixel((120, 150))[:3] == (0, 0, 255) and frame.getpixel((180, 150))[:3] == (
        255,
        0,
        0,
    )
    assert frame.getpixel((205, 150))[3] == 0, "nothing outside the box"


def test_an_image_from_the_data_shows_only_when_the_data_names_one(logo_store):
    # Arrange: a team logo bound to the data ("team.logo"), drawn at 60 % opacity.
    store, reference = logo_store
    element = {
        "type": "image", "source": {"bind": "team.logo"},
        "width": "100px", "height": "50px", "opacity": 0.6,
    }  # fmt: skip
    with_logo = {**SAMPLE_DATA, "team": {**SAMPLE_DATA["team"], "logo": reference}}

    # Act: draw it for a clip whose team has a logo, and for one without.
    shown = frame_with_image(store, element, with_logo)
    hidden = frame_with_image(store, element, SAMPLE_DATA)

    # Assert: there, translucent; and not there at all.
    assert shown.getpixel((110, 125))[3] == 153, "60 % of 255"
    assert hidden.getbbox() is None, "no logo in the data: nothing is drawn"


def test_an_asset_that_is_not_in_the_store_is_an_error_not_a_blank(logo_store):
    # Arrange: an image naming a content hash no file has.
    store, _reference = logo_store
    element = {
        "type": "image", "source": {"asset": "sha256:" + "0" * 64},
        "width": "100px", "height": "100px",
    }  # fmt: skip

    # Act and assert: the render fails saying which asset is missing.
    with pytest.raises(MissingAssetError) as missing:
        frame_with_image(store, element, SAMPLE_DATA)
    assert "sha256:0000" in str(missing.value), "the message names the asset"


# --- The frame at a moment ---


def frame_at(elements: list[dict], seconds: float) -> Image.Image:
    """The sample layout's frame at `seconds` of the source video (clip 0–100 s)."""
    arrangement = arrange_sample(elements, cut=(0.0, 100.0))
    layers = draw_overlay(arrangement)
    return compose_frame(layers, arrangement.clip, (1920, 1080), round(seconds * 1_000_000))


def test_only_the_layers_that_are_on_are_in_the_frame():
    # Arrange: a box on from the speed mark (6 s).
    elements = [plain_box(windows=[{"start": "marks.speed"}])]

    # Act: the frame just before the mark and at it.
    before, at = frame_at(elements, 5.999999), frame_at(elements, 6.0)

    # Assert: nothing, then the box.
    assert before.getbbox() is None, "not on yet"
    assert at.getpixel((200, 150)) == SLATE, "on from its mark"


def test_a_fading_layer_is_drawn_at_its_alpha():
    # Arrange: a box that fades in over 2 s from the speed mark.
    fading = [{"start": "marks.speed", "enter": {"type": "fade", "duration": 2}}]
    elements = [plain_box(windows=fading)]

    # Act: the frame half way through the fade, and after it.
    half, full = frame_at(elements, 7.0), frame_at(elements, 9.0)

    # Assert: half the alpha, then all of it.
    assert half.getpixel((200, 150))[3] == 128, "half way through the fade"
    assert full.getpixel((200, 150))[3] == 255, "fully on"


def test_a_sliding_layer_is_drawn_where_it_is_on_its_way():
    # Arrange: a box that arrives moving right 100 px over 2 s from the speed mark.
    sliding = [
        {
            "start": "marks.speed",
            "enter": {"type": "slide", "duration": 2, "direction": "right", "distance": "100px"},
        }
    ]
    elements = [plain_box(windows=sliding)]

    # Act: the frame half way through the slide.
    frame = frame_at(elements, 7.0)

    # Assert: 50 px left of its place (x 100..300): from 50 to 250.
    assert frame.getpixel((60, 150)) == SLATE, "still left of its place"
    assert frame.getpixel((260, 150))[3] == 0, "its right part has not arrived"


def test_the_clocks_digits_show_the_count_of_that_moment():
    # Arrange: the clock (tenths up from the largada at 2 s) in a pill.
    pill = box_element([clock_element()], padding="20px", windows=[{"start": "marks.largada"}])

    # Act: the frames 5 s and 5.1 s after the largada, and the pill alone.
    at_five, a_tenth_later = frame_at([pill], 7.0), frame_at([pill], 7.1)
    [layer] = draw_overlay(arrange_sample([pill], cut=(0.0, 100.0)))

    # Assert: the digits are drawn (the frame is more than the bare pill),
    # and "5,0" and "5,1" are different pictures.
    bare = Image.new("RGBA", (1920, 1080), CLEAR)
    bare.paste(layer.image, layer.position)
    assert at_five.tobytes() != bare.tobytes(), "digits over the pill"
    assert at_five.tobytes() != a_tenth_later.tobytes(), "the count moved on"
