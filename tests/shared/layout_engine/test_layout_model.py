"""Reading a layout file: what is accepted, and what is refused with a plain message.

What this module is for: a layout is a JSON document people will write
(and later save from a web page). shared.layout_engine.model_document
reads it with its theme: the theme's tokens are put in place, every
field is checked by the model, then every reference is checked (ids,
places, fonts, data fields, moments, overrides). A wrong layout must fail
here, with a message naming what is wrong, never later as an odd picture.

What these tests prove: a layout using the whole vocabulary is accepted;
each kind of mistake is refused and the message names it; the theme's
tokens reach the values; a layout can be written back to the JSON it was
read from.

What they do not cover: what a valid layout draws (the other test files
of this folder), and the engine version a layout asks for
(test_engine_version.py).
"""

import copy

import pytest

from shared.layout_engine.errors import LayoutDocumentError
from shared.layout_engine.model_document import read_layout, read_theme
from tests.shared.layout_engine.samples import (
    SAMPLE_THEME,
    read_sample,
    sample_layout_document,
    sample_theme,
    text_element,
)

# A layout that uses every building block and every kind of field once:
# box with gradient, border, shadow and corner radii; group; text with a
# bound run, a repeat, an arrow and a "between" run; image from the data;
# clock; placement on the canvas, a safe area and another element;
# windows with a fallback moment and both transitions; an override.
WHOLE_VOCABULARY = [
    {
        "type": "box",
        "id": "pill",
        "place": {"anchor": "bottom-left", "to": "title-safe.bottom-left", "x": "10%w"},
        "windows": [
            {
                "start": {"at": ["stopwatch.freeze", "marks.result", "clip.start"], "offset": 0.5},
                "end": {"at": "clip.end", "offset": -5},
                "enter": {"type": "fade", "duration": 0.3},
                "exit": {
                    "type": "slide",
                    "duration": 0.4,
                    "direction": "down",
                    "distance": "40px",
                    "easing": "ease-out",
                },
            }
        ],
        "background": {"start": "#141930", "end": "#283060", "direction": "horizontal"},
        "radius": {"top_left": "8px", "bottom_right": "8px"},
        "border": {"width": "2px", "color": "#ffffff"},
        "shadow": {"x": "0px", "y": "4px", "blur": "6px", "color": "#00000080"},
        "padding": {"left": "16px", "right": "16px"},
        "gap": "8px",
        "align": "baseline",
        "font_size": "token:size-name",
        "max_width": "60%w",
        "overrides": [
            {"when": {"field": "team.number", "is": "absent"}, "set": {"padding": "20px"}}
        ],
        "children": [
            {
                "type": "image",
                "source": {"bind": "team.logo"},
                "width": "1em",
                "height": "1em",
                "fit": "cover",
            },
            {
                "type": "text",
                "id": "line",
                "font": "display",
                "color": "token:text",
                "letter_spacing": "0.02em",
                "case": "upper",
                "overflow": {"mode": "wrap", "max_lines": 2},
                "between": {"text": "·", "gap_before": "12px", "gap_after": "12px"},
                "runs": [
                    {"text": {"bind": "team.name", "transforms": ["upper"]}},
                    {
                        "text": {
                            "bind": "passagem.number",
                            "transforms": [{"name": "prefix", "text": "PASSAGEM "}],
                        },
                        "show": {
                            "all": [
                                {"field": "passagem.show", "is": "true"},
                                {"any": [{"field": "video.general", "equals": False}]},
                            ]
                        },
                    },
                    {
                        "each": "result.parts",
                        "separator": {"arrow": {}},
                        "runs": [
                            {
                                "text": {"bind": "item.unit"},
                                "font": "units",
                                "size_ratio": "token:ratio",
                                "baseline_shift": "0.3em",
                                "stroke": {"width": "1px", "color": "#000000"},
                            }
                        ],
                    },
                ],
            },
        ],
    },
    {
        "type": "group",
        "id": "timer",
        "place": {"anchor": "top-right", "to": "canvas.top-right", "x": "-96px", "y": "5%h"},
        "font_size": "80px",
        "z": 2,
        "children": [
            {
                "type": "clock",
                "id": "stopwatch",
                "font": "display",
                "color": "#ffffff",
                "counts": "down",
                "start": "marks.largada",
                "from_units": {"bind": "clock.official_units"},
                "freeze": {"at": {"at": "marks.result", "offset": 1}},
                "decimals": {"bind": "clock.decimals"},
                "format": {"separator": ".", "minutes": "past-60s", "whole_digits": 2},
            }
        ],
    },
    {
        **text_element("ao vivo"),
        "id": "badge",
        "place": {"anchor": "top-center", "to": "timer.bottom-center", "y": "8px"},
    },
]


