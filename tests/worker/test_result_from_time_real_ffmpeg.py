"""The result from a moment of the clip in a real ffmpeg render, frame by frame (LIVESTACK-75).

What this module is for: a prova without a clock may show its result
from the reviewer's "Resultado" mark, or for the last N seconds of the
clip, instead of on the whole clip. The orchestrator sends that moment in
the process task (`pass_result_start_s`, raw-video seconds). The worker
then leaves the result pill out of the still lower third, draws it on a
picture of its own (worker.overlay_result.write_timed_result) and ffmpeg
lays it on the video only from that moment to the end of the clip
(shared.ffmpeg_timed_result).

What these tests prove: in a real render, frame by frame, the result pill
is on exactly the frames shared.pass_clock.shown_from_mark_at says: not on
the frame just before the start, on the frame at the start, and on every
frame after it; also when the start is exactly on a frame, and when the
clip starts after it (the whole clip). And that, apart from the result,
the still lower third is the same picture as before.

How a frame is read (for a beginner): the raw video is one flat grey, so
the result's corner of each frame is either that grey under the still
overlay (no result) or the result pill on it. ffmpeg draws both reference
pictures the same way the render does, and each frame is matched to the
closer one.

What they do not cover: how the pill looks (the golden images,
test_result_from_time_worker.py) or where the start comes from (the
orchestrator's tests). Skipped when ffmpeg is not installed (CI runs
them on the workers' ffmpeg 9.0).
"""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from shared.ffmpeg import X264_ENCODER, build_final_render_command
from shared.ffmpeg_timed_result import TimedResultOverlay
from shared.pass_clock import shown_from_mark_at
from tests.worker.test_clock_real_ffmpeg import (
    OVERLAY,
    RAW_COLOUR,
    difference,
    frame_regions,
    frame_times,
    make_flat_raw,
)
from worker.overlay import render_overlay
from worker.overlay_result import write_timed_result

ffmpeg_missing = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(ffmpeg_missing, reason="ffmpeg/ffprobe not installed"),
]

# Car 14's first Suspensão 1 attempt, as the orchestrator writes it.
SUSPENSAO_LINE = "Passou · 1 cone"


def render_with_timed_result(
    tmp_path: Path, raw: Path, start_s: float, cut_in_s: float, cut_out_s: float
):
    """The worker's render with the result from `start_s`, as process.py does it.

    Returns the clip, the still overlay, and the result's own picture with its place.
    """
    text = replace(OVERLAY, prova="Suspensão 1", pass_result=SUSPENSAO_LINE, result_start_s=start_s)
    overlay_png = tmp_path / "overlay.png"
    layout = render_overlay(overlay_png, text, frame_width=1920)
    assert layout.result is not None, "with a start the result must be on its own picture"
    timed = write_timed_result(
        layout.result, cut_in_s=cut_in_s, start_s=start_s, directory=tmp_path, stem="job"
    )
    clip = tmp_path / "clip.mp4"
    command = build_final_render_command(
        raw, clip, cut_in_s, cut_out_s, X264_ENCODER,
        overlay_image=overlay_png, has_audio=False, timed_result=timed,
    )  # fmt: skip
    finished = subprocess.run(command, capture_output=True, text=True, check=False)
    assert finished.returncode == 0, finished.stderr[-2000:]
    return clip, overlay_png, timed


def result_region(timed: TimedResultOverlay) -> tuple[int, int, int, int]:
    """Where the result pill's own picture goes in the frame (even edges)."""
    x, y = timed.position
    width, height = Image.open(timed.png).size
    return x, y, width, height


def result_reference(overlay_png: Path, timed: TimedResultOverlay, shown: bool) -> Image.Image:
    """The result's region on a flat grey frame with the still overlay, with or without the pill."""
    x, y, width, height = result_region(timed)
    steps = "[0:v][1:v]overlay=0:0[still]"
    if shown:
        steps += f";[still][2:v]overlay={x}:{y},crop={width}:{height}:{x}:{y}"
    else:
        steps += f";[still]crop={width}:{height}:{x}:{y}"
    drawn = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", f"color=c={RAW_COLOUR}:size=1920x1080:rate=1",
            "-i", str(overlay_png), "-i", str(timed.png),
            "-filter_complex", f"{steps},format=yuv420p", "-frames:v", "1",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        capture_output=True, check=True,
    )  # fmt: skip
    return Image.frombytes("RGB", (width, height), drawn.stdout)


