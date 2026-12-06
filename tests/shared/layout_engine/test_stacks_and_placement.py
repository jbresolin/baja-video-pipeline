"""Where things go: placement by anchors, and stacks that close up around hidden children.

What this module is for: shared.layout_engine.arrange places every
top-level element by an anchor point put on a reference point (of the
canvas, a safe area or another element), and shared.layout_engine.measure
and .place lay a box's or group's children in a row or a column.

What these tests prove:
  * "10% from the left and 20 px from the top" and its eight siblings land
    where they say, on the canvas, on a safe area and on another element;
  * an element placed on a hidden element is hidden too;
  * rows and columns add up sizes, gaps and padding; `align` and
    `justify` put children where they say, baselines included;
  * a hidden child takes no room and no gap, and a box whose children are
    all hidden is hidden itself;
  * min/max sizes hold; an override changes a field while its condition
    holds; everything scales with the output height; `z` reorders.

What they do not cover: text that does not fit (test_text.py), and the
pixels (test_drawing.py).
"""

import pytest

from tests.shared.layout_engine.samples import (
    SAMPLE_DATA,
    arrange_sample,
    box_element,
    text_element,
)


def square(element_id: str, size: int = 100, **fields) -> dict:
    """A plain box of `size` × `size` design pixels with an id."""
    return {
        "type": "box",
        "id": element_id,
        "background": "#141930",
        "width": f"{size}px",
        "height": f"{size}px",
        **fields,
    }


def edges(node) -> tuple[float, float, float, float]:
    """A placed node's (left, top, right, bottom)."""
    return node.left, node.top, node.right, node.bottom


# Each row: a placement, where the 100×100 square's top-left corner must
# land in a 1920×1080 frame, and why the row exists.
PLACEMENT_ROWS = [
    # The brief's example: 10% from the left and 20 px from the top.
    pytest.param(
        {"anchor": "top-left", "to": "canvas.top-left", "x": "10%w", "y": "20px"},
        (192.0, 20.0),
        id="ten-percent-from-the-left-twenty-px-from-the-top",
    ),
    # No placement at all: the canvas's top-left corner.
    pytest.param(None, (0.0, 0.0), id="default-is-the-top-left-corner"),
    # The element's own centre on the canvas's centre.
    pytest.param({"anchor": "center", "to": "canvas.center"}, (910.0, 490.0), id="centred"),
    # Its bottom-right corner 40 px in from the canvas's (negative offsets).
    pytest.param(
        {"anchor": "bottom-right", "to": "canvas.bottom-right", "x": "-40px", "y": "-40px"},
        (1780.0, 940.0),
        id="in-from-the-bottom-right",
    ),
    # On a safe area: its top-right corner (96 px from the right, 54 from the top).
    pytest.param(
        {"anchor": "top-right", "to": "title-safe.top-right"}, (1724.0, 54.0), id="safe-area-corner"
    ),
    # A safe area's bottom edge is 140 px above the frame's (y 940).
    pytest.param(
        {"anchor": "bottom-left", "to": "title-safe.bottom-left"}, (96.0, 840.0), id="safe-bottom"
    ),
    # The middle of an edge: top-center of the element on the canvas's top-center.
    pytest.param(
        {"anchor": "top-center", "to": "canvas.top-center"}, (910.0, 0.0), id="middle-of-an-edge"
    ),
    # % of the height, for the vertical offset.
    pytest.param({"to": "canvas.top-left", "y": "50%h"}, (0.0, 540.0), id="percent-of-the-height"),
]


@pytest.mark.parametrize(("placement", "expected_corner"), PLACEMENT_ROWS)
def test_an_anchor_on_a_reference_point_lands_where_it_says(placement, expected_corner):
    # Arrange: one 100×100 square with the row's placement.
    element = square("mark")
    if placement is not None:
        element["place"] = placement

    # Act: arrange it in a 1920×1080 frame.
    node = arrange_sample([element]).find("mark")

    # Assert: its top-left corner is where the row says.
    assert (node.left, node.top) == pytest.approx(expected_corner), f"{placement} is misplaced"


def test_an_element_is_placed_on_another_one_even_when_written_first():
    # Arrange: "the speed under the clock, 8 px gap, right edges aligned":
    # the follower is written before the element it refers to.
    follower = square(
        "under", 60, place={"anchor": "top-right", "to": "leader.bottom-right", "y": "8px"}
    )
    leader = square("leader", place={"anchor": "top-right", "to": "title-safe.top-right"})

    # Act: arrange both.
    arrangement = arrange_sample([follower, leader])

    # Assert: same right edge, 8 px under the leader's bottom.
    under, above = arrangement.find("under"), arrangement.find("leader")
    assert under.right == pytest.approx(above.right), "right edges aligned"
    assert under.top == pytest.approx(above.bottom + 8), "8 px under it"


