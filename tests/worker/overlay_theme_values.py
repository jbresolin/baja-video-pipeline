"""The Ardósia theme's values, by the names the worker's overlay tests use.

Test support, not a test. The clip overlay is drawn from a layout and its
theme (worker/src/worker/overlay_theme/ardosia.theme.json). The tests
say things like "the pill starts 96 px from the left"; this module reads
those numbers and colours from the theme file, so a test never retypes
one, and a changed token changes what every test expects.

Sizes are design pixels (at 1920×1080), colours (red, green, blue, alpha).
"""

import json

from shared.layout_engine.colours import parse_colour
from shared.layout_engine.lengths import parse_length
from worker.overlay_look import THEME_FILE, theme_folder

_THEME = json.loads((theme_folder() / THEME_FILE).read_text(encoding="utf-8"))
_TOKENS = _THEME["tokens"]


def _amount(token: str) -> float:
    """A length token's number: 96.0 for "96px", 0.02 for "0.02em"."""
    return parse_length(_TOKENS[token]).amount


def _colour(token: str) -> tuple[int, int, int, int]:
    return parse_colour(_TOKENS[token])


def font_path() -> str:
    """The file of the overlay's main font (Bebas Neue), found by its name in the theme."""
    return str(theme_folder() / _THEME["fonts"]["display"]["name"])


def unit_font_path() -> str:
    """The file of the units' font (Roboto Condensed Medium)."""
    return str(theme_folder() / _THEME["fonts"]["units"]["name"])


# --- Where the lower third sits on the 1920x1080 stage ---
LEFT_PX = _amount("bug-left")  # 96: the title-safe left edge
BOTTOM_OFFSET_PX = _amount("lower-third-bottom")  # 140: the bottom pill ends at y 940
PILL_GAP_PX = _amount("row-gap")  # between two pills
MAX_PILL_WIDTH_PX = _amount("lower-third-max-width")  # 1300

# --- The pills ---
PANEL_COLOUR = _colour("panel-base")
PILL_RADIUS_PX = _amount("radius")
NAME_PILL_HEIGHT_PX = _amount("name-height")
NAME_PILL_PADDING_PX = _amount("space-5")
ROLE_PILL_HEIGHT_PX = _amount("role-height")
ROLE_PILL_PADDING_PX = _amount("space-4")
ROLE_PART_GAP_PX = _amount("space-3")  # around the "·" between parts
RESULT_PILL_HEIGHT_PX = _amount("board-row-height")
RESULT_PILL_PADDING_PX = _amount("space-4")

# --- Text ---
TEXT_COLOUR = _colour("text")
MUTED_TEXT_COLOUR = _colour("text-muted")
NAME_FONT_PX = _amount("size-name")
ROLE_FONT_PX = _amount("size-role")
RESULT_FONT_PX = _amount("size-board")
NAME_TRACKING_EM = _amount("tracking-row")
ROLE_TRACKING_EM = _amount("tracking-caption")
RESULT_TRACKING_EM = _amount("tracking-row")
# A time's unit in the result line, as a fraction of the line's size.
UNIT_SIZE_RATIO = _TOKENS["unit-ratio-result"]

# --- The car chip inside the name pill ---
CHIP_BACKGROUND = _colour("chip-car-background")
CHIP_TEXT_COLOUR = _colour("chip-car-text")
CHIP_RADIUS_PX = _amount("radius-chip")
CHIP_FONT_PX = _amount("size-chip-large")
GLYPH_NUDGE_PX = _amount("glyph-nudge")

# --- The running clock and the speed under it ---
ON_AIR_CLOCK_FONT_PX = _amount("size-time")  # 56: also the speed's digits
ON_AIR_CLOCK_HEIGHT_PX = _amount("strip-height")  # 72: also the speed's pill
ON_AIR_CLOCK_PADDING_PX = _amount("space-5")
CLOCK_RIGHT_PX = LEFT_PX  # the corners mirror
CLOCK_TOP_PX = _amount("stage-safe-top")  # 54
CLOCK_FONT_PX = _amount("clip-clock-size")  # 80
CLOCK_HEIGHT_PX = _amount("clip-clock-height")  # 103
CLOCK_PADDING_PX = _amount("clip-clock-padding")  # 29
CLOCK_RADIUS_PX = _amount("clip-clock-radius")  # 11
SPEED_FONT_PX = ON_AIR_CLOCK_FONT_PX
# The clock's and the speed's unit, as a fraction of their digits.
UNIT_FONT_SIZE_RATIO = _TOKENS["unit-ratio"]
# The thin space between a number and its unit, as a fraction of the digits' size.
THIN_SPACE_EM = _amount("thin-space")
