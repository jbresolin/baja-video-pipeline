"""Small layouts and data for the layout engine's tests.

Test support, not a test. Every engine test needs the same few things: a
theme with the two fonts the repository ships (Bebas Neue and Roboto
Condensed, in the worker's theme folder), a layout around the elements
the test is about, and a data document that reads like a real clip's
(team 42, "Baja Serra Azul": the team and school are invented).

    arrange_sample([{"type": "text", ...}])   →   the Arrangement

so a test states only the elements it is about.
"""

import copy
from pathlib import Path

from shared.layout_engine.arrange import Arrangement
from shared.layout_engine.assets import FolderAssets, asset_reference
from shared.layout_engine.engine import arrange_overlay
from shared.layout_engine.model_document import Layout, read_layout, read_theme
from shared.layout_engine.theme import Theme

REPO_ROOT = Path(__file__).resolve().parents[3]
# The fonts the worker ships; the engine finds them here by content hash.
FONTS_FOLDER = REPO_ROOT / "worker" / "src" / "worker" / "overlay_theme"
DISPLAY_FONT = FONTS_FOLDER / "BebasNeue-Regular.ttf"
UNITS_FONT = FONTS_FOLDER / "RobotoCondensed-Medium.ttf"
ASSETS = FolderAssets(FONTS_FOLDER)

SAMPLE_THEME = {
    "name": "sample",
    "version": 1,
    "fonts": {
        "display": {
            "asset": asset_reference(DISPLAY_FONT),
            "name": DISPLAY_FONT.name,
            "licence": "SIL Open Font License 1.1",
        },
        "units": {
            "asset": asset_reference(UNITS_FONT),
            "name": UNITS_FONT.name,
            "licence": "SIL Open Font License 1.1",
        },
    },
    "tokens": {
        "text": "#ffffff",
        "panel": "rgb(20 25 48 / 0.84)",
        "size-name": "44px",
        "ratio": 0.5,
    },
}

# Car 42 of an invented team, on its third Enduro passagem, with a result,
# a clock (official time 66,0 s from the largada at 2 s) and a speed.
SAMPLE_DATA = {
    "video": {"general": False, "lower_third": True},
    "team": {"number": 42, "name": "Baja Serra Azul", "school_short": "UFSA"},
    "prova": {"name": "Enduro"},
    "passagem": {"number": 3, "show": True},
    "result": {
        "text": "66 s · 4 cones → 86 s",
        "parts": [
            {"kind": "value", "number": "66", "unit": "s"},
            {"kind": "separator"},
            {"kind": "text", "text": "4 cones"},
            {"kind": "arrow"},
            {"kind": "value", "number": "86", "unit": "s"},
        ],
    },
    "clock": {"official_units": 660, "decimals": 1, "unit": "s"},
    "speed": {"text": "37,2", "unit": "km/h"},
    "marks": {"largada": 2.0, "speed": 6.0},
}


def sample_theme(**tokens) -> Theme:
    """The sample theme, with extra or replaced tokens."""
    document = copy.deepcopy(SAMPLE_THEME)
    document["tokens"].update(tokens)
    return read_theme(document)


def sample_layout_document(elements: list[dict], **changes) -> dict:
    """A whole layout document around `elements`, as JSON-like dictionaries."""
    document = {
        "name": "sample",
        "version": 1,
        "engine": 1,
        "theme": "sample",
        "canvas": {"width": 1920, "height": 1080},
        "safe_areas": {
            "title-safe": {"left": "96px", "right": "96px", "top": "54px", "bottom": "140px"}
        },
        "elements": elements,
    }
    document.update(changes)
    return document


def read_sample(elements: list[dict], **changes) -> Layout:
    """The checked layout around `elements` (raises as read_layout does when it is wrong)."""
    return read_layout(sample_layout_document(elements, **changes), sample_theme())


def arrange_sample(
    elements: list[dict],
    data: dict | None = None,
    *,
    frame: tuple[int, int] = (1920, 1080),
    cut: tuple[float, float] = (0.0, 10.0),
    **changes,
) -> Arrangement:
    """The arrangement of a sample layout around `elements` for `data` (SAMPLE_DATA if None)."""
    layout = read_sample(elements, **changes)
    return arrange_overlay(
        layout,
        sample_theme(),
        ASSETS,
        SAMPLE_DATA if data is None else data,
        frame_width=frame[0],
        frame_height=frame[1],
        cut_in_s=cut[0],
        cut_out_s=cut[1],
    )


def text_element(text, **fields) -> dict:
    """A one-run text element in the display font at 40 px, white; `fields` change it."""
    element = {
        "type": "text",
        "font": "display",
        "font_size": "40px",
        "color": "#ffffff",
        "runs": [{"text": text}],
    }
    element.update(fields)
    return element


def box_element(children: list[dict], **fields) -> dict:
    """A slate box around `children`; `fields` change it."""
    element = {"type": "box", "background": "#141930", "children": children}
    element.update(fields)
    return element
