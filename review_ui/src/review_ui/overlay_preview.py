"""The overlay preview's look: BajaOvrLay's tokens.css, Bebas Neue and the units' font.

The job page draws the clip's overlay over the proxy in HTML/CSS, with the
very files the worker draws the clip with: overlay_theme/ holds byte-for-
byte copies of worker/src/worker/overlay_theme/'s tokens.css, fonts and
licences (tools/refresh_overlay_theme.py and tools/refresh_unit_font.py
write both; tests keep them equal). The review UI image does not contain
the worker, hence the copy. Bebas Neue (LIVESTACK-48) draws everything but
the clock's and the speed's units, which are Roboto Condensed Medium
(LIVESTACK-76): Bebas Neue has no lowercase.

tokens.css declares its custom properties on `:root`, and some names
(--radius, --text) mean something else in the review UI's own app.css.
So it is served *scoped*: the one `:root` rule becomes `.overlay-preview`,
the preview's own element, and nothing else on the page changes. An
@font-face for each vendored font is added: Bebas Neue under the family
name the tokens ask for ('Bebas Neue'), and 'Roboto Condensed' at weight
500, which css/overlay_preview.css asks for on the units.
"""

import hashlib
import re
from functools import cache
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

THEME_DIR = Path(__file__).parent / "overlay_theme"
TOKENS_FILE = "tokens.css"
FONT_FILE = "BebasNeue-Regular.ttf"
# The clock's and the speed's units (LIVESTACK-76).
UNIT_FONT_FILE = "RobotoCondensed-Medium.ttf"
URL_PREFIX = "/review/overlay-theme"
# The preview's element (templates/job.html); the tokens apply inside it only.
PREVIEW_SELECTOR = ".overlay-preview"
# The rule that opens the declarations: ":root {" at the start of a line
# (the word also appears in a comment, which must stay as it is).
_ROOT_RULE = re.compile(r"^:root(\s*\{)", re.MULTILINE)
# Browsers cache a theme file for a day. Its URL carries a hash of the
# file's own content (overlay_theme_url), so a changed file has a new URL
# and is fetched at once; the hand-bumped package version did not change
# on deploys (2026-12-04, static_files.py).
CACHE_SECONDS = 24 * 3600

router = APIRouter(prefix=URL_PREFIX)


class ThemeScopeError(ValueError):
    """tokens.css changed shape: not exactly one `:root {` rule to scope."""


def scoped_tokens_css(css_text: str) -> str:
    """tokens.css with its `:root` rule applying to the preview only, plus the two fonts."""
    scoped, count = _ROOT_RULE.subn(PREVIEW_SELECTOR + r"\1", css_text)
    if count != 1:
        raise ThemeScopeError(f"expected one ':root {{' rule in tokens.css, found {count}")
    font_face = (
        "@font-face {\n"
        "  font-family: 'Bebas Neue';\n"
        f"  src: url('{URL_PREFIX}/{FONT_FILE}') format('truetype');\n"
        "  font-weight: 400;\n"
        "  font-display: block;\n"
        "}\n"
    )
    unit_font_face = (
        "@font-face {\n"
        "  font-family: 'Roboto Condensed';\n"
        f"  src: url('{URL_PREFIX}/{UNIT_FONT_FILE}') format('truetype');\n"
        "  font-weight: 500;\n"
        "  font-display: block;\n"
        "}\n"
    )
    return font_face + unit_font_face + scoped


@cache
def _served_tokens_css() -> str:
    return scoped_tokens_css((THEME_DIR / TOKENS_FILE).read_text(encoding="utf-8"))


@cache
def _content_hash(file_name: str) -> str:
    """The first 12 hex digits of the SHA-256 of a theme file as it is served."""
    if file_name == TOKENS_FILE:
        served_bytes = _served_tokens_css().encode("utf-8")
    else:
        served_bytes = (THEME_DIR / file_name).read_bytes()
    return hashlib.sha256(served_bytes).hexdigest()[:12]


def overlay_theme_url(file_name: str) -> str:
    """The URL of a theme file; the hash of its content in the query changes when it does."""
    return f"{URL_PREFIX}/{file_name}?v={_content_hash(file_name)}"


@router.get(f"/{TOKENS_FILE}")
def tokens_css() -> Response:
    return Response(
        _served_tokens_css(),
        media_type="text/css",
        headers={"Cache-Control": f"public, max-age={CACHE_SECONDS}"},
    )


@router.get(f"/{FONT_FILE}")
def font_file() -> FileResponse:
    return FileResponse(
        THEME_DIR / FONT_FILE,
        media_type="font/ttf",
        headers={"Cache-Control": f"public, max-age={CACHE_SECONDS}"},
    )


@router.get(f"/{UNIT_FONT_FILE}")
def unit_font_file() -> FileResponse:
    """The clock's and the speed's units' font (LIVESTACK-76)."""
    return FileResponse(
        THEME_DIR / UNIT_FONT_FILE,
        media_type="font/ttf",
        headers={"Cache-Control": f"public, max-age={CACHE_SECONDS}"},
    )
