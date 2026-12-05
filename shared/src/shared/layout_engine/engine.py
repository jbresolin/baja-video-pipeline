"""The layout engine's front door: from a layout and data to the overlay of one clip.

    render video X, with cuts Y, drawing overlays with the data Z, in the layout A

X and Y (the picture and the cut) are the render's business; this engine
takes A (a checked Layout with its Theme, shared.layout_engine.model_document)
and Z (the data document, shared.layout_engine.data_document) and gives:

* arrange_overlay()   what is drawn, where and when (an Arrangement):
                      for tests, and for anything that asks "where is
                      the clock?"
* draw_overlay()      the layers as pictures in memory
* render_overlay()    the layers saved as PNGs, ready for ffmpeg
                      (a RenderedOverlay, shared.layout_engine.rendered)

The cut is needed because windows are moments of the source video:
"from the largada" only means something once the clip's start is known.
"""

from pathlib import Path

from pydantic import ValidationError

from shared.layout_engine.arrange import Arrangement, arrange
from shared.layout_engine.assets import AssetStore
from shared.layout_engine.clock_face import freeze_moment_us
from shared.layout_engine.data_document import DATA_VERSION, OverlayData
from shared.layout_engine.errors import LayoutDataError
from shared.layout_engine.layers import Layer, draw_layers, save_layers
from shared.layout_engine.lengths import LengthContext
from shared.layout_engine.model_document import Layout
from shared.layout_engine.nodes import RenderContext
from shared.layout_engine.rendered import RenderedOverlay
from shared.layout_engine.theme import Theme
from shared.layout_engine.timing import ClipTimes, Moments, open_windows
from shared.layout_engine.versions import check_engine_version
from shared.pass_clock import microseconds


def checked_data(data: OverlayData | dict, layout: Layout) -> dict:
    """The data document as plain dictionaries, checked against what the layout needs."""
    try:
        document = data if isinstance(data, OverlayData) else OverlayData.model_validate(data)
    except ValidationError as error:
        raise LayoutDataError(f"the data document is not valid: {error}") from error
    if document.version < layout.data_version or layout.data_version > DATA_VERSION:
        raise LayoutDataError(
            f"the layout needs data version {layout.data_version}; "
            f"the document is version {document.version}"
        )
    return document.model_dump()


def arrange_overlay(
    layout: Layout,
    theme: Theme,
    assets: AssetStore,
    data: OverlayData | dict,
    *,
    frame_width: int,
    frame_height: int,
    cut_in_s: float,
    cut_out_s: float,
) -> Arrangement:
    """What the overlay of one clip draws, where and when."""
    check_engine_version(layout.engine)
    document = checked_data(data, layout)
    clip = ClipTimes.from_seconds(cut_in_s, cut_out_s)
    marks = {name: microseconds(seconds) for name, seconds in document["marks"].items()}
    moments = Moments(clip, marks)
    variant = layout.variant_for(frame_width, frame_height)
    scale = frame_height / variant.canvas.height
    context = RenderContext(theme, assets, document, scale, moments)
    arrangement = arrange(variant, context, frame_width, frame_height)
    # The clocks that are shown give their moments their names: "clock.freeze".
    for placed in arrangement.elements:
        for node in placed.node.every_node():
            if node.kind == "clock" and node.id:
                moments.clocks[f"{node.id}.start"] = node.face.start_us
                freeze_us = freeze_moment_us(node.face)
                if freeze_us is not None:
                    moments.clocks[f"{node.id}.freeze"] = freeze_us
    for placed in arrangement.elements:
        node = placed.node
        lengths = LengthContext(scale, float(frame_width), float(frame_height), node.font_px)
        placed.windows = open_windows(node.element.windows, moments, lengths)
    return arrangement


def draw_overlay(arrangement: Arrangement) -> list[Layer]:
    """The arrangement's layers as pictures in memory, in drawing order."""
    return draw_layers(arrangement)


def render_overlay(arrangement: Arrangement, directory: Path, stem: str) -> RenderedOverlay:
    """Draw the arrangement's layers and save them as `<stem>.<name>.png` for ffmpeg."""
    frame_size = (arrangement.frame_width, arrangement.frame_height)
    return save_layers(draw_layers(arrangement), arrangement.clip, frame_size, directory, stem)