def test_an_element_placed_on_a_hidden_element_is_hidden_too():
    # Arrange: a leader shown only for general videos (this clip is not
    # one), and a follower placed on it.
    leader = square("leader", show={"field": "video.general", "is": "true"})
    follower = square("under", place={"to": "leader.bottom-left"})

    # Act: arrange them for the sample clip.
    arrangement = arrange_sample([leader, follower])

    # Assert: neither is there.
    assert arrangement.find("leader") is None, "its condition does not hold"
    assert arrangement.find("under") is None, "nothing to be placed on: hidden too"


def test_an_element_may_be_placed_on_a_child_of_another_element():
    # Arrange: a box holding a small square, and a marker placed on that child.
    holder = box_element([square("inner", 40)], id="holder", padding="30px")
    marker = square("marker", 10, place={"to": "inner.bottom-right"})

    # Act: arrange them.
    arrangement = arrange_sample([holder, marker])

    # Assert: the marker's corner is on the child's bottom-right (30 + 40).
    assert (arrangement.find("marker").left, arrangement.find("marker").top) == (70.0, 70.0)


# --- Stacks ---


def test_a_row_adds_up_padding_children_and_gaps():
    # Arrange: a row of a 100 and a 60 square, 8 px apart, padded 16 left
    # and right and 4 above and below.
    row = box_element(
        [square("first"), square("second", 60)],
        id="row",
        gap="8px",
        padding={"left": "16px", "right": "16px", "top": "4px", "bottom": "4px"},
    )

    # Act: arrange it at the canvas's corner.
    arrangement = arrange_sample([row])

    # Assert: 16 + 100 + 8 + 60 + 16 wide, the tallest child plus padding high.
    box = arrangement.find("row")
    assert (box.width, box.height) == (200.0, 108.0), "padding, children and one gap"
    assert edges(arrangement.find("first")) == (16.0, 4.0, 116.0, 104.0), "after the padding"
    assert arrangement.find("second").left == 124.0, "one gap after the first"


def test_a_column_stacks_children_downwards():
    # Arrange: a column of two squares, 3 px apart.
    column = box_element(
        [square("upper"), square("lower", 60)], id="column", direction="column", gap="3px"
    )

    # Act: arrange it.
    arrangement = arrange_sample([column])

    # Assert: as wide as the widest, as tall as both and the gap.
    box = arrangement.find("column")
    assert (box.width, box.height) == (100.0, 163.0), "widest child; heights plus the gap"
    assert arrangement.find("lower").top == 103.0, "the second child under the first and the gap"


# Each row: an `align` value, the top of the 60 px child in a 100 px tall
# row, and why the row exists.
ALIGN_ROWS = [
    # start: against the row's top.
    pytest.param("start", 0.0, id="start"),
    # center: the same room above and below.
    pytest.param("center", 20.0, id="center"),
    # end: against the row's bottom.
    pytest.param("end", 40.0, id="end"),
]


@pytest.mark.parametrize(("align", "expected_top"), ALIGN_ROWS)
def test_align_puts_a_child_across_the_row(align, expected_top):
    # Arrange: a row with a 100 px and a 60 px square, aligned as the row says.
    row = box_element([square("tall"), square("short", 60)], id="row", align=align)

    # Act: arrange it.
    short = arrange_sample([row]).find("short")

    # Assert: the shorter child sits where `align` says.
    assert short.top == expected_top, f"align {align!r} puts the 60 px child at {expected_top}"


# Each row: a `justify` value, the left edge of the only child (100 px) in
# a 300 px wide row, and why the row exists.
JUSTIFY_ROWS = [
    pytest.param("start", 0.0, id="start"),
    # center: the car number in the middle of its chip.
    pytest.param("center", 100.0, id="center"),
    pytest.param("end", 200.0, id="end"),
]


@pytest.mark.parametrize(("justify", "expected_left"), JUSTIFY_ROWS)
def test_justify_puts_the_children_along_a_stack_larger_than_them(justify, expected_left):
    # Arrange: a row fixed at 300 px with one 100 px child.
    row = box_element([square("only")], id="row", width="300px", justify=justify)

    # Act: arrange it.
    only = arrange_sample([row]).find("only")

    # Assert: the child starts where `justify` says.
    assert only.left == expected_left, f"justify {justify!r} starts the child at {expected_left}"


def test_baseline_alignment_puts_two_sizes_of_text_on_one_line():
    # Arrange: a row of a 80 px and a 30 px text, aligned on their baselines.
    row = box_element(
        [
            text_element("66", id="big", font_size="80px"),
            text_element("s", id="small", font_size="30px"),
        ],
        id="row",
        align="baseline",
    )

    # Act: arrange it.
    arrangement = arrange_sample([row])

    # Assert: both baselines on the same pixel row, the small text lower than the big one's top.
    big, small = arrangement.find("big"), arrangement.find("small")
    assert abs(big.baselines[0] - small.baselines[0]) <= 1, "the two texts share a baseline"
    assert small.top > big.top, "the smaller text starts lower to sit on that line"


