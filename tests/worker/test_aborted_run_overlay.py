"""The overlay of a run not completed: the clip's timeline, drawn by the layout (LIVESTACK-91).

What this module is for: a run that was abandoned has no official time.
The orchestrator sends the worker the abort text and its mark
(ProcessTask.pass_abort) and, for a prova with a clock, a clock that
stops at that mark. The worker turns the task into the layout engine's
data document (worker/overlay_data.py: `abort.text`, `abort.place` and
the `abort` mark), and the vendored layout
(worker/overlay_theme/ardosia-v1.layout.json) does the rest; no drawing
code was written for it:

* the clock box is on from the largada **until** the abort mark;
* from the mark to the end of the clip, the box "abort-in-clock-place"
  shows the text in the clock's place and style; without a clock, the
  box "abort-in-result-place" shows it in the result line's place;
* the text is drawn exactly as sent: never re-cased by the layout.

What these tests prove:

* the data document says where the text goes, carries the mark, and
  never carries a result line for such a run;
* frame by frame (Pillow, as the golden tests draw): before the largada
  nothing, then the running clock, and from the mark the text; the
  frames at the mark are the approved golden images, pixel for pixel;
* the clip without a clock: the text in the result line's place from the
  mark, nothing there before it;
* the layers ffmpeg gets: the clock's window ends at the mark, the
  text's starts there;
* a clip that is **not** an abandoned run gets the very same pictures
  and ffmpeg steps as with the layout before this change.

What they do not cover: a real ffmpeg render (test_aborted_run_real_ffmpeg.py),
and the task's fields, the report and the render feature
(test_aborted_run_worker.py).
"""

import copy
import json
from dataclasses import replace

import pytest
from PIL import Image

from shared.layout_engine.engine import arrange_overlay, render_overlay
from shared.layout_engine.ffmpeg_graph import overlay_filter_steps
from shared.layout_engine.model_document import read_layout
from shared.models import RenderAbort
from shared.pass_clock import microseconds
from tests.worker.overlay_golden import (
    ABORT_CLOCK,
    ABORT_GOLDEN_CASES,
    ABORT_MARK_S,
    CLOCK_TEXT,
    GOLDEN_CUT_IN_S,
    GOLDEN_CUT_OUT_S,
    frame_at,
    render_abort_frame,
)
from tests.worker.test_first_layout_goldens import differing_pixels
from worker.overlay_data import overlay_data
from worker.overlay_look import LAYOUT_FILE, arrange_clip_overlay, theme_folder, vendored_look

CLOCK_CASE_TEXT, CLOCK_CASE_GOLDEN = ABORT_GOLDEN_CASES["in-clock-place"]
RESULT_CASE_TEXT, RESULT_CASE_GOLDEN = ABORT_GOLDEN_CASES["in-result-place"]
# One frame at 30 fps, in seconds: "the frame just before the mark".
ONE_FRAME_S = 1 / 30


def layer_ids(text, moment_s: float) -> set[str]:
    """The ids of the top-level elements that are on at `moment_s` (raw seconds)."""
    arrangement = arrange_clip_overlay(
        text, cut_in_s=GOLDEN_CUT_IN_S, cut_out_s=GOLDEN_CUT_OUT_S, frame_width=1920
    )
    moment_us = microseconds(moment_s)
    on = set()
    for placed in arrangement.elements:
        for window in placed.windows:
            starts = window.start_us is None or window.start_us <= moment_us
            ends = window.end_us is not None and moment_us >= window.end_us
            if starts and not ends:
                on.add(placed.node.element.id)
    return on


# --- The data document ---


def test_with_a_clock_the_text_goes_in_the_clocks_place():
    # Arrange: car 26's abandoned run, with its clock stopped at the mark.
    text = CLOCK_CASE_TEXT

    # Act: build the data document, as the worker does for the engine.
    data = overlay_data(text)

    # Assert: the text, its place and its mark.
    assert data.abort is not None, "the document carries the abort text"
    assert data.abort.text == "NÃO CONCLUIU", "exactly as sent"
    assert data.abort.place == "clock", "a clip with a clock shows it in the clock's place"
    assert data.marks["abort"] == ABORT_MARK_S, "from the abort mark, in raw seconds"
    assert data.marks["largada"] == ABORT_CLOCK.largada_s, "the clock still starts at the largada"


