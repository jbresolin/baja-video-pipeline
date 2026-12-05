"""The engine's front door: versions, assets and the data document.

What this module is for: shared.layout_engine.engine takes a checked
layout, its theme, an asset store and a data document, and gives the
overlay of one clip. Before it draws anything it makes sure it *can*:
the layout must need an engine version this code runs
(shared.layout_engine.versions), the data document must be the kind the
layout expects (shared.layout_engine.data_document), and the fonts must
be in the store, found by content hash (shared.layout_engine.assets).

What these tests prove:
  * a layout for a newer engine is refused when it is read and when it
    is rendered, with both versions in the message; this engine's
    versions are the ones a worker declares;
  * the data document: unknown fields are ignored (new fields are
    additive), a wrong kind of value is refused, a document older than
    the layout needs is refused, and marks may have any name;
  * assets are found by the hash of their bytes, whatever the file is
    called, and a missing one is an error;
  * render_overlay writes one PNG per layer, named after the layer.

What they do not cover: what is drawn (the other files of this folder).
"""

import shutil

import pytest

from shared.layout_engine.assets import FolderAssets, asset_reference
from shared.layout_engine.data_document import DATA_VERSION, OverlayData, known_field
from shared.layout_engine.engine import arrange_overlay, render_overlay
from shared.layout_engine.errors import EngineVersionError, LayoutDataError, MissingAssetError
from shared.layout_engine.model_document import Layout
from shared.layout_engine.versions import ENGINE_VERSION, SUPPORTED_ENGINE_VERSIONS
from tests.shared.layout_engine.samples import (
    ASSETS,
    DISPLAY_FONT,
    SAMPLE_DATA,
    arrange_sample,
    read_sample,
    sample_layout_document,
    sample_theme,
    text_element,
)

A_TEXT = [text_element({"bind": "team.name"}, id="name")]


# --- Engine versions ---


def test_this_engine_runs_the_version_it_is():
    # Arrange and act: nothing to do: these are the constants a worker declares.

    # Assert: the current version is among the ones this code draws.
    assert ENGINE_VERSION in SUPPORTED_ENGINE_VERSIONS, "an engine draws its own version"
    assert SUPPORTED_ENGINE_VERSIONS == (1,), "the first engine draws version 1 only"


def test_a_layout_for_a_newer_engine_is_refused_when_it_is_read():
    # Arrange: a layout that says it needs engine version 2.
    # Act and assert: reading it fails, naming what it needs and what this engine runs.
    with pytest.raises(EngineVersionError) as refused:
        read_sample(A_TEXT, engine=2)
    message = str(refused.value)
    assert "needs engine version 2" in message and "runs: 1" in message, message


def test_a_layout_for_a_newer_engine_is_refused_when_it_is_rendered():
    # Arrange: a layout object that claims version 2 without having been
    # read through read_layout (as one cached from a newer orchestrator could be).
    newer = Layout.model_validate(sample_layout_document(A_TEXT, engine=2))

    # Act and assert: the engine refuses to draw it rather than draw it wrongly.
    with pytest.raises(EngineVersionError):
        arrange_overlay(
            newer, sample_theme(), ASSETS, SAMPLE_DATA,
            frame_width=1920, frame_height=1080, cut_in_s=0.0, cut_out_s=10.0,
        )  # fmt: skip


# --- The data document ---


def test_a_field_this_engine_does_not_know_is_ignored():
    # Arrange: the sample data plus fields a newer orchestrator might add.
    newer_data = {**SAMPLE_DATA, "weather": {"rain": True}}
    newer_data["team"] = {**SAMPLE_DATA["team"], "city": "Campinas"}

    # Act: arrange the layout with it.
    node = arrange_sample(A_TEXT, newer_data).find("name")

    # Assert: drawn as usual: new fields are additive.
    assert node.fitted.lines[0][0].text == "Baja Serra Azul", "the known fields still work"


def test_a_value_of_the_wrong_kind_is_refused():
    # Arrange: a clock whose official time is words.
    bad_data = {**SAMPLE_DATA, "clock": {"official_units": "sixty-six", "decimals": 1}}

    # Act and assert: the data document is refused before anything is drawn.
    with pytest.raises(LayoutDataError) as refused:
        arrange_sample(A_TEXT, bad_data)
    assert "clock.official_units" in str(refused.value), "the message names the field"


