"""The clip overlay's parts, as the worker's overlay tests look at them.

Test support, not a test. The layout engine arranges an overlay as a
tree of placed elements (shared.layout_engine.arrange) and draws it as
layers. The tests ask simpler questions: "where is the clock pill?",
"what are the result line's runs?", "what is in the still picture?".
This module answers them from the engine's own output, in the worker's
vendored look (worker.overlay_look), so each test stays about one fact.

Element ids used here are the first layout's: "clock" (the pill),
"clock-digits", "clock-unit", "result", "result-line", "speed",
"speed-value", "name-pill", "name".
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image

from shared.layout_engine.arrange import Arrangement
from shared.layout_engine.engine import arrange_overlay, draw_overlay
from shared.layout_engine.fonts import load_font
from shared.layout_engine.layers import Layer
from shared.layout_engine.lengths import parse_length
from shared.layout_engine.model_document import read_layout, read_theme
from shared.layout_engine.nodes import Node
from shared.layout_engine.place import clock_text_right
from shared.layout_engine.text_fit import pixels_of, run_width, truncate_runs
from shared.layout_engine.text_runs import Run
from tests.worker import overlay_theme_values as theme
from tests.worker.overlay_golden import GOLDEN_CUT_IN_S, GOLDEN_CUT_OUT_S, arrange_golden
from worker.overlay_data import OverlayText, overlay_data
from worker.overlay_look import LAYOUT_FILE, THEME_FILE, theme_folder, vendored_look

ELLIPSIS = "…"
ARROW = "→"
# An overlay that says nothing: the base for "this pill alone".
NOTHING = OverlayText(prova=None, car_number=None, team_name=None, passagem=None, show_pass=False)


@dataclass(frozen=True)
class PlacedPicture:
    """A part drawn on a picture of its own, and where its top-left corner goes."""

    image: Image.Image
    position: tuple[int, int]


@dataclass(frozen=True)
class ClockPart:
    """Where the clock pill, its digits and its unit are in the frame."""

    left: float
    top: float
    width: float
    height: float
    font_px: float
    # The digits end here (right-aligned), on this baseline.
    text_right: float
    baseline: int
    # The unit after the digits ("s"), from `unit_left`; "" = none.
    unit_text: str
    unit_left: float
    unit_font_px: float
    # The pill's own picture (no digits): its place and size (even), and the picture.
    region: tuple[int, int, int, int]
    image: Image.Image


@dataclass(frozen=True)
class SpeedPart:
    """Where the speed pill, its number and its unit are in the frame."""

    left: float
    top: float
    width: float
    height: float
    text: str
    text_left: float
    baseline: int
    font_px: float
    unit_text: str
    unit_left: float
    unit_font_px: float
    # The pill's own picture (number and unit) and where it goes.
    picture: PlacedPicture

    @property
    def region(self) -> tuple[int, int, int, int]:
        """The picture's place and size in the frame: (x, y, width, height)."""
        return (*self.picture.position, *self.picture.image.size)


@dataclass(frozen=True)
class PillPart:
    """One pill of the lower third: its size, and its text as fitted."""

    width: float
    height: float
    # The fitted runs and the font size they ended at.
    runs: list[Run]
    font_px: float
    # Where the text starts, from the pill's left edge.
    text_left: float


@dataclass(frozen=True)
class OverlayParts:
    """One clip's overlay: the still picture, and the parts laid on later."""

    # On for the whole clip: name, role and (when it has no moment) result pills.
    still: Image.Image
    clock: ClockPart | None
    # The result pill when it is on a picture of its own (shown from a moment).
    result: PlacedPicture | None
    speed: SpeedPart | None
    arrangement: Arrangement


def unit_of(text_node: Node | None) -> tuple[str, float, float]:
    """A unit run's text, where it starts and its font size; ("", 0, 0) without one."""
    if text_node is None:
        return "", 0.0, 0.0
    unit = text_node.fitted.lines[0][-1]
    gap = pixels_of(unit.gap_before, text_node.scale, text_node.fitted.font_px)
    left = text_node.right - run_width(unit, text_node.fitted.font_px, text_node.scale) + gap
    return unit.text, left, text_node.fitted.font_px * unit.size_ratio