def test_without_a_clock_the_text_goes_in_the_result_lines_place():
    # Arrange: car 14's abandoned Suspensão 1 attempt (no clock).
    text = RESULT_CASE_TEXT

    # Act: build the data document.
    data = overlay_data(text)

    # Assert: the result line's place, the text kept in lowercase as sent.
    assert data.abort.place == "result_line", "no clock to take the place of"
    assert data.abort.text == "Não concluiu", "the worker never re-cases the text"
    assert data.clock is None, "and there is no clock"


def test_a_result_line_sent_by_mistake_is_never_drawn_for_an_abandoned_run():
    # Arrange: the abandoned run with a result line too (the orchestrator
    # never sends both, but a worker must not draw both).
    text = replace(RESULT_CASE_TEXT, pass_result="Passou · 1 cone")

    # Act: build the data document.
    data = overlay_data(text)

    # Assert: only the abort text.
    assert data.result is None, "an abandoned run has no outcome to show"
    assert data.abort is not None, "the abort text is what is drawn"


# --- The timeline, with a clock ---


# Each row: a moment of the raw video, what is on then, and why the row exists.
CLOCK_TIMELINE = [
    # Before the largada: neither the clock nor the text.
    pytest.param(10.0, set(), id="before-the-largada"),
    # Running: the clock alone.
    pytest.param(30.0, {"clock"}, id="running"),
    # The last frame before the mark: still the clock.
    pytest.param(ABORT_MARK_S - ONE_FRAME_S, {"clock"}, id="a-frame-before-the-mark"),
    # On the mark: the text, and no clock under it.
    pytest.param(ABORT_MARK_S, {"abort-in-clock-place"}, id="on-the-mark"),
    # To the end of the clip.
    pytest.param(500.0, {"abort-in-clock-place"}, id="to-the-end"),
]


@pytest.mark.parametrize(("moment_s", "expected"), CLOCK_TIMELINE)
def test_the_clock_runs_until_the_mark_and_the_text_takes_its_place(moment_s, expected):
    # Arrange: car 26's abandoned run (largada 12.345 s, mark 40 s).
    text = CLOCK_CASE_TEXT

    # Act: which of the corner's elements are on at that moment.
    on = layer_ids(text, moment_s) & {"clock", "abort-in-clock-place"}

    # Assert: as the row says.
    assert on == expected, f"at {moment_s} s the corner must show {expected or 'nothing'}"


def test_the_frame_at_the_mark_is_the_golden_image():
    # Arrange: the approved picture of the clock's place at the mark.
    golden = Image.open(CLOCK_CASE_GOLDEN)

    # Act: the engine's frame at the abort mark.
    drawn = render_abort_frame(CLOCK_CASE_TEXT)

    # Assert: not one differing pixel.
    assert differing_pixels(drawn, golden) == 0, "the text in the clock's place, as approved"


def test_the_frame_before_the_mark_shows_the_running_clock_and_no_text():
    # Arrange: the same clip, and the same clip as a run like any other
    # stopped at the same count (what the clock alone looks like).
    plain_clock = replace(CLOCK_CASE_TEXT, abort=None)
    moment_us = microseconds(ABORT_MARK_S - ONE_FRAME_S)

    # Act: both frames, one frame before the mark.
    aborted = frame_at(CLOCK_CASE_TEXT, moment_us)
    clock_alone = frame_at(plain_clock, moment_us)

    # Assert: the same picture: the clock, and no trace of the text yet.
    assert differing_pixels(aborted, clock_alone) == 0, "before the mark only the clock shows"


# --- The timeline, without a clock ---


def test_without_a_clock_the_text_appears_on_the_mark_in_the_result_lines_place():
    # Arrange: car 14's abandoned attempt; the same clip without the abort,
    # which is only its lower third.
    lower_third_only = replace(RESULT_CASE_TEXT, abort=None)

    # Act: the frame one frame before the mark, and the frame at the mark.
    before = frame_at(RESULT_CASE_TEXT, microseconds(ABORT_MARK_S - ONE_FRAME_S))
    at_the_mark = render_abort_frame(RESULT_CASE_TEXT)

    # Assert: nothing extra before; at the mark, the approved picture.
    plain = frame_at(lower_third_only, microseconds(ABORT_MARK_S))
    assert differing_pixels(before, plain) == 0, "before the mark: the lower third only"
    assert differing_pixels(at_the_mark, Image.open(RESULT_CASE_GOLDEN)) == 0, (
        "at the mark: the text in the result line's place, as approved"
    )