def result_rows(tmp_path: Path, raw: Path, start_s: float, cut_in_s: float, cut_out_s: float):
    """For every frame: (raw time, whether the rule shows the result, whether the frame does)."""
    clip, overlay_png, timed = render_with_timed_result(tmp_path, raw, start_s, cut_in_s, cut_out_s)
    references = {shown: result_reference(overlay_png, timed, shown) for shown in (False, True)}
    rows = []
    for time_s, picture in zip(
        frame_times(clip), frame_regions(clip, result_region(timed)), strict=True
    ):
        raw_time = cut_in_s + time_s
        expected = shown_from_mark_at(raw_time, start_s)
        shown = min(references, key=lambda candidate: difference(picture, references[candidate]))
        rows.append((round(raw_time, 4), expected, shown))
    return rows


@pytest.fixture(scope="module")
def flat_raw(tmp_path_factory) -> Path:
    raw = tmp_path_factory.mktemp("raw") / "raw.mp4"
    make_flat_raw(raw, duration_s=4.0)
    return raw


def test_the_result_appears_on_the_marked_frame_and_stays_to_the_end(tmp_path, flat_raw):
    # Arrange: the "Resultado" mark at 1.51 s raw, between the 30 fps frames
    # that start at 1.5 s and 1.5333 s; the clip runs from 0 to 3 s.
    start_s = 1.51

    # Act: render it with the real ffmpeg and read every frame back.
    rows = result_rows(tmp_path, flat_raw, start_s, cut_in_s=0.0, cut_out_s=3.0)

    # Assert: every frame agrees with the rule...
    shown_by_frames = [shown for _, _, shown in rows]
    shown_by_rule = [expected for _, expected, _ in rows]
    assert shown_by_frames == shown_by_rule, "each frame must show the result as the rule says"
    by_time = {time: shown for time, _, shown in rows}
    # ...the frame just before the start has no result...
    assert by_time[1.5] is False, "one frame before the start must not show the result"
    # ...the first frame at or after the start has it...
    assert by_time[1.5333] is True, "the frame at the start must show the result"
    # ...and it stays to the last frame of the clip.
    later = {shown for time, _, shown in rows if time >= 1.5333}
    assert later == {True}, "once shown, the result must stay to the end of the clip"


def test_a_start_n_seconds_before_the_end_exactly_on_a_frame(tmp_path, flat_raw):
    # Arrange: "the last 1 s" of a clip cut 0.5–3.0 s raw, so the start is
    # 2.0 s, exactly where frame 60 begins (the orchestrator's rule).
    start_s = 2.0

    # Act: render the clip from 0.5 s to 3.0 s and read the frames.
    rows = result_rows(tmp_path, flat_raw, start_s, cut_in_s=0.5, cut_out_s=3.0)

    # Assert: the frame at 1.9667 s has none, the frame at 2.0 s has it.
    by_time = {time: shown for time, _, shown in rows}
    assert by_time[1.9667] is False, "the frame before an on-frame start must not show it"
    assert by_time[2.0] is True, "the frame starting exactly at the start must show it"
    assert [shown for _, _, shown in rows] == [expected for _, expected, _ in rows], (
        "every frame must follow the rule"
    )


def test_a_start_before_the_cut_in_shows_the_result_from_the_first_frame(tmp_path, flat_raw):
    # Arrange: the car crossed the line at 0.8 s; the clip starts at 1.5 s.
    start_s = 0.8

    # Act: render from 1.5 s to 2.5 s and read the frames.
    rows = result_rows(tmp_path, flat_raw, start_s, cut_in_s=1.5, cut_out_s=2.5)

    # Assert: the result is on every frame of this clip.
    assert [shown for _, _, shown in rows] == [True] * len(rows), "every frame must show it"
