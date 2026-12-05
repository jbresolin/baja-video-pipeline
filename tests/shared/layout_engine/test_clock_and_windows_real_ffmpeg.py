"""Windows, fades, slides and clock formats in a real ffmpeg render, frame by frame.

Background for a beginner: the layout engine does not draw every frame.
It gives ffmpeg still pictures and *expressions* of the frame's time
that switch them on and off, fade them, move them, and write the clock's
digits (shared.layout_engine.ffmpeg_graph). The other tests read those
expressions as text; these render real clips with the real ffmpeg and
look at the frames, so "frame-exact" is something seen, not hoped for.

How a frame is read: the raw video is one flat grey, and the layer is a
flat white box, so a pixel in the box's place is grey (off), white (on),
or in between (fading: how far between is its alpha). The clock is read
like the worker's clock tests do: ffmpeg draws reference pictures of
candidate texts, and the closest one is what the frame shows.

What these tests prove:
  * a window opens on the frame at its start and closes on the frame at
    its end: one frame before each edge and the frame at it;
  * a fade's alpha is what shared.layout_engine.transitions says on
    every frame, in particular one half at its midpoint;
  * a slide is where the rule says, in whole (even) pixels;
  * a clock counting down, with leading zeros, switching from minutes
    to seconds as it passes 60 s, shows the rule's text on every frame.

Skipped when ffmpeg is not installed (CI runs them on the workers' 9.0).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from shared.ffmpeg import X264_ENCODER, build_final_render_command
from shared.layout_engine.clock_face import clock_text, clock_units_at
from shared.layout_engine.engine import render_overlay
from shared.layout_engine.ffmpeg_clock import drawtext_filter
from shared.layout_engine.transitions import alpha_at, offset_at
from tests.shared.layout_engine.samples import SAMPLE_DATA, arrange_sample, box_element
from tests.shared.layout_engine.test_clock import clock_element

ffmpeg_missing = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(ffmpeg_missing, reason="ffmpeg/ffprobe not installed"),
]

FRAME_RATE = 30
GREY = 80  # the raw's flat colour: (80, 80, 80)
WHITE = 255
# The white box: 200×100 at (400, 300), all even.
BOX = (400, 300, 200, 100)


def make_flat_raw(path: Path, duration_s: float) -> None:
    """A silent 30 fps clip of one grey: frame k starts at exactly k/30 s."""
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-y",
            "-f", "lavfi", "-i", f"color=c=0x505050:size=640x360:rate={FRAME_RATE}",
            "-t", f"{duration_s}", "-c:v", X264_ENCODER, "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", str(path),
        ],
        check=True, capture_output=True,
    )  # fmt: skip


@pytest.fixture(scope="module")
def flat_raw(tmp_path_factory) -> Path:
    raw = tmp_path_factory.mktemp("raw") / "raw.mp4"
    make_flat_raw(raw, duration_s=4.0)
    return raw


def white_box(windows: list[dict]) -> dict:
    """The white box with the given windows."""
    x, y, width, height = BOX
    return {
        "type": "box",
        "id": "box",
        "background": "#ffffff",
        "width": f"{width}px",
        "height": f"{height}px",
        "place": {"x": f"{x}px", "y": f"{y}px"},
        "windows": windows,
    }


def render(tmp_path: Path, raw: Path, elements: list[dict], data: dict, cut_out_s: float = 3.0):
    """Render `raw` from 0 s with the sample layout around `elements`.

    Returns the clip, the arrangement and the rendered overlay.
    """
    arrangement = arrange_sample(elements, data, cut=(0.0, cut_out_s))
    overlay = render_overlay(arrangement, tmp_path, "job")
    clip = tmp_path / "clip.mp4"
    command = build_final_render_command(
        raw, clip, 0.0, cut_out_s, X264_ENCODER, has_audio=False, overlay=overlay
    )
    finished = subprocess.run(command, capture_output=True, text=True, check=False)
    assert finished.returncode == 0, finished.stderr[-2000:]
    return clip, arrangement, overlay


def frame_times_us(clip: Path) -> list[int]:
    """Each output frame's time in the clip, in whole microseconds, in order."""
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "frame=pts_time", "-of", "json", str(clip),
        ],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return [
        round(float(frame["pts_time"]) * 1_000_000) for frame in json.loads(probe.stdout)["frames"]
    ]


