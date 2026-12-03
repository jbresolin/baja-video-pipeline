"""The script that vendors the units' font, and the files it vendored (LIVESTACK-76).

What this module is for: tools/refresh_unit_font.py copies Roboto
Condensed Medium, the font of the clock's and the speed's units, from the
npm package @fontsource/roboto-condensed into the worker and the review UI:
the WOFF unpacked into a TTF, the licence, and an ORIGIN file with the
SHA-256 of each. It is run by hand when the font is refreshed, so these
tests are what keeps it working between refreshes.

What these tests prove:
  * on a stand-in package (a WOFF made here from the vendored TTF), the
    script writes the TTF with the same glyphs, the licence byte for byte,
    an ORIGIN naming the package version and every file's SHA-256, and the
    review UI's copies;
  * the same WOFF always gives the same TTF bytes (the ORIGIN's hash does
    not change on a rerun);
  * a folder holding another package is refused;
  * the committed files are what the committed ORIGIN says (nobody edited
    the font or the licence by hand), and the review UI has the same bytes.

What they do not cover: downloading the package (done by hand with
`npm pack`, see the script's docstring).
"""

import hashlib
import json

import pytest
from fontTools.ttLib import TTFont

from tools import refresh_unit_font
from tools.refresh_unit_font import (
    FONT_SOURCE,
    FONT_TARGET,
    LICENSE_TARGET,
    ORIGIN_TARGET,
    NotTheFontPackageError,
    refresh,
)

LICENCE_TEXT = "SIL OPEN FONT LICENSE Version 1.1 (stand-in text for the test)\n"


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_stand_in_package(folder, name="@fontsource/roboto-condensed", version="5.3.0"):
    """A folder shaped like the unpacked npm package: package.json, LICENSE, the latin 500 WOFF.

    The WOFF is the vendored TTF packed back into WOFF, so the test needs no download.
    """
    (folder / "files").mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({"name": name, "version": version}))
    (folder / "LICENSE").write_text(LICENCE_TEXT, encoding="utf-8")
    font = TTFont(refresh_unit_font.THEME_FOLDER / FONT_TARGET)
    font.flavor = "woff"
    font.save(folder / FONT_SOURCE)
    return folder


def test_the_script_writes_the_font_the_licence_the_origin_and_the_preview_copies(tmp_path):
    # Arrange: a stand-in package and two empty folders for the worker and the review UI.
    package = make_stand_in_package(tmp_path / "package")
    theme, preview = tmp_path / "worker_theme", tmp_path / "review_ui_theme"

    # Act: vendor the font as the script does.
    refresh(package, theme_folder=theme, preview_folder=preview)

    # Assert: a plain TTF with the same characters, the licence as it came,
    # an ORIGIN with the version and the hashes, and equal copies for the review UI.
    written = TTFont(theme / FONT_TARGET)
    assert written.flavor is None, "the font must be a plain TTF, not a WOFF"
    original = TTFont(refresh_unit_font.THEME_FOLDER / FONT_TARGET)
    assert written.getBestCmap() == original.getBestCmap(), "the same characters must be there"
    assert (theme / LICENSE_TARGET).read_text(encoding="utf-8") == LICENCE_TEXT
    origin = (theme / ORIGIN_TARGET).read_text(encoding="utf-8")
    assert "`@fontsource/roboto-condensed` version `5.3.0`" in origin, "the version is named"
    assert sha256_of(package / FONT_SOURCE) in origin, "the origin records the source's hash"
    assert sha256_of(theme / FONT_TARGET) in origin, "and the vendored file's hash"
    for name in (FONT_TARGET, LICENSE_TARGET):
        assert (preview / name).read_bytes() == (theme / name).read_bytes(), f"{name} copied"


def test_the_same_woff_always_gives_the_same_ttf_bytes(tmp_path):
    # Arrange: one stand-in package, vendored once.
    package = make_stand_in_package(tmp_path / "package")
    refresh(package, theme_folder=tmp_path / "first")

    # Act: vendor it again into another folder.
    refresh(package, theme_folder=tmp_path / "second")

    # Assert: byte for byte the same TTF, so the ORIGIN's hash is stable.
    first = (tmp_path / "first" / FONT_TARGET).read_bytes()
    second = (tmp_path / "second" / FONT_TARGET).read_bytes()
    assert first == second, "converting the same WOFF twice must give the same bytes"


def test_a_folder_with_another_package_is_refused(tmp_path):
    # Arrange: a package folder that holds some other font.
    package = make_stand_in_package(tmp_path / "package", name="@fontsource/roboto")

    # Act and assert: the script stops before writing anything.
    with pytest.raises(NotTheFontPackageError):
        refresh(package, theme_folder=tmp_path / "theme")
    assert not (tmp_path / "theme").exists(), "nothing must be written for the wrong package"


# --- The files in the repository ---


@pytest.mark.parametrize("name", [FONT_TARGET, LICENSE_TARGET])
def test_the_committed_files_are_the_ones_the_origin_records(name):
    # Arrange: the committed ORIGIN and the committed file.
    origin = (refresh_unit_font.THEME_FOLDER / ORIGIN_TARGET).read_text(encoding="utf-8")

    # Act: hash the committed file.
    file_hash = sha256_of(refresh_unit_font.THEME_FOLDER / name)

    # Assert: its row in the ORIGIN carries that hash (it was not edited by hand).
    row = next(line for line in origin.splitlines() if line.startswith(f"| `{name}`"))
    assert row.rstrip().endswith(f"`{file_hash}` |"), f"{name} must be what ORIGIN records"


@pytest.mark.parametrize("name", [FONT_TARGET, LICENSE_TARGET])
def test_the_review_ui_has_byte_for_byte_copies(name):
    # Arrange: the worker's file and the review UI's copy.
    worker_copy = refresh_unit_font.THEME_FOLDER / name
    preview_copy = refresh_unit_font.PREVIEW_FOLDER / name

    # Act: read both.
    worker_bytes, preview_bytes = worker_copy.read_bytes(), preview_copy.read_bytes()

    # Assert: the preview draws the units with the very font the clip uses.
    assert preview_bytes == worker_bytes, f"the review UI's {name} must equal the worker's"
