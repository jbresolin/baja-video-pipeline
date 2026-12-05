"""Text: runs from the data, and what happens when the text is too wide.

What this module is for: a text element is a list of runs, each a
literal or a value bound from the data, with its own font, size and
spacing (shared.layout_engine.text_runs). When the text does not fit its
room, its `overflow` decides: shrink in steps and then cut, cut at once,
wrap onto more lines, or leave it (shared.layout_engine.text_fit).

What these tests prove:
  * bound values, case, hidden and missing runs, the `between` run and
    repeats over a list give the runs expected, in order;
  * a text's width is its letters plus the letter spacing after each
    letter plus its gaps, a smaller run measured at its own size;
  * each overflow mode does what it says, and a cut never ends on a
    separator or an arrow.

What they do not cover: the drawn pixels (test_drawing.py; the worker's
golden images).
"""

import pytest

from shared.layout_engine.fonts import load_font
from shared.layout_engine.text_fit import runs_width
from tests.shared.layout_engine.samples import (
    DISPLAY_FONT,
    SAMPLE_DATA,
    UNITS_FONT,
    arrange_sample,
    box_element,
    text_element,
)

ELLIPSIS = "…"


def runs_of(element: dict, data: dict | None = None) -> list:
    """The fitted runs of a text element with id "words" (first line); [] when hidden."""
    node = arrange_sample([{**element, "id": "words"}], data).find("words")
    return [] if node is None else node.fitted.lines[0]


def texts(runs: list) -> list[str]:
    """Each run's letters, "→" standing for an arrow shape."""
    return ["→" if run.arrow is not None else run.text for run in runs]


# --- Which runs are drawn ---


def test_a_bound_run_shows_the_datas_value_in_the_case_asked():
    # Arrange: the team's name, to be set in capitals.
    element = text_element({"bind": "team.name"}, case="upper")

    # Act: resolve it for the sample clip.
    runs = runs_of(element)

    # Assert: one run, in capitals.
    assert texts(runs) == ["BAJA SERRA AZUL"], "the bound value, upper-cased"


# Each row: a case, how "Baja serra AZUL" is set in it, and why the row exists.
CASE_ROWS = [
    pytest.param("as-is", "Baja serra AZUL", id="as-is"),
    pytest.param("upper", "BAJA SERRA AZUL", id="upper"),
    # Lowercase needs a font that has it (the units' font).
    pytest.param("lower", "baja serra azul", id="lower"),
    pytest.param("title", "Baja Serra Azul", id="title"),
]


@pytest.mark.parametrize(("case", "expected"), CASE_ROWS)
def test_each_case_sets_the_letters_as_it_says(case, expected):
    # Arrange: a literal run in the row's case.
    element = text_element("Baja serra AZUL", case=case)

    # Act: resolve it.
    runs = runs_of(element)

    # Assert: the letters as that case sets them.
    assert texts(runs) == [expected], f"case {case!r}"


def test_a_runs_own_case_wins_over_the_elements():
    # Arrange: an upper-case text whose unit run is kept as typed.
    element = text_element("66 ", case="upper")
    element["runs"].append({"text": "seg", "case": "as-is"})

    # Act: resolve it.
    runs = runs_of(element)

    # Assert: the unit kept its lowercase letters.
    assert texts(runs) == ["66 ", "seg"], "the run's own case is used"


def test_runs_that_are_hidden_or_have_no_value_are_left_out_and_between_joins_the_rest():
    # Arrange: prova, passagem (only when shown), school and a logo name
    # (missing), with a "·" between whatever is there.
    element = text_element({"bind": "prova.name"})
    element["runs"] += [
        {
            "text": {"bind": "passagem.number", "transforms": [{"name": "prefix", "text": "P"}]},
            "show": {"field": "passagem.show", "is": "true"},
        },
        {"text": {"bind": "team.school_short"}},
        {"text": {"bind": "team.logo"}},
    ]
    element["between"] = {"text": "·", "gap_before": "12px", "gap_after": "12px"}
    passagem_hidden = {**SAMPLE_DATA, "passagem": {"number": 3, "show": False}}

    # Act: resolve it with the passagem shown, and hidden.
    shown = runs_of(element)
    hidden = runs_of(element, passagem_hidden)

    # Assert: a "·" between every two visible parts, none dangling.
    assert texts(shown) == ["Enduro", "·", "P3", "·", "UFSA"], "three parts, two separators"
    assert texts(hidden) == ["Enduro", "·", "UFSA"], "the hidden part took its separator with it"
    assert [run.separator for run in shown] == [False, True, False, True, False]