def clock_part(arrangement: Arrangement, layers: dict[str, Layer]) -> ClockPart | None:
    pill = arrangement.find("clock")
    if pill is None:
        return None
    digits = arrangement.find("clock-digits")
    unit_text, unit_left, unit_font_px = unit_of(arrangement.find("clock-unit"))
    layer = layers["clock"]
    return ClockPart(
        left=pill.left,
        top=pill.top,
        width=pill.width,
        height=pill.height,
        font_px=digits.font_px,
        text_right=clock_text_right(digits),
        baseline=digits.baselines[0],
        unit_text=unit_text,
        unit_left=unit_left,
        unit_font_px=unit_font_px,
        region=(*layer.position, *layer.image.size),
        image=layer.image,
    )


def speed_part(arrangement: Arrangement, layers: dict[str, Layer]) -> SpeedPart | None:
    pill = arrangement.find("speed")
    if pill is None:
        return None
    value = arrangement.find("speed-value")
    runs = value.fitted.lines[0]
    has_unit = len(runs) > 1
    unit_text, unit_left, unit_font_px = unit_of(value) if has_unit else ("", 0.0, 0.0)
    layer = layers["speed"]
    return SpeedPart(
        left=pill.left,
        top=pill.top,
        width=pill.width,
        height=pill.height,
        text=runs[0].text,
        text_left=value.left,
        baseline=value.baselines[0],
        font_px=value.fitted.font_px,
        unit_text=unit_text,
        unit_left=unit_left,
        unit_font_px=unit_font_px,
        picture=PlacedPicture(layer.image, layer.position),
    )


def lay_out_overlay(
    text: OverlayText, frame_width: int = 1920, frame_height: int = 1080
) -> OverlayParts:
    """The overlay of `text` in the vendored look, as its parts."""
    arrangement = arrange_golden(text, frame_width, frame_height)
    drawn = draw_overlay(arrangement)
    layers = {layer.name: layer for layer in drawn}
    still = Image.new("RGBA", (frame_width, frame_height), (0, 0, 0, 0))
    for layer in drawn:
        if layer.full_frame:
            still.alpha_composite(layer.image)
    result = layers.get("result")
    result_alone = None
    if result is not None and not result.full_frame:
        result_alone = PlacedPicture(result.image, result.position)
    return OverlayParts(
        still=still,
        clock=clock_part(arrangement, layers),
        result=result_alone,
        speed=speed_part(arrangement, layers),
        arrangement=arrangement,
    )