def frame_regions(clip: Path, region: tuple[int, int, int, int]) -> list[Image.Image]:
    """One region (x, y, width, height) of every frame, as RGB pictures."""
    x, y, width, height = region
    decoded = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", str(clip),
            "-vf", f"crop={width}:{height}:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        capture_output=True, check=True,
    )  # fmt: skip
    size = width * height * 3
    data = decoded.stdout
    return [
        Image.frombytes("RGB", (width, height), data[start : start + size])
        for start in range(0, len(data), size)
    ]


def brightness(picture: Image.Image) -> float:
    """The picture's mean brightness, 0 to 255."""
    values = picture.convert("L").tobytes()
    return sum(values) / len(values)


def box_brightness_by_time(clip: Path) -> dict[int, float]:
    """For every frame: its time (µs) → the brightness of the middle of the box's place."""
    x, y, width, height = BOX
    middle = (x + 40, y + 20, width - 80, height - 40)
    regions = frame_regions(clip, middle)
    return dict(zip(frame_times_us(clip), map(brightness, regions), strict=True))


def test_a_window_opens_on_the_frame_at_its_start_and_closes_on_the_frame_at_its_end(
    tmp_path, flat_raw
):
    # Arrange: the box on from the "show" mark (1.01 s, between the frames
    # at 1.0 s and 1.0333 s) until the "hide" mark, exactly on the frame at 2.0 s.
    data = {**SAMPLE_DATA, "marks": {"show": 1.01, "hide": 2.0}}
    windows = [{"start": "marks.show", "end": "marks.hide"}]

    # Act: render it and read the box's place on every frame.
    clip, _, _ = render(tmp_path, flat_raw, [white_box(windows)], data)
    brightness_at = box_brightness_by_time(clip)

    # Assert: grey one frame before the start, white on the first frame at
    # or after it; white one frame before the end, grey on the frame at it.
    assert brightness_at[1_000_000] < GREY + 10, "the frame before the start: not yet"
    assert brightness_at[1_033_333] > WHITE - 10, "the first frame at or after the start: on"
    assert brightness_at[1_966_667] > WHITE - 10, "the frame before the end: still on"
    assert brightness_at[2_000_000] < GREY + 10, (
        "the frame at the end: off (the end is not included)"
    )
    # And no frame is anything but fully on or fully off.
    assert all(value < GREY + 10 or value > WHITE - 10 for value in brightness_at.values())


def test_a_fade_follows_the_rule_on_every_frame_and_is_half_way_at_its_midpoint(tmp_path, flat_raw):
    # Arrange: the box fading in over 1 s from 1.0 s and out over the last second (2.0–3.0 s).
    fade = {"type": "fade", "duration": 1.0}
    windows = [{"start": {"at": "clip.start", "offset": 1.0}, "enter": fade, "exit": fade}]

    # Act: render it; read the box's brightness, and work out the alpha the rule gives.
    clip, arrangement, _ = render(tmp_path, flat_raw, [white_box(windows)], SAMPLE_DATA)
    brightness_at = box_brightness_by_time(clip)
    opened = arrangement.elements[0].windows

    # Assert: on every frame, grey mixed with white by the rule's alpha (within 3 levels of 255).
    for time_us, seen in brightness_at.items():
        alpha = alpha_at(opened, arrangement.clip, time_us)
        expected = GREY + (WHITE - GREY) * alpha
        assert abs(seen - expected) <= 3, f"at {time_us} µs the alpha must be {alpha:.3f}"
    # The midpoints of both fades (1.5 s and 2.5 s): half way between grey and white.
    half_way = GREY + (WHITE - GREY) / 2
    assert abs(brightness_at[1_500_000] - half_way) <= 3, "half way through the fade in"
    assert abs(brightness_at[2_500_000] - half_way) <= 3, "half way through the fade out"
    # One frame before the fade starts nothing shows; at its start the alpha is still 0.
    assert brightness_at[966_667] < GREY + 3 and brightness_at[1_000_000] < GREY + 3


