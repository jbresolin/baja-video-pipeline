"""The files of the worker's vendored look: layout, theme, fonts and their origin.

What this module is for: the worker draws clips from the files in
worker/src/worker/overlay_theme/: a layout (what is drawn where and
when), a theme (its colours, sizes and fonts) and the font files the
theme names by content hash. The installer bundles that folder as data.

What these tests prove:
  * the layout and the theme are valid and belong together (the same
    check a saved layout will get on the VPS);
  * every font the theme names is in the folder, found by its hash, with
    its licence beside it;
  * the files copied from BajaOvrLay still match the hashes ORIGIN.md
    recorded (nobody edited them by hand);
  * the look's version changes when the layout or the theme changes.

What they do not cover: what the layout draws (the golden images do
that: test_first_layout_goldens.py).
"""

import hashlib
import json
import re
from importlib import resources

from shared.layout_engine.assets import asset_reference
from worker import overlay_look
from worker.overlay_look import LAYOUT_FILE, THEME_FILE, theme_folder, vendored_look


def test_the_vendored_layout_and_theme_are_valid_and_belong_together():
    # Arrange and act: read both files the way the worker does at start-up
    # (this raises if either is not valid).
    layout, theme, _assets = vendored_look()

    # Assert: the layout names this theme and needs engine version 1.
    assert layout.theme == theme.name == "ardosia", "the layout must use the vendored theme"
    assert layout.engine == 1, "the first layout needs engine version 1"
    assert (layout.canvas.width, layout.canvas.height) == (1920, 1080), "designed for full HD"


def test_every_font_of_the_theme_is_in_the_folder_under_its_hash():
    # Arrange: the theme and the store that finds files by content hash.
    _layout, theme, assets = vendored_look()

    # Act: ask the store for each font the theme names.
    found = {name: assets.path_of(font.asset) for name, font in theme.fonts.items()}

    # Assert: each is the file the theme says, and its hash is really its content's.
    for name, path in found.items():
        assert path.name == theme.fonts[name].name, f"font {name!r} must be {path.name}"
        assert asset_reference(path) == theme.fonts[name].asset, "the hash names the file's bytes"
    assert set(found) == {"display", "units"}, "Bebas Neue for text, Roboto Condensed for units"


def test_each_font_ships_with_its_licence():
    # Arrange: the folder the installer bundles.
    folder = theme_folder()

    # Act: read the two licence files.
    bebas = (folder / "BebasNeue-LICENSE.txt").read_text(encoding="utf-8")
    roboto = (folder / "RobotoCondensed-LICENSE.txt").read_text(encoding="utf-8")

    # Assert: both are the SIL Open Font License, as the theme says.
    assert "SIL Open Font License" in bebas, "Bebas Neue travels with its licence"
    assert "SIL OPEN FONT LICENSE" in roboto, "Roboto Condensed travels with its licence"


def test_vendored_files_match_the_hashes_recorded_in_origin_md():
    # Arrange: ORIGIN.md says where each file copied from BajaOvrLay came
    # from and its SHA-256.
    theme = resources.files("worker.overlay_theme")
    origin = theme.joinpath("ORIGIN.md").read_text(encoding="utf-8")

    # Act: read the table's rows (file name, hash of the vendored file).
    rows = re.findall(r"\| `([^`]+)` \| `[^`]+` \| `[0-9a-f]{64}` \| `([0-9a-f]{64})` \|", origin)

    # Assert: the three files are listed and none was edited by hand.
    assert {name for name, _ in rows} == {
        "tokens.css",
        "BebasNeue-Regular.ttf",
        "BebasNeue-LICENSE.txt",
    }, "ORIGIN.md lists the files copied from BajaOvrLay"
    for name, recorded in rows:
        actual = hashlib.sha256(theme.joinpath(name).read_bytes()).hexdigest()
        assert actual == recorded, f"{name} was changed without the refresh tool"
    assert "97d5673" in origin, "the reference commit of the brief"


def test_the_look_version_is_the_hash_of_the_layout_and_the_theme():
    # Arrange: the two files' bytes, layout first.
    folder = theme_folder()
    both = (folder / LAYOUT_FILE).read_bytes() + (folder / THEME_FILE).read_bytes()

    # Act: what the worker reports as its look.
    version = overlay_look.LOOK_VERSION

    # Assert: the SHA-256 of both together, so a change to either changes it.
    assert version == hashlib.sha256(both).hexdigest(), "the look is the layout and the theme"
    assert json.loads((folder / LAYOUT_FILE).read_text(encoding="utf-8"))["version"] == 1