def render_overlay_png(
    destination: Path, text: OverlayText, frame_width: int, frame_height: int = 1080
) -> Path:
    """Save the still picture of `text`'s overlay (what is on for the whole clip) as a PNG."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    lay_out_overlay(text, frame_width, frame_height).still.save(destination, format="PNG")
    return destination


# --- The pills' text ---


def arrange_with_max_width(text: OverlayText, max_width: float, layout_document=None):
    """The overlay arranged with another --lower-third-max-width (the pills' widest)."""
    folder = theme_folder()
    theme_document = json.loads((folder / THEME_FILE).read_text(encoding="utf-8"))
    theme_document["tokens"]["lower-third-max-width"] = f"{max_width}px"
    if layout_document is None:
        layout_document = json.loads((folder / LAYOUT_FILE).read_text(encoding="utf-8"))
    narrower_theme = read_theme(theme_document)
    layout = read_layout(layout_document, narrower_theme)
    _, _, assets = vendored_look()
    return arrange_overlay(
        layout,
        narrower_theme,
        assets,
        overlay_data(text),
        frame_width=20_000,
        frame_height=1080,
        cut_in_s=GOLDEN_CUT_IN_S,
        cut_out_s=GOLDEN_CUT_OUT_S,
    )


def pill_part(arrangement: Arrangement, pill_id: str, text_id: str) -> PillPart:
    pill, text = arrangement.find(pill_id), arrangement.find(text_id)
    return PillPart(
        width=pill.width,
        height=pill.height,
        runs=text.fitted.lines[0],
        font_px=text.fitted.font_px,
        text_left=text.left - pill.left,
    )


def result_pill(line: str, max_width: float = theme.MAX_PILL_WIDTH_PX) -> PillPart:
    """The result pill for `line`, fitted into `max_width` pixels."""
    arrangement = arrange_with_max_width(replace(NOTHING, pass_result=line), max_width)
    return pill_part(arrangement, "result", "result-line")


def name_pill(car_number: int, team_name: str, max_width: float) -> PillPart:
    """The name pill for a car and its team, fitted into `max_width` pixels."""
    text = replace(NOTHING, car_number=car_number, team_name=team_name)
    return pill_part(arrange_with_max_width(text, max_width), "name-pill", "name")


def result_runs(line: str) -> list[Run]:
    """The result line's runs as the layout makes them, before any fitting."""
    arrangement = arrange_with_max_width(replace(NOTHING, pass_result=line), 1_000_000)
    node = arrangement.find("result-line")
    return [] if node is None else node.runs


def render_result_alone(line: str) -> Image.Image:
    """A 1920×1080 overlay with only the result pill for `line`."""
    return lay_out_overlay(replace(NOTHING, pass_result=line)).still


def render_result_with_the_arrow_as_a_letter(line: str) -> Image.Image:
    """The same, from a layout whose "→" is an ordinary letter instead of the arrow shape."""
    document = json.loads((theme_folder() / LAYOUT_FILE).read_text(encoding="utf-8"))
    result_box = next(element for element in document["elements"] if element["id"] == "result")
    for run in result_box["children"][0]["runs"][0]["runs"]:
        if "arrow" in run:
            del run["arrow"]
            run["text"] = ARROW
    text = replace(NOTHING, pass_result=line)
    arrangement = arrange_with_max_width(text, theme.MAX_PILL_WIDTH_PX, document)
    canvas = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    for layer in draw_overlay(arrangement):
        canvas.alpha_composite(layer.image.crop((0, 0, 1920, 1080)))
    return canvas


def runs_of(text: OverlayText, text_id: str) -> list[Run]:
    """The runs of one text of `text`'s overlay ("name", "role"), fitted; [] when hidden."""
    node = arrange_golden(text).find(text_id)
    return [] if node is None else node.fitted.lines[0]


# --- Questions about one run ---


def shown_text(run: Run) -> str:
    """What the run reads as: its letters, or "→" for the arrow shape."""
    return ARROW if run.arrow is not None else run.text


def is_muted(run: Run) -> bool:
    return run.colour == theme.MUTED_TEXT_COLOUR


def is_arrow(run: Run) -> bool:
    return run.arrow is not None


def in_unit_font(run: Run) -> bool:
    """Whether the run is drawn in the units' font (Roboto Condensed)."""
    return str(run.font_path) == theme.unit_font_path()


def tracking_em(run: Run) -> float:
    """The run's letter spacing as a fraction of its font size."""
    return parse_length(run.letter_spacing).amount


def cut_to_fit(runs: list[Run], font_px: float, room: float) -> list[Run]:
    """The runs cut with an ellipsis to fit `room` pixels (the engine's own cutting)."""
    lone = Run(**{**runs[0].__dict__, "text": ""})
    return truncate_runs(runs, font_px, room, 1.0, ELLIPSIS, lone)


def arrow_width(font_px: float) -> float:
    """How wide the result line's arrow is at this font size."""
    arrow = next(run for run in result_runs("1 → 2") if run.arrow is not None)
    return arrow.arrow.length_em * font_px


# --- Fonts and the clock's sizes ---


def font(size_px: float):
    """The overlay's main font (Bebas Neue) at `size_px`."""
    return load_font(Path(theme.font_path()), size_px)


def unit_font(size_px: float):
    """The units' font (Roboto Condensed Medium) at `size_px`."""
    return load_font(Path(theme.unit_font_path()), size_px)


def advance(character: str, font_px: float) -> float:
    """A character's width plus the row tracking after it: one slot of the clock's digits."""
    return font(font_px).getlength(character) + theme.RESULT_TRACKING_EM * font_px