def test_a_layout_using_the_whole_vocabulary_is_accepted():
    # Arrange: the layout above, with the sample theme.

    # Act: read it (this raises if anything in it is refused).
    layout = read_sample(WHOLE_VOCABULARY)

    # Assert: its three top-level elements are there, tokens already in place.
    assert [element.id for element in layout.elements] == ["pill", "timer", "badge"]
    assert layout.elements[0].font_size == "44px", "token:size-name became the theme's 44px"
    unit_run = layout.elements[0].children[1].runs[2].runs[0]
    assert unit_run.size_ratio == 0.5, "a token may be a plain number too"


def test_a_layout_is_written_back_as_the_json_it_was_read_from():
    # Arrange: the whole-vocabulary layout, read.
    layout = read_sample(WHOLE_VOCABULARY)

    # Act: write it out and read that again.
    written = layout.model_dump(mode="json", by_alias=True, exclude_unset=True)
    read_again = read_layout(written, sample_theme())

    # Assert: nothing was lost or changed on the way.
    assert read_again == layout, "a layout must survive being saved and loaded"


def broken(change) -> list[dict]:
    """The whole-vocabulary layout with one thing changed by `change(elements)`."""
    elements = copy.deepcopy(WHOLE_VOCABULARY)
    change(elements)
    return elements


def set_field(path: list, value):
    """A change that sets elements[path...] = value."""

    def change(elements):
        target = elements
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return change


# Each row: one mistake, a piece of the message that must name it, and why the row exists.
MISTAKE_ROWS = [
    # A misspelt key would otherwise be silently ignored.
    pytest.param(set_field([0, "backgruond"], "#000000"), "backgruond", id="unknown-key"),
    # A length without a unit.
    pytest.param(set_field([0, "gap"], "8"), "is not a length", id="length-without-unit"),
    # A colour that is not one.
    pytest.param(set_field([0, "border", "color"], "white"), "is not a colour", id="bad-colour"),
    # An element type the engine does not have.
    pytest.param(set_field([0, "type"], "circle"), "type", id="unknown-element-type"),
    # Two elements with the same id could not be told apart in a reference.
    pytest.param(set_field([2, "id"], "pill"), "'pill' is used twice", id="duplicate-id"),
    # An id that would be ambiguous in "canvas.top-left".
    pytest.param(set_field([2, "id"], "canvas"), "not a usable id", id="reserved-id"),
    # A placement on something that does not exist.
    pytest.param(
        set_field([2, "place", "to"], "nowhere.top-left"), "is not a place", id="unknown-place"
    ),
    # A placement on a point that is not one of the nine.
    pytest.param(
        set_field([2, "place", "to"], "timer.middle"), "is not a place", id="unknown-point"
    ),
    # Two elements placed on each other have no place to start from.
    pytest.param(
        set_field([1, "place", "to"], "badge.top-left"), "placed on itself", id="placement-circle"
    ),
    # Only a top-level element is placed and timed.
    pytest.param(
        set_field([0, "children", 1, "windows"], [{}]),
        "only a top-level element",
        id="window-on-a-child",
    ),
    # A font the theme does not have.
    pytest.param(
        set_field([0, "children", 1, "font"], "serif"), "no font 'serif'", id="unknown-font"
    ),
    # A text with no font size anywhere above it cannot be drawn.
    pytest.param(set_field([0, "font_size"], None), "has no font_size", id="no-font-size"),
    # A token the theme does not have.
    pytest.param(set_field([0, "gap"], "token:missing"), "no token 'missing'", id="unknown-token"),
    # A binding to a field the data document does not have (a typo).
    pytest.param(
        set_field([0, "children", 1, "runs", 0, "text", "bind"], "team.nmae"),
        "no field 'team.nmae'",
        id="unknown-data-field",
    ),
    # A condition on a field that does not exist.
    pytest.param(
        set_field([0, "overrides", 0, "when", "field"], "team.numbr"),
        "no field 'team.numbr'",
        id="unknown-field-in-a-condition",
    ),
    # Inside a repeat, "item." is checked against the list's entries.
    pytest.param(
        set_field([0, "children", 1, "runs", 2, "runs", 0, "text", "bind"], "item.colour"),
        "no field 'item.colour'",
        id="unknown-item-field",
    ),
    # A repeat over something that is not a list.
    pytest.param(
        set_field([0, "children", 1, "runs", 2, "each"], "team.name"),
        "must name a list",
        id="repeat-over-a-text",
    ),
    # A transform that is not in the registry.
    pytest.param(
        set_field([0, "children", 1, "runs", 0, "text", "transforms"], ["shout"]),
        "unknown transform 'shout'",
        id="unknown-transform",
    ),
    # A transform without the argument it needs.
    pytest.param(
        set_field([0, "children", 1, "runs", 0, "text", "transforms"], [{"name": "prefix"}]),
        "takes exactly: text",
        id="transform-missing-its-argument",
    ),
    # A condition must ask exactly one question.
    pytest.param(
        set_field([0, "overrides", 0, "when"], {"field": "team.number"}),
        'exactly one of "is" and "equals"',
        id="condition-without-a-question",
    ),
    # A window from a moment that is not one.
    pytest.param(
        set_field([0, "windows", 0, "start"], "largada"), "is not a moment", id="unknown-moment"
    ),
    # A moment of an element that is not a clock.
    pytest.param(
        set_field([0, "windows", 0, "start"], "badge.freeze"),
        "is not a moment",
        id="moment-of-a-non-clock",
    ),
    # A clock runs from the clip's and the data's moments, not from another clock's.
    pytest.param(
        set_field([1, "children", 0, "start"], "stopwatch.freeze"),
        "is not a moment",
        id="clock-started-by-a-clock",
    ),
    # A fade needs to last some time.
    pytest.param(
        set_field([0, "windows", 0, "enter"], {"type": "fade"}),
        "needs a duration",
        id="fade-without-duration",
    ),
    # A slide needs to know where to and how far.
    pytest.param(
        set_field([0, "windows", 0, "exit"], {"type": "slide", "duration": 0.4}),
        "needs a direction and a distance",
        id="slide-without-direction",
    ),
    # An override must give an element the model accepts.
    pytest.param(
        set_field([0, "overrides", 0, "set"], {"gap": "wide"}),
        "an override of 'pill' is not valid",
        id="override-with-a-bad-value",
    ),
    # What an element is cannot be overridden.
    pytest.param(
        set_field([0, "overrides", 0, "set"], {"id": "other"}),
        "cannot set id",
        id="override-of-the-id",
    ),
    # An image needs a box to be fitted into.
    pytest.param(
        set_field([0, "children", 0, "width"], "auto"), "needs a width and a height", id="image"
    ),
    # A clock counting down must know where it starts.
    pytest.param(
        set_field([1, "children", 0, "from_units"], None), "needs from_units", id="clock-down"
    ),
    # A clock's freeze is a count or a moment, not both.
    pytest.param(
        set_field([1, "children", 0, "freeze"], {"units": 10, "at": "clip.end"}),
        'exactly one of "units" and "at"',
        id="clock-freeze-both",
    ),
    # Overflow steps must shrink.
    pytest.param(
        set_field([0, "children", 1, "overflow"], {"mode": "shrink", "steps": [0.8, 0.9]}),
        "steps must go down",
        id="overflow-steps-going-up",
    ),
]


