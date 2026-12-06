"""Reading BajaOvrLay's tokens.css: the source the Ardósia theme's values come from.

The clip overlay must look like BajaOvrLay's lower third (theme Ardósia),
and that look is defined by CSS custom properties in its tokens.css, a
copy of which is vendored in worker/src/worker/overlay_theme/ (ORIGIN.md
there). The worker itself draws from the theme file beside it
(ardosia.theme.json, design §49); this module parses the CSS so a test
can hold the two together: every token of the theme that tokens.css also
has must have the CSS's value (tests/tools/test_overlay_theme_css.py).
After a refresh of tokens.css (tools/refresh_overlay_theme.py) that test
names the theme tokens to update.

Only the CSS forms tokens.css actually uses are understood: `12px`, `0.04em`,
plain numbers, `#rrggbb`, `rgb(r g b / a)`, `var(--other)` and `calc()` of
pixel values added and subtracted. Anything else raises ThemeTokenError,
so a token that changed form fails the test instead of being misread.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VENDORED_TOKENS_CSS = REPO_ROOT / "worker" / "src" / "worker" / "overlay_theme" / "tokens.css"

_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_DECLARATION = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
_VAR = re.compile(r"^var\((--[a-z0-9-]+)\)$")
_CALC = re.compile(r"^calc\((.*)\)$")
_LENGTH = re.compile(r"^(-?\d+(?:\.\d+)?)(px|em)?$")
_HEX = re.compile(r"^#([0-9a-fA-F]{6})$")
_RGB = re.compile(r"^rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*(?:/\s*([\d.]+)\s*)?\)$")

Rgba = tuple[int, int, int, int]


class ThemeTokenError(ValueError):
    """A token is missing, or written in a CSS form this parser does not know."""


def parse_tokens(css_text: str) -> dict[str, str]:
    """Every `--name: value;` declaration in the file, comments removed, values stripped."""
    without_comments = _COMMENT.sub("", css_text)
    return {name: value.strip() for name, value in _DECLARATION.findall(without_comments)}


def resolve(tokens: dict[str, str], name: str) -> str:
    """The token's value with `var(--x)` references followed (also inside calc())."""
    if name not in tokens:
        raise ThemeTokenError(f"tokens.css has no {name}")
    value = tokens[name]
    reference = _VAR.match(value)
    if reference:
        return resolve(tokens, reference.group(1))
    return re.sub(r"var\((--[a-z0-9-]+)\)", lambda m: resolve(tokens, m.group(1)), value)


def pixels(tokens: dict[str, str], name: str) -> float:
    """A length token in pixels: `8px`, or calc() of px values joined by + and -."""
    value = resolve(tokens, name)
    calc = _CALC.match(value)
    if calc:
        # "1728px - 420px - 8px": numbers with their sign, read left to right.
        terms = re.findall(r"([+-]?)\s*(\d+(?:\.\d+)?)px", calc.group(1).replace(" ", ""))
        if not terms:
            raise ThemeTokenError(f"{name}: cannot read calc() {value!r}")
        return sum(float(number) * (-1 if sign == "-" else 1) for sign, number in terms)
    length = _LENGTH.match(value)
    if not length or length.group(2) not in ("px", None):
        raise ThemeTokenError(f"{name}: expected a px length, got {value!r}")
    return float(length.group(1))


def em(tokens: dict[str, str], name: str) -> float:
    """A letter-spacing token in em (a fraction of the font size), e.g. 0.06."""
    length = _LENGTH.match(resolve(tokens, name))
    if not length or length.group(2) != "em":
        raise ThemeTokenError(f"{name}: expected an em length, got {tokens[name]!r}")
    return float(length.group(1))


def number(tokens: dict[str, str], name: str) -> float:
    """A unitless number token, e.g. a font weight of 400."""
    length = _LENGTH.match(resolve(tokens, name))
    if not length or length.group(2) is not None:
        raise ThemeTokenError(f"{name}: expected a plain number, got {tokens[name]!r}")
    return float(length.group(1))


def colour(tokens: dict[str, str], name: str) -> Rgba:
    """A colour token as (red, green, blue, alpha), each 0..255."""
    value = resolve(tokens, name)
    hex_match = _HEX.match(value)
    if hex_match:
        digits = hex_match.group(1)
        return (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16), 255)
    rgb_match = _RGB.match(value)
    if rgb_match:
        red, green, blue, alpha = rgb_match.groups()
        opacity = float(alpha) if alpha is not None else 1.0
        return (int(red), int(green), int(blue), round(opacity * 255))
    raise ThemeTokenError(f"{name}: expected #rrggbb or rgb(r g b / a), got {value!r}")


def load_vendored_tokens(path: Path = VENDORED_TOKENS_CSS) -> dict[str, str]:
    """Every declaration of the vendored tokens.css."""
    return parse_tokens(path.read_text(encoding="utf-8"))