def test_a_long_text_shrinks_to_fit_its_pill():
    # Arrange: the longest text the configuration allows (60 characters).
    text = replace(RESULT_CASE_TEXT, abort=RenderAbort(mark_s=ABORT_MARK_S, text="N" * 60))

    # Act: the frame at the mark.
    drawn = render_abort_frame(text)

    # Assert: drawn, and nothing lands past the lower third's widest pill.
    right_edge = drawn.getchannel("A").getbbox()[2]
    assert right_edge <= 96 + 860, "the pill stays within the lower third's width"


# --- What ffmpeg gets ---


def test_the_clocks_layer_ends_at_the_mark_and_the_texts_starts_there(tmp_path):
    # Arrange: car 26's abandoned run, laid out for the render.
    arrangement = arrange_clip_overlay(
        CLOCK_CASE_TEXT, cut_in_s=GOLDEN_CUT_IN_S, cut_out_s=GOLDEN_CUT_OUT_S, frame_width=1920
    )

    # Act: draw and save its layers, as process.py does.
    overlay = render_overlay(arrangement, tmp_path, "job")

    # Assert: two layers in the corner, one ending and one starting at the mark.
    windows = {layer.png.name: layer.windows for layer in overlay.layers}
    mark_us = microseconds(ABORT_MARK_S)
    assert windows["job.clock.png"][0].end_us == mark_us, "the clock goes at the mark"
    assert windows["job.abort-in-clock-place.png"][0].start_us == mark_us, "the text comes then"
    assert windows["job.abort-in-clock-place.png"][0].end_us is None, "and stays to the end"


def layout_before_this_change():
    """The vendored layout as it was before LIVESTACK-91: no abort boxes, no end on the clock."""
    document = json.loads((theme_folder() / LAYOUT_FILE).read_text(encoding="utf-8"))
    older = copy.deepcopy(document)
    older["elements"] = [
        element for element in older["elements"] if not element["id"].startswith("abort-")
    ]
    clock = next(element for element in older["elements"] if element["id"] == "clock")
    clock["windows"] = [{"start": "marks.largada"}]
    _, theme, _ = vendored_look()
    return read_layout(older, theme)


def test_a_clip_that_is_not_an_abandoned_run_renders_exactly_as_before(tmp_path):
    # Arrange: car 26's ordinary run (clock frozen on 66,0, the result
    # line after it), and the layout as it was before this change.
    layout_now, theme, assets = vendored_look()
    layout_before = layout_before_this_change()

    # Act: lay it out and save its layers with each layout.
    rendered = {}
    for name, layout in (("now", layout_now), ("before", layout_before)):
        arrangement = arrange_overlay(
            layout, theme, assets, overlay_data(CLOCK_TEXT),
            frame_width=1920, frame_height=1080,
            cut_in_s=GOLDEN_CUT_IN_S, cut_out_s=GOLDEN_CUT_OUT_S,
        )  # fmt: skip
        folder = tmp_path / name
        folder.mkdir()
        rendered[name] = render_overlay(arrangement, folder, "job")

    # Assert: the same layers, byte for byte, and the same ffmpeg steps.
    now, before = rendered["now"], rendered["before"]
    assert [layer.png.name for layer in now.layers] == [
        layer.png.name for layer in before.layers
    ], "the same layers"
    for new_layer, old_layer in zip(now.layers, before.layers, strict=True):
        assert new_layer.png.read_bytes() == old_layer.png.read_bytes(), "the same pictures"
        assert new_layer.windows == old_layer.windows, "on at the same moments"
    steps_now = overlay_filter_steps(now, source="0:v", first_input=1)
    steps_before = overlay_filter_steps(before, source="0:v", first_input=1)
    assert [step.replace("/now/", "/") for step in steps_now] == [
        step.replace("/before/", "/") for step in steps_before
    ], "the same ffmpeg steps"