def test_a_text_is_centred_by_its_line_box_and_its_baseline_is_a_whole_pixel():
    # Arrange: a 40 px text centred in a 64 px tall box (the name pill's shape).
    pill = box_element([text_element("BAJA", id="name")], id="pill", height="64px", align="center")

    # Act: arrange it.
    name = arrange_sample([pill]).find("name")

    # Assert: the same room above and below the font's line, and a whole-pixel baseline.
    assert name.top + name.height / 2 == pytest.approx(32.0), "the line box is centred"
    assert isinstance(name.baselines[0], int), "the baseline is snapped to a whole pixel"
    assert name.top < name.baselines[0] < name.bottom, "and it is inside the line"


# --- Hidden children ---


def test_a_hidden_child_takes_no_room_and_no_gap():
    # Arrange: three squares in a row with gaps; the middle one shows only
    # for general videos (this clip is not one).
    middle = square("middle", show={"field": "video.general", "is": "true"})
    row = box_element([square("first"), middle, square("last")], id="row", gap="10px")

    # Act: arrange it.
    arrangement = arrange_sample([row])

    # Assert: two squares and one gap; the last one moved up to the first.
    assert arrangement.find("middle") is None, "hidden"
    assert arrangement.find("row").width == 210.0, "100 + 10 + 100: no room, no second gap"
    assert arrangement.find("last").left == 110.0, "the stack closed up"


def test_a_text_with_nothing_to_show_is_hidden_without_a_condition():
    # Arrange: a pill around a text bound to the team's logo (the sample has none).
    pill = box_element([text_element({"bind": "team.logo"}, id="words")], id="pill")

    # Act: arrange it.
    arrangement = arrange_sample([pill])

    # Assert: the text is hidden, and so is the pill that held nothing else.
    assert arrangement.find("words") is None, "a missing value draws nothing"
    assert arrangement.find("pill") is None, "a box whose children are all hidden is hidden"


def test_a_box_written_without_children_is_a_plain_shape_and_always_shows():
    # Arrange: a square with no children at all.

    # Act: arrange it.
    arrangement = arrange_sample([square("bar")])

    # Assert: it is there.
    assert arrangement.find("bar") is not None, "a plain shape is not 'empty'"


# --- Sizes, overrides, scale and order ---


def test_minimum_and_maximum_sizes_hold():
    # Arrange: a chip at least 48 px wide around a narrow digit, and a box
    # at most 150 px wide around 300 px of children.
    chip = box_element([text_element("1", id="digit")], id="chip", min_width="48px")
    narrow = box_element(
        [square("a", 150), square("b", 150)], id="narrow", max_width="150px", place={"y": "200px"}
    )

    # Act: arrange them.
    arrangement = arrange_sample([chip, narrow])

    # Assert: the chip grew to its minimum; the box stopped at its maximum.
    assert arrangement.find("chip").width == 48.0, "never narrower than min_width"
    assert arrangement.find("narrow").width == 150.0, "never wider than max_width"


def test_an_override_changes_a_field_while_its_condition_holds():
    # Arrange: a pill padded 8 px, or 20 px when the clip has no car number.
    pill = box_element(
        [square("inside", 10)],
        id="pill",
        padding={"left": "8px"},
        overrides=[
            {"when": {"field": "team.number", "is": "absent"}, "set": {"padding": {"left": "20px"}}}
        ],
    )
    without_number = {**SAMPLE_DATA, "team": {"name": "Baja Serra Azul"}}

    # Act: arrange it for the sample clip (car 42) and for one without a number.
    with_car = arrange_sample([pill]).find("inside")
    without_car = arrange_sample([pill], without_number).find("inside")

    # Assert: the padding as written, then as overridden.
    assert with_car.left == 8.0, "the condition does not hold: as written"
    assert without_car.left == 20.0, "the condition holds: the override's padding"


def test_everything_scales_with_the_output_height():
    # Arrange: a 100 px square 96 px in from the left, 54 px down, on a safe area.
    element = square("mark", place={"to": "title-safe.top-left"})

    # Act: arrange it for a 1280×720 output (two thirds of the 1080 design).
    arrangement = arrange_sample([element], frame=(1280, 720))

    # Assert: place and size are two thirds of the design's.
    node = arrangement.find("mark")
    assert arrangement.scale == pytest.approx(2 / 3)
    assert edges(node) == pytest.approx((64.0, 36.0, 64.0 + 200 / 3, 36.0 + 200 / 3))


def test_em_lengths_follow_the_inherited_font_size():
    # Arrange: a box with a 60 px font size whose gap is half an em, around two squares.
    row = box_element([square("a"), square("b")], id="row", font_size="60px", gap="0.5em")

    # Act: arrange it.
    arrangement = arrange_sample([row])

    # Assert: the gap is 30 px.
    assert arrangement.find("b").left == 130.0, "0.5em of 60 px after the first 100 px"


def test_drawing_order_is_document_order_unless_z_says_otherwise():
    # Arrange: three squares; the first asks to be drawn last (z 1).
    elements = [square("first", z=1), square("second"), square("third")]

    # Act: arrange them.
    arrangement = arrange_sample(elements)

    # Assert: document order among equal z, then the higher z on top.
    order = [placed.node.id for placed in arrangement.elements]
    assert order == ["second", "third", "first"], "z 0 in document order, then z 1"