def test_a_document_older_than_the_layout_needs_is_refused():
    # Arrange: a layout that needs data version 2 (fields this document cannot have).
    layout = read_sample(A_TEXT, data_version=DATA_VERSION + 1)

    # Act and assert: version 1 data is not enough for it.
    with pytest.raises(LayoutDataError) as refused:
        arrange_overlay(
            layout, sample_theme(), ASSETS, SAMPLE_DATA,
            frame_width=1920, frame_height=1080, cut_in_s=0.0, cut_out_s=10.0,
        )  # fmt: skip
    assert "needs data version 2" in str(refused.value)


def test_a_data_document_can_be_given_as_a_model_or_as_plain_json():
    # Arrange: the same data as a checked model.
    as_model = OverlayData.model_validate(SAMPLE_DATA)

    # Act: arrange with each.
    from_model = arrange_sample(A_TEXT, as_model).find("name")
    from_json = arrange_sample(A_TEXT, SAMPLE_DATA).find("name")

    # Assert: the same result.
    assert from_model.width == from_json.width


# Each row: a field path, whether the data document has it, and why the row exists.
FIELD_ROWS = [
    pytest.param("team.name", True, id="a-field"),
    pytest.param("video.lower_third", True, id="a-flag"),
    # The logos arrive as data and are shown only when present.
    pytest.param("event.logo", True, id="event-logo"),
    pytest.param("team.logo", True, id="team-logo"),
    # Marks have names, and the engine assumes none of them.
    pytest.param("marks.largada", True, id="todays-mark"),
    pytest.param("marks.bandeirada", True, id="any-future-mark"),
    # A typo.
    pytest.param("team.nmae", False, id="typo"),
    # A field of something that has no fields.
    pytest.param("team.name.first", False, id="past-a-leaf"),
    # "marks" itself is not a value.
    pytest.param("marks", False, id="marks-alone"),
]


@pytest.mark.parametrize(("path", "expected"), FIELD_ROWS)
def test_the_layout_check_knows_which_fields_the_data_has(path, expected):
    # Arrange: the path a binding or condition would name (in the parametrize row).

    # Act: ask whether the data document has it.
    known = known_field(path)

    # Assert: the row's answer.
    assert known is expected, path


# --- Assets ---


def test_an_asset_is_found_by_the_hash_of_its_bytes_whatever_its_name(tmp_path):
    # Arrange: a folder with the display font saved under another name.
    renamed = tmp_path / "some-font.bin"
    shutil.copyfile(DISPLAY_FONT, renamed)
    store = FolderAssets(tmp_path)

    # Act: ask for the font by the reference the theme uses.
    found = store.path_of(asset_reference(DISPLAY_FONT))

    # Assert: the renamed file: the same bytes are the same asset.
    assert found == renamed, "the name does not matter, the content does"
    assert asset_reference(renamed).startswith("sha256:") and len(asset_reference(renamed)) == 71


def test_a_font_that_is_not_in_the_store_stops_the_render(tmp_path):
    # Arrange: an empty asset folder.
    empty_store = FolderAssets(tmp_path)

    # Act and assert: the theme's font cannot be found, and the error says so.
    with pytest.raises(MissingAssetError):
        arrange_overlay(
            read_sample(A_TEXT), sample_theme(), empty_store, SAMPLE_DATA,
            frame_width=1920, frame_height=1080, cut_in_s=0.0, cut_out_s=10.0,
        )  # fmt: skip


# --- Saving the layers ---


def test_render_overlay_writes_one_png_per_layer_named_after_it(tmp_path):
    # Arrange: a name on for the whole clip and a badge on from the speed mark.
    elements = [
        text_element({"bind": "team.name"}, id="name"),
        {**text_element("ao vivo", id="badge"), "windows": [{"start": "marks.speed"}]},
    ]
    arrangement = arrange_sample(elements)

    # Act: render it for job "job-42".
    overlay = render_overlay(arrangement, tmp_path / "tmp", "job-42")

    # Assert: two files, named after each layer's first element, in drawing order.
    assert [layer.png.name for layer in overlay.layers] == ["job-42.name.png", "job-42.badge.png"]
    assert all(path.exists() for path in overlay.files()), "the files are on disk for ffmpeg"
    assert overlay.layers[0].full_frame and not overlay.layers[1].full_frame
    assert overlay.frame_size == (1920, 1080) and overlay.clip.cut_out_us == 10_000_000