def test_a_repeat_draws_its_runs_once_per_list_entry():
    # Arrange: the result's parts: a value is its number then its unit in
    # the units' font, words are capitals, "·" a separator, "→" an arrow.
    def is_kind(kind: str) -> dict:
        return {"field": "item.kind", "equals": kind}

    element = text_element("")
    element["runs"] = [
        {
            "each": "result.parts",
            "runs": [
                {"show": is_kind("value"), "text": {"bind": "item.number"}},
                {"show": is_kind("value"), "text": {"bind": "item.unit"}, "font": "units"},
                {"show": is_kind("text"), "text": {"bind": "item.text"}, "case": "upper"},
                {"show": is_kind("separator"), "text": "·", "separator": True},
                {"show": is_kind("arrow"), "arrow": {}},
            ],
        }
    ]

    # Act: resolve it for "66 s · 4 cones → 86 s".
    runs = runs_of(element)

    # Assert: the parts in order, each styled by its kind.
    assert texts(runs) == ["66", "s", "·", "4 CONES", "→", "86", "s"]
    assert [run.font_path == UNITS_FONT for run in runs] == [
        False, True, False, False, False, False, True,
    ], "only the units use the units' font"  # fmt: skip
    assert runs[4].arrow is not None and runs[4].separator, "the arrow is a shape, and a separator"


def test_a_repeat_with_a_separator_puts_it_between_entries_only():
    # Arrange: the same list with a "/" between entries, each entry shown as its kind.
    element = text_element("")
    element["runs"] = [
        {
            "each": "result.parts",
            "separator": {"text": "/"},
            "runs": [{"text": {"bind": "item.kind"}}],
        }
    ]

    # Act: resolve it.
    runs = runs_of(element)

    # Assert: four separators between five entries, none at either end.
    assert texts(runs) == ["value", "/", "separator", "/", "text", "/", "arrow", "/", "value"]


def test_a_text_whose_runs_all_vanish_is_hidden():
    # Arrange: a text bound only to a field the clip does not have.
    element = text_element({"bind": "event.name"})

    # Act: resolve it.
    runs = runs_of(element)

    # Assert: no runs at all: the element is not drawn.
    assert runs == [], "nothing to show"


# --- How wide a text is ---


def test_width_is_letters_plus_spacing_after_each_letter_plus_gaps():
    # Arrange: "UFSA" at 40 px with 0.1em letter spacing and a 12 px gap before it.
    element = text_element("UFSA", letter_spacing="0.1em")
    element["runs"][0]["gap_before"] = "12px"

    # Act: measure it.
    node = arrange_sample([{**element, "id": "words"}]).find("words")

    # Assert: the font's own width, 4 px after each of 4 letters, and the gap.
    letters = load_font(DISPLAY_FONT, 40).getlength("UFSA")
    assert node.width == pytest.approx(letters + 4 * 4.0 + 12.0), "letters, spacing, gap"


def test_a_smaller_run_is_measured_at_its_own_size_in_its_own_font():
    # Arrange: "66 " then a unit "s" at 0.75 of the size in the units' font.
    element = text_element("66 ")
    element["runs"].append({"text": "s", "font": "units", "size_ratio": 0.75})

    # Act: measure it.
    node = arrange_sample([{**element, "id": "words"}]).find("words")

    # Assert: the number at 40 px in the display font plus the unit at 30 px in the units' font.
    number = load_font(DISPLAY_FONT, 40).getlength("66 ")
    unit = load_font(UNITS_FONT, 30).getlength("s")
    assert node.width == pytest.approx(number + unit), "each run at its own size and font"
    assert node.height == sum(load_font(DISPLAY_FONT, 40).getmetrics()), "the line is the element's"


# --- Overflow ---

LONG_NAME = "Equipe de Baja com um nome absurdamente longo para caber"


def fitted_in(max_width: str, overflow: dict, text: str = LONG_NAME):
    """The text fitted into a box at most `max_width` wide: the placed text node."""
    words = text_element(text, id="words", overflow=overflow)
    return arrange_sample([box_element([words], max_width=max_width)]).find("words")


def test_text_that_fits_is_left_alone_whatever_the_mode():
    # Arrange: a short name and plenty of room, with the shrink rule.
    # Act: fit it.
    node = fitted_in("1300px", {"mode": "shrink"}, "Baja UFSA")

    # Assert: full size, whole text.
    assert node.fitted.font_px == 40.0, "no need to shrink"
    assert texts(node.fitted.lines[0]) == ["Baja UFSA"]


def test_shrink_takes_the_first_step_that_fits_and_keeps_the_text_whole():
    # Arrange: the long name, and room for about 90 % of its full width.
    full_width = fitted_in("5000px", {"mode": "shrink"}).width
    room = f"{full_width * 0.9:.0f}px"

    # Act: fit it with the default steps (100, 95, 90, 85, 80, 75 %).
    node = fitted_in(room, {"mode": "shrink"})

    # Assert: a smaller step, not under 75 %, nothing cut.
    assert 30.0 <= node.fitted.font_px < 40.0, "one of the smaller steps"
    assert node.fitted.font_px / 40.0 in (0.95, 0.9, 0.85, 0.8, 0.75), "exactly a step"
    assert texts(node.fitted.lines[0]) == [LONG_NAME], "the whole text is still there"
    assert node.width <= full_width * 0.9, "and it fits"


