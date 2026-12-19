"""A run not completed in a real ffmpeg render, frame by frame (LIVESTACK-91).

What this module is for: for an abandoned run the clip's clock runs from
the largada and, from the reviewer's abort mark to the end of the clip,
the prova's abort text ("NÃO CONCLUIU") takes its place. The layout
engine turns that into two pictures for ffmpeg: the clock's, switched
off at the mark, and the text's, switched on at the mark.

What these tests prove: in a real render, frame by frame, the top-right
corner shows nothing before the largada, the clock (and nothing else)
from the largada, and the text alone (the clock gone from under it) from
the first frame at or after the mark, as shared.pass_clock's rule says;
also when the mark falls between two frames.

How a frame is read (for a beginner): the raw video is one flat grey, so
the corner of each frame can only be one of a few pictures: grey alone,
the clock's pill, the text's pill, or (the bug these tests guard
against) the text's pill over the clock's. ffmpeg draws each of those
the same way the render does, and every frame is matched to the closest.
The clock's digits are not in the references; they are small next to
the pills, so they never change which picture is closest.

What they do not cover: how the text looks (the golden images,
test_aborted_run_overlay.py). Skipped when ffmpeg is not installed (CI
runs them on the workers' ffmpeg 9.0).
"""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from shared.ffmpeg import X264_ENCODER, build_final_render_command
from shared.layout_engine.rendered import RenderedLayer
from shared.models import RenderAbort, RenderClock
from shared.pass_clock import count_at_mark, microseconds, shown_from_mark_at
from tests.worker.test_clock_real_ffmpeg import (
    OVERLAY,
    RAW_COLOUR,
    difference,
    frame_regions,
    frame_times,
    layer_named,
    make_flat_raw,
)
from worker.overlay_look import render_clip_overlay

ffmpeg_missing = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(ffmpeg_missing, reason="ffmpeg/ffprobe not installed"),
]

# What a corner can show; the last one must never happen.
NOTHING = "nothing"
CLOCK = "clock"
TEXT = "text"
TEXT_OVER_CLOCK = "text over the clock"


def render_aborted_run(tmp_path: Path, raw: Path, largada_s: float, mark_s: float):
    """The worker's render of car 26's abandoned run, as process.py does it, cut 0–3 s.

    Returns the clip and the two corner layers (the clock's and the text's).
    """
    clock = RenderClock(
        largada_s=largada_s,
        official_units=count_at_mark(mark_s, largada_s, 1),
        decimals=1,
        unit="s",
    )
    text = replace(
        OVERLAY,
        pass_result=None,
        clock=clock,
        abort=RenderAbort(mark_s=mark_s, text="NÃO CONCLUIU"),
    )
    overlay = render_clip_overlay(
        text, cut_in_s=0.0, cut_out_s=3.0, frame_width=1920, directory=tmp_path, stem="job"
    )
    clip = tmp_path / "clip.mp4"
    command = build_final_render_command(
        raw, clip, 0.0, 3.0, X264_ENCODER, has_audio=False, overlay=overlay
    )
    finished = subprocess.run(command, capture_output=True, text=True, check=False)
    assert finished.returncode == 0, finished.stderr[-2000:]
    return clip, layer_named(overlay, "clock"), layer_named(overlay, "abort-in-clock-place")


def corner_region(*layers: RenderedLayer) -> tuple[int, int, int, int]:
    """The smallest box (x, y, width, height) holding every layer's picture."""
    left = min(layer.position[0] for layer in layers)
    top = min(layer.position[1] for layer in layers)
    right = max(layer.position[0] + layer.size[0] for layer in layers)
    bottom = max(layer.position[1] + layer.size[1] for layer in layers)
    return left, top, right - left, bottom - top


