"""The look this worker draws clips in: the vendored layout and theme, through the engine.

The clip overlay is drawn by the layout engine (shared.layout_engine)
from a layout file and its theme. Until layouts come from the VPS
(LIVESTACK-81), this worker carries one of each in worker/overlay_theme/:

    ardosia-v1.layout.json   what is drawn, where, when
    ardosia.theme.json       its colours, sizes and fonts (tokens)

and the fonts they name, found by content hash in that same folder
(shared.layout_engine.assets). Both are read and checked once.

LOOK_VERSION is the SHA-256 of the two files together: which look this
worker draws. It is reported with every clip's render inputs, so a clip
drawn before a change of layout or theme can be told from one drawn after.
"""

import hashlib
import json
from functools import lru_cache
from importlib import resources
from pathlib import Path

from shared.framing import OUTPUT_HEIGHT
from shared.layout_engine.arrange import Arrangement
from shared.layout_engine.assets import FolderAssets
from shared.layout_engine.engine import arrange_overlay, render_overlay
from shared.layout_engine.model_document import Layout, read_layout, read_theme
from shared.layout_engine.rendered import RenderedOverlay
from shared.layout_engine.theme import Theme
from worker.overlay_data import OverlayText, overlay_data

THEME_PACKAGE = "worker.overlay_theme"
LAYOUT_FILE = "ardosia-v1.layout.json"
THEME_FILE = "ardosia.theme.json"


def theme_folder() -> Path:
    """The folder of the vendored layout, theme and fonts."""
    return Path(str(resources.files(THEME_PACKAGE)))


@lru_cache(maxsize=1)
def vendored_look() -> tuple[Layout, Theme, FolderAssets]:
    """The vendored layout with its theme, checked, and the store its fonts come from."""
    folder = theme_folder()
    theme = read_theme(json.loads((folder / THEME_FILE).read_text(encoding="utf-8")))
    layout = read_layout(json.loads((folder / LAYOUT_FILE).read_text(encoding="utf-8")), theme)
    return layout, theme, FolderAssets(folder)


def vendored_look_version() -> str:
    """SHA-256 of the layout file followed by the theme file: which look this worker draws."""
    folder = theme_folder()
    both = (folder / LAYOUT_FILE).read_bytes() + (folder / THEME_FILE).read_bytes()
    return hashlib.sha256(both).hexdigest()


LOOK_VERSION = vendored_look_version()


def arrange_clip_overlay(
    text: OverlayText,
    *,
    cut_in_s: float,
    cut_out_s: float,
    frame_width: int,
    frame_height: int = OUTPUT_HEIGHT,
) -> Arrangement:
    """What the overlay of one clip draws, where and when, in the vendored look."""
    layout, theme, assets = vendored_look()
    return arrange_overlay(
        layout,
        theme,
        assets,
        overlay_data(text),
        frame_width=frame_width,
        frame_height=frame_height,
        cut_in_s=cut_in_s,
        cut_out_s=cut_out_s,
    )


def render_clip_overlay(
    text: OverlayText,
    *,
    cut_in_s: float,
    cut_out_s: float,
    frame_width: int,
    directory: Path,
    stem: str,
) -> RenderedOverlay:
    """Draw one clip's overlay and save its layers as `<stem>.<name>.png` for ffmpeg."""
    arrangement = arrange_clip_overlay(
        text, cut_in_s=cut_in_s, cut_out_s=cut_out_s, frame_width=frame_width
    )
    return render_overlay(arrangement, directory, stem)
