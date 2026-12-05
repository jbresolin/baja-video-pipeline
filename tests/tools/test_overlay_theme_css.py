"""Tests for tools/overlay_theme_css.py, and that the Ardósia theme agrees with tokens.css.

Background for a beginner: BajaOvrLay (the on-air graphics) keeps every
colour and size of its look in one CSS file, tokens.css, as "custom
properties" like `--radius: 8px;`. The worker draws the clip overlay from
its own theme file (worker/overlay_theme/ardosia.theme.json), whose
values were taken from a copy of that CSS vendored beside it. Nobody
should have to compare the two by eye, so:

What these tests prove:
  * the small CSS parser reads the forms tokens.css uses (lengths, em,
    numbers, hex and rgb colours, var() and calc()) and refuses the rest;
  * every token of the theme that tokens.css also has holds the CSS's
    value. After a refresh of tokens.css this test names what to update.

What they do not cover: tokens the theme has and the CSS does not (the
clock's size, the units' ratios): those are the clip's own, set in the
theme file and judged on the golden images.
"""

import json

import pytest

from shared.layout_engine.colours import parse_colour
from shared.layout_engine.lengths import parse_length
from tools.overlay_theme_css import (
    ThemeTokenError,
    colour,
    em,
    load_vendored_tokens,
    number,
    parse_tokens,
    pixels,
)
from worker.overlay_look import THEME_FILE, theme_folder

SAMPLE_CSS = """
:root {
  /* a comment with a fake --token: 1px; inside */
  --brand-blue: #386db4;
  --panel-base: rgb(20 25 48 / 0.84);
  --chip-car-background: var(--brand-blue);
  --radius: 8px;
  --stage: 1728px;
  --column: 420px;
  --gap: 8px;
  --max: calc(var(--stage) - var(--column) - var(--gap));
  --tracking: 0.06em;
  --weight: 400;
  --font: 'Bebas Neue', sans-serif;
}
"""


def test_declarations_are_read_and_comments_ignored():
    tokens = parse_tokens(SAMPLE_CSS)
    assert tokens["--radius"] == "8px"
    # The "--token" written inside a comment must not become a token.
    assert "--token" not in tokens


def test_hex_and_rgb_colours_become_rgba_tuples():
    tokens = parse_tokens(SAMPLE_CSS)
    assert colour(tokens, "--brand-blue") == (0x38, 0x6D, 0xB4, 255)
    # 0.84 opacity → alpha 214 of 255.
    assert colour(tokens, "--panel-base") == (20, 25, 48, 214)


def test_var_references_are_followed():
    tokens = parse_tokens(SAMPLE_CSS)
    # --chip-car-background is "var(--brand-blue)": it must resolve to the blue.
    assert colour(tokens, "--chip-car-background") == (0x38, 0x6D, 0xB4, 255)


def test_calc_of_pixels_is_computed():
    tokens = parse_tokens(SAMPLE_CSS)
    # 1728 − 420 − 8, the way BajaOvrLay computes --lower-third-max-width.
    assert pixels(tokens, "--max") == 1300


def test_em_and_plain_numbers():
    tokens = parse_tokens(SAMPLE_CSS)
    assert em(tokens, "--tracking") == 0.06
    assert number(tokens, "--weight") == 400


def test_a_missing_token_or_an_unknown_form_is_an_error_not_a_guess():
    tokens = parse_tokens(SAMPLE_CSS)
    # A token that is not in the file: the overlay cannot be drawn right.
    with pytest.raises(ThemeTokenError):
        pixels(tokens, "--not-there")
    # A font list is not a length: refusing it beats drawing garbage.
    with pytest.raises(ThemeTokenError):
        pixels(tokens, "--font")
    with pytest.raises(ThemeTokenError):
        colour(tokens, "--radius")


def theme_tokens() -> dict:
    """The tokens of the worker's theme file."""
    return json.loads((theme_folder() / THEME_FILE).read_text(encoding="utf-8"))["tokens"]


def test_every_theme_token_the_css_also_has_holds_the_css_value():
    # Arrange: the theme's tokens and the vendored CSS's declarations.
    theme = theme_tokens()
    css = load_vendored_tokens()
    shared_names = [name for name in theme if f"--{name}" in css]

    # Act: read each shared token both ways, as the kind of value it is.
    disagreements = []
    for name in shared_names:
        value = theme[name]
        if value.startswith(("#", "rgb(")):
            from_theme, from_css = parse_colour(value), colour(css, f"--{name}")
        elif value.endswith("em"):
            from_theme, from_css = parse_length(value).amount, em(css, f"--{name}")
        else:
            from_theme, from_css = parse_length(value).amount, pixels(css, f"--{name}")
        if from_theme != from_css:
            disagreements.append(f"{name}: theme {from_theme}, tokens.css {from_css}")

    # Assert: most of the theme comes from the CSS, and none of it differs.
    assert len(shared_names) >= 25, "sanity: the theme and the CSS share most token names"
    assert disagreements == [], "update ardosia.theme.json to match the refreshed tokens.css"


def test_the_theme_holds_the_lower_third_of_the_brief():
    # Arrange: the numbers the LIVESTACK-38 brief quotes from tokens.css at
    # the reference commit; if a refresh changes them, this test says which.
    expected = {
        "bug-left": "96px",
        "lower-third-bottom": "140px",
        "name-height": "64px",
        "role-height": "40px",
        "radius": "8px",
        "radius-chip": "4px",
        "size-name": "44px",
        "size-role": "22px",
        "glyph-nudge": "3px",
        "lower-third-max-width": "1300px",
    }

    # Act: read the theme.
    theme = theme_tokens()

    # Assert: each size as quoted, and the four colours.
    for name, value in expected.items():
        assert theme[name] == value, f"the theme's {name} must be {value}"
    assert parse_colour(theme["panel-base"]) == (20, 25, 48, 214), "the slate panel, 84 % opaque"
    assert parse_colour(theme["text"]) == (0xE8, 0xEC, 0xF4, 255), "the text colour"
    assert parse_colour(theme["text-muted"]) == (0xAA, 0xB4, 0xC8, 255), "the muted text colour"
    assert parse_colour(theme["chip-car-background"]) == (0x38, 0x6D, 0xB4, 255), "the car chip"