@pytest.mark.parametrize(("change", "message_part"), MISTAKE_ROWS)
def test_each_mistake_is_refused_and_named(change, message_part):
    # Arrange: the valid layout with the row's one mistake.
    elements = broken(change)

    # Act and assert: reading it raises, and the message names the mistake.
    with pytest.raises(LayoutDocumentError) as refused:
        read_sample(elements)
    assert message_part in str(refused.value), (
        f"the message must say {message_part!r}: {refused.value}"
    )


def test_every_reference_problem_is_reported_in_one_go():
    # Arrange: a layout with two unrelated reference mistakes.
    elements = broken(set_field([2, "place", "to"], "nowhere.top-left"))
    elements[0]["children"][1]["font"] = "serif"

    # Act: read it.
    with pytest.raises(LayoutDocumentError) as refused:
        read_sample(elements)

    # Assert: both are in the message, so the layout is fixed in one go.
    message = str(refused.value)
    assert "is not a place" in message and "no font 'serif'" in message, message


def test_a_layout_for_another_theme_is_refused():
    # Arrange: a layout that says it uses a theme called "noite".
    document = sample_layout_document([text_element("ao vivo")], theme="noite")

    # Act and assert: it is not read with the sample theme.
    with pytest.raises(LayoutDocumentError) as refused:
        read_layout(document, sample_theme())
    assert "uses theme 'noite'" in str(refused.value), "the message names the theme wanted"


def test_a_theme_with_a_bad_asset_reference_is_refused():
    # Arrange: a theme whose font is named by a file name instead of a content hash.
    document = copy.deepcopy(SAMPLE_THEME)
    document["fonts"]["display"]["asset"] = "BebasNeue-Regular.ttf"

    # Act and assert: fonts are assets, named "sha256:<64 hex digits>".
    with pytest.raises(LayoutDocumentError) as refused:
        read_theme(document)
    assert "fonts.display.asset" in str(refused.value), "the message says which field"


def test_a_variant_for_another_shape_replaces_canvas_and_elements():
    # Arrange: a layout with a 9:16 variant of its own canvas and elements.
    variant = {
        "aspect": "9:16",
        "canvas": {"width": 1080, "height": 1920},
        "elements": [text_element("vertical")],
    }
    layout = read_sample([text_element("horizontal")], variants=[variant])

    # Act: ask which elements serve a 16:9 frame and an upright one.
    wide = layout.variant_for(1920, 1080)
    upright = layout.variant_for(1080, 1920)

    # Assert: the layout's own for 16:9, the variant's for 9:16.
    assert wide.elements[0].runs[0].text == "horizontal", "no variant matches 16:9"
    assert upright.elements[0].runs[0].text == "vertical", "the 9:16 variant is used"
    assert upright.canvas.height == 1920, "with its own design canvas"