def test_a_slide_is_where_the_rule_says_on_every_frame(tmp_path, flat_raw):
    # Arrange: the box arriving from 300 px to the left over 1 s from 1.0 s, eased out.
    slide = {
        "type": "slide", "duration": 1.0, "direction": "right", "distance": "300px",
        "easing": "ease-out",
    }  # fmt: skip
    windows = [{"start": {"at": "clip.start", "offset": 1.0}, "enter": slide}]

    # Act: render it, and find the box's left edge on every frame: the first
    # bright column of the row through its middle, from 300 px left of its place.
    clip, arrangement, _ = render(tmp_path, flat_raw, [white_box(windows)], SAMPLE_DATA)
    x, y, width, _height = BOX
    strips = frame_regions(clip, (x - 300, y + 50, width + 300, 2))
    opened = arrangement.elements[0].windows

    # Assert: the edge is where the rule puts it (ffmpeg moves a picture in
    # steps of 2 px on 4:2:0 video, so within 2 px), and the box ends on its place.
    for time_us, strip in zip(frame_times_us(clip), strips, strict=True):
        columns = [strip.getpixel((column, 0))[0] > 200 for column in range(strip.width)]
        if time_us < 1_000_000:
            assert not any(columns), f"at {time_us} µs the box has not appeared"
            continue
        shift_x, _ = offset_at(opened, arrangement.clip, time_us)
        assert abs(columns.index(True) - (300 + shift_x)) <= 2, f"at {time_us} µs"
    last_columns = [strips[-1].getpixel((column, 0))[0] > 200 for column in range(strips[-1].width)]
    assert last_columns.index(True) == 300, "after the slide the box is exactly on its place"


def test_a_clock_counting_down_changes_format_at_a_minute_on_the_right_frame(tmp_path, flat_raw):
    # Arrange: a clock going down from 1:01,0 (610 tenths) from the largada
    # at 0.51 s, written with minutes from 60 s on and two whole digits, in a
    # pill on from the clip's start. It passes "01:00,0" → "59,9" at 1.61 s.
    data = {
        **SAMPLE_DATA,
        "marks": {"largada": 0.51},
        "clock": {"official_units": 610, "decimals": 1},
    }
    clock = clock_element(
        counts="down",
        from_units={"bind": "clock.official_units"},
        freeze=None,
        format={"minutes": "past-60s", "whole_digits": 2},
    )
    pill = box_element([clock], id="pill", padding="20px", place={"x": "400px", "y": "300px"})

    # Act: render it and read the clock on every frame.
    clip, _, overlay = render(tmp_path, flat_raw, [pill], data)
    [layer] = overlay.layers
    [digits] = layer.clocks
    region = (*layer.position, *layer.size)
    references: dict[str, Image.Image] = {}

    def reference(text: str) -> Image.Image:
        """The pill's region with `text` written by ffmpeg the render's way."""
        if text not in references:
            x, y, width, height = region
            steps = (
                f"[0:v][1:v]overlay={x}:{y},{drawtext_filter(digits, text, None)},"
                f"crop={width}:{height}:{x}:{y},format=yuv420p"
            )
            drawn = subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-nostdin", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=0x505050:size=1920x1080:rate=1",
                    "-i", str(layer.png), "-filter_complex", steps, "-frames:v", "1",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                ],
                capture_output=True, check=True,
            )  # fmt: skip
            references[text] = Image.frombytes("RGB", region[2:], drawn.stdout)
        return references[text]

    def difference(first: Image.Image, second: Image.Image) -> int:
        return sum(ImageChops.difference(first, second).convert("L").tobytes())

    shown_by_time = {}
    for time_us, picture in zip(frame_times_us(clip), frame_regions(clip, region), strict=True):
        expected_units = clock_units_at(digits.face, time_us)
        # The expected count and its neighbours: a frame one step early or late would win.
        candidates = {
            clock_text(digits.face, units)
            for units in (expected_units - 1, expected_units, expected_units + 1)
            if 0 <= units <= 610
        }
        shown = min(candidates, key=lambda text: difference(picture, reference(text)))
        shown_by_time[time_us] = (shown, clock_text(digits.face, expected_units))

    # Assert: every frame shows what the rule says...
    assert all(shown == expected for shown, expected in shown_by_time.values()), shown_by_time
    # ...before the largada it waits on its start value...
    assert shown_by_time[500_000][0] == "01:01,0", "waiting on its first value"
    # ...0.49 s after the largada 4 tenths are gone...
    assert shown_by_time[1_000_000][0] == "01:00,6", "rounded down, in minutes"
    # ...and it leaves the minutes on the frame after 1.51 s (10 tenths gone: 60,0)...
    assert shown_by_time[1_600_000][0] == "01:00,0", "exactly a minute is still written in minutes"
    assert shown_by_time[1_633_333][0] == "59,9", "under a minute: seconds, two digits"