def corner_reference(region, layers: list[RenderedLayer]) -> Image.Image:
    """The corner of a flat grey frame with these pictures laid on, drawn by ffmpeg."""
    x, y, width, height = region
    inputs = ["-f", "lavfi", "-i", f"color=c={RAW_COLOUR}:size=1920x1080:rate=1"]
    steps, source = [], "0:v"
    for number, layer in enumerate(layers, start=1):
        inputs += ["-i", str(layer.png)]
        steps.append(
            f"[{source}][{number}:v]overlay={layer.position[0]}:{layer.position[1]}[l{number}]"
        )
        source = f"l{number}"
    steps.append(f"[{source}]crop={width}:{height}:{x}:{y},format=yuv420p")
    drawn = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-v", "error", *inputs,
            "-filter_complex", ";".join(steps), "-frames:v", "1",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        capture_output=True, check=True,
    )  # fmt: skip
    return Image.frombytes("RGB", (width, height), drawn.stdout)


def corner_rows(tmp_path: Path, raw: Path, largada_s: float, mark_s: float):
    """For every frame: (raw time, what the rule says, what the frame shows)."""
    clip, clock_layer, text_layer = render_aborted_run(tmp_path, raw, largada_s, mark_s)
    region = corner_region(clock_layer, text_layer)
    references = {
        NOTHING: corner_reference(region, []),
        CLOCK: corner_reference(region, [clock_layer]),
        TEXT: corner_reference(region, [text_layer]),
        TEXT_OVER_CLOCK: corner_reference(region, [clock_layer, text_layer]),
    }
    rows = []
    for time_s, picture in zip(frame_times(clip), frame_regions(clip, region), strict=True):
        if shown_from_mark_at(time_s, mark_s):
            expected = TEXT
        elif microseconds(time_s) >= microseconds(largada_s):
            expected = CLOCK
        else:
            expected = NOTHING
        shown = min(references, key=lambda name: difference(picture, references[name]))
        rows.append((round(time_s, 4), expected, shown))
    return rows


@pytest.fixture(scope="module")
def flat_raw(tmp_path_factory) -> Path:
    raw = tmp_path_factory.mktemp("raw") / "raw.mp4"
    make_flat_raw(raw, duration_s=4.0)
    return raw


def test_the_clock_runs_until_the_mark_and_the_text_takes_its_place(tmp_path, flat_raw):
    # Arrange: largada at 0.5 s (on a frame), the car breaks down at 1.51 s,
    # between the 30 fps frames that start at 1.5 s and 1.5333 s.
    largada_s, mark_s = 0.5, 1.51

    # Act: render the clip with the real ffmpeg and read every frame's corner.
    rows = corner_rows(tmp_path, flat_raw, largada_s, mark_s)

    # Assert: every frame shows what the rule says, and never both pills.
    assert [shown for *_, shown in rows] == [expected for _, expected, _ in rows], (
        "each frame must show nothing, the clock or the text exactly as the rule says"
    )
    by_time = {time: shown for time, _, shown in rows}
    assert by_time[0.4667] == NOTHING, "nothing before the largada"
    assert by_time[0.5] == CLOCK, "the clock from the largada's frame"
    assert by_time[1.5] == CLOCK, "the clock on the frame just before the mark"
    assert by_time[1.5333] == TEXT, "the text alone on the first frame after the mark"
    assert TEXT_OVER_CLOCK not in by_time.values(), "the clock never shows under the text"


def test_a_mark_exactly_on_a_frame_shows_the_text_on_that_frame(tmp_path, flat_raw):
    # Arrange: the car breaks down at 2.0 s, exactly where frame 60 begins.
    largada_s, mark_s = 0.5, 2.0

    # Act: render and read every frame's corner.
    rows = corner_rows(tmp_path, flat_raw, largada_s, mark_s)

    # Assert: the frame before the mark has the clock, the frame at it the text.
    by_time = {time: shown for time, _, shown in rows}
    assert by_time[1.9667] == CLOCK, "the frame before an on-frame mark still has the clock"
    assert by_time[2.0] == TEXT, "the frame starting exactly at the mark has the text"
    assert [shown for *_, shown in rows] == [expected for _, expected, _ in rows], (
        "every frame must follow the rule"
    )