def test_shrink_cuts_with_an_ellipsis_at_the_last_step():
    # Arrange: the long name and room for a third of it.
    # Act: fit it.
    node = fitted_in("300px", {"mode": "shrink"})

    # Assert: at the smallest step (75 %), ending with the ellipsis, inside the room.
    assert node.fitted.font_px == 30.0, "the last step is 75 %"
    assert node.fitted.lines[0][-1].text.endswith(ELLIPSIS), "cut with an ellipsis"
    assert node.width <= 300.0


def test_shrink_uses_the_steps_the_layout_gives():
    # Arrange: only two steps: full size and half size.
    # Act: fit the long name into a third of its width.
    node = fitted_in("300px", {"mode": "shrink", "steps": [1.0, 0.5]})

    # Assert: cut at half size, the layout's last step.
    assert node.fitted.font_px == 20.0, "the layout's own last step"


def test_ellipsis_cuts_at_full_size():
    # Arrange and act: fit the long name into 300 px with the ellipsis rule.
    node = fitted_in("300px", {"mode": "ellipsis"})

    # Assert: still 40 px, ending with the ellipsis.
    assert node.fitted.font_px == 40.0, "no shrinking in this mode"
    assert node.fitted.lines[0][-1].text.endswith(ELLIPSIS)
    assert node.width <= 300.0


def test_wrap_breaks_at_spaces_into_at_most_the_lines_allowed():
    # Arrange and act: fit the long name into 420 px, wrapping onto up to 3 lines.
    node = fitted_in("420px", {"mode": "wrap", "max_lines": 3})

    # Assert: more than one line, none wider than the room, the words in order.
    lines = node.fitted.lines
    assert 2 <= len(lines) <= 3, "it needs more than one line and may use three"
    assert all(runs_width(line, 40.0, 1.0) <= 420.0 for line in lines), "every line fits"
    rejoined = "".join(run.text for line in lines for run in line).replace(ELLIPSIS, "")
    assert LONG_NAME.startswith(rejoined.strip()), "the words stay in order"
    line_height = sum(load_font(DISPLAY_FONT, 40).getmetrics())
    assert node.height == line_height * len(lines), "one line box per line"
    assert len(node.baselines) == len(lines), "one baseline per line"


def test_wrap_cuts_the_last_line_when_the_lines_run_out():
    # Arrange and act: only two lines of 200 px for the long name.
    node = fitted_in("200px", {"mode": "wrap", "max_lines": 2})

    # Assert: two lines, the second ending with the ellipsis.
    assert len(node.fitted.lines) == 2, "never more lines than allowed"
    assert node.fitted.lines[-1][-1].text.endswith(ELLIPSIS), "the rest is cut"


def test_none_leaves_the_text_as_wide_as_it_is():
    # Arrange and act: the long name in a 300 px box with no overflow rule.
    node = fitted_in("300px", {"mode": "none"})

    # Assert: untouched, wider than the box.
    assert texts(node.fitted.lines[0]) == [LONG_NAME]
    assert node.width > 300.0, "it simply overflows"


def test_a_cut_never_ends_on_a_separator_or_an_arrow():
    # Arrange: "66 s · 4 cones → 86 s" with room for the arrow but not for
    # what follows it: a naive cut would leave "… →" dangling.
    element = text_element("66 s", id="words", overflow={"mode": "ellipsis"})
    element["runs"] += [
        {"text": "·", "separator": True, "gap_before": "12px", "gap_after": "12px"},
        {"text": "4 CONES"},
        {"arrow": {}, "gap_before": "12px", "gap_after": "12px"},
        {"text": "86 s"},
    ]
    whole = arrange_sample([element]).find("words")
    up_to_the_arrow = runs_width(whole.fitted.lines[0][:4], 40.0, 1.0)

    # Act: fit it into just that room plus a little.
    room = f"{up_to_the_arrow + 10:.0f}px"
    cut = arrange_sample([box_element([element], max_width=room)]).find("words")

    # Assert: the arrow went; the words before it end with the ellipsis.
    assert texts(cut.fitted.lines[0])[-1] == "4 CONES" + ELLIPSIS, "cut back to the last words"
    assert all(run.arrow is None for run in cut.fitted.lines[0]), "no arrow left dangling"


def test_in_a_row_the_text_gives_way_to_what_cannot_shrink():
    # Arrange: a 400 px pill holding a fixed 100 px chip, a 16 px gap and a long name.
    chip = {
        "type": "box",
        "id": "chip",
        "width": "100px",
        "height": "40px",
        "background": "#386db4",
    }
    name = text_element(LONG_NAME, id="words", overflow={"mode": "shrink"})
    pill = box_element([chip, name], id="pill", max_width="400px", gap="16px", padding="8px")

    # Act: arrange it.
    arrangement = arrange_sample([pill])

    # Assert: the chip kept its size; the name took what was left (400 − 16 − 100 − 16).
    assert arrangement.find("chip").width == 100.0, "the chip cannot shrink"
    assert arrangement.find("words").width <= 268.0, "the text fits the room left over"
    assert arrangement.find("pill").width <= 400.0, "and the pill keeps to its maximum"
