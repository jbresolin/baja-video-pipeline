"""The worker's side of LIVESTACK-75: the result line from a moment of the clip.

What this module is for: for a prova without a clock whose result is
shown from the reviewer's "Resultado" mark, or for the last N seconds of
the clip, the orchestrator sends that moment in the process task
(`pass_result_start_s`, raw-video seconds) next to the result line. The
worker:

* says it can draw it (the render feature "result_from_time", installer
  0.10.0), so the orchestrator sends such tasks only to workers that can;
* leaves the result pill out of the still lower third and draws it on a
  picture of its own, exactly the pill the still image would have had
  (same place, look and size; the golden images do not change);
* gives that picture to the render command, switched on from the start;
* remembers the start in the clip's sidecar, so a moved mark renders the
  clip again;
* reports it back with the other render inputs.

A task without a start (the whole clip) is rendered exactly as before.

What these tests prove: the points above, with the test harness's fake
ffmpeg, which only records the commands it is given, and Pillow drawings
compared with the approved golden images.

What they do not cover: the real render, frame by frame
(test_result_from_time_real_ffmpeg.py), or where the start comes from
(the orchestrator's tests).
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from tests.worker.overlay_golden import (
    RESULT_GOLDEN_CASES,
    count_differing_pixels,
    render_golden,
)
from tests.worker.overlay_parts import lay_out_overlay
from tests.worker.test_process import hold_raw, process_task
from worker.enrollment import detect_capabilities
from worker.tasks.process import render_inputs, render_inputs_report

# Car 14's first Suspensão 1 attempt, as the orchestrator writes the line.
SUSPENSAO_LINE = "Passou · 1 cone"
# The "Resultado" mark at 6.2 s raw; the test task is cut 2.0–9.5 s.
MARK_S = 6.2


def final_render_graph(harness) -> str:
    """The filter graph of the last final render the fake ffmpeg was asked for."""
    command = harness.media.command_for("final render")
    assert command, "the render did not run"
    return command[command.index("-filter_complex") + 1]


def suspensao_task(job, **changes):
    """Car 14's Suspensão 1 render, the result from the mark unless changed."""
    fields = {
        "prova": "Suspensão 1",
        "car_number": 14,
        "passagem": 1,
        "pass_result_text": SUSPENSAO_LINE,
        "pass_result_start_s": MARK_S,
        **changes,
    }
    return process_task(job, **fields)


def test_every_heartbeat_and_enrollment_declare_the_new_feature(harness):
    # Arrange: nothing beyond a running worker.

    # Act: send one heartbeat.
    harness.heartbeater.beat_once()

    # Assert: the beat and the enrollment capabilities both name it.
    [sent] = harness.orchestrator.heartbeats
    assert "result_from_time" in sent.render_features, "the heartbeat must declare it"
    capabilities = detect_capabilities("/no/such/ffmpeg")
    assert "result_from_time" in capabilities.render_features, "enrollment must declare it too"


def test_a_task_with_a_start_gives_the_render_the_result_from_that_moment(harness, raw_bytes):
    # Arrange: a held raw, and watch the render command for the result's picture.
    job = hold_raw(harness, raw_bytes)
    seen_pictures = []

    def look(what):
        # While the render runs, the result's picture must exist on disk.
        if what == "final render":
            command = harness.media.command_for("final render")
            seen_pictures.extend(arg for arg in command if arg.endswith(".result.png"))
            assert all(Path(arg).exists() for arg in seen_pictures)

    harness.media.during_render = look

    # Act: run the whole process task with the result from the mark.
    harness.claim_and_run(suspensao_task(job))

    # Assert: the picture was one of the render's inputs...
    names = [Path(arg).name for arg in seen_pictures]
    assert names == [f"{job.job_id}.result.png"], "the result's picture must go to ffmpeg once"
    # ...switched on 4 200 000 µs into the clip (cut-in 2 s, mark 6.2 s raw)...
    graph = final_render_graph(harness)
    assert "enable='gte(round(t*1000000)-4200000,0)'" in graph, "it must appear from the mark"
    # ...and cleaned up afterwards, like the overlay PNG.
    assert not Path(seen_pictures[0]).exists(), "the picture must be deleted after the render"


def test_a_task_without_a_start_renders_exactly_as_before(harness, raw_bytes):
    # Arrange: a held raw and the same task with its result on the whole clip.
    job = hold_raw(harness, raw_bytes)

    # Act: run it.
    harness.claim_and_run(suspensao_task(job, pass_result_start_s=None))

    # Assert: only the raw and the still overlay went in, with the one
    # overlay step the render always had.
    command = harness.media.command_for("final render")
    assert command.count("-i") == 2, "no picture beyond the still overlay"
    assert "enable=" not in final_render_graph(harness), "nothing is switched on later"


def test_a_start_without_a_line_draws_nothing_more(harness, raw_bytes):
    # Arrange: a task with a start but no line (the orchestrator never sends
    # one, but a worker must not lay on an empty pill).
    job = hold_raw(harness, raw_bytes)

    # Act: run the task.
    harness.claim_and_run(suspensao_task(job, pass_result_text=None))

    # Assert: no result picture, and the report says no start was drawn.
    command = harness.media.command_for("final render")
    assert command.count("-i") == 2, "no result picture must be added"
    [(_, report)] = harness.orchestrator.render_inputs
    assert report.pass_result_start_s is None, "no line, no start"


@pytest.mark.parametrize("case", sorted(RESULT_GOLDEN_CASES))
def test_the_results_own_picture_is_exactly_the_golden_pill(tmp_path, case):
    # Arrange: each approved result overlay (clean run, cones, cones and
    # track exits, a long line), and the same text with a start.
    text, golden_path = RESULT_GOLDEN_CASES[case]
    with_a_start = replace(text, result_start_s=MARK_S)

    # Act: the whole-clip overlay as the golden test draws it, and the
    # overlay with a start, its result put back where it goes.
    whole_clip = render_golden(tmp_path / "overlay.png", text)
    layout = lay_out_overlay(with_a_start, 1920, 1080)
    rebuilt = layout.still.copy()
    rebuilt.alpha_composite(layout.result.image, layout.result.position)

    # Assert: the whole-clip overlay still matches its golden image (it did
    # not change), the still image with a start has no pill, and the pill
    # put back gives the very same picture: same place, look and size.
    golden = Image.open(golden_path)
    assert count_differing_pixels(whole_clip, golden) <= 200, "the golden image is unchanged"
    assert count_differing_pixels(layout.still, whole_clip) > 1000, "the still has no result pill"
    assert ImageChops.difference(rebuilt, whole_clip).getbbox() is None, (
        "the result's own picture must be exactly the pill of the whole-clip overlay"
    )


def test_the_sidecar_includes_the_start(harness, raw_bytes):
    # Arrange: a held raw and a task with the result from the mark.
    job = hold_raw(harness, raw_bytes)

    # Act: work out what the sidecar would record.
    inputs = render_inputs(suspensao_task(job))

    # Assert: the start is there, as a plain JSON number.
    assert inputs["pass_result_start_s"] == MARK_S, "the sidecar must remember the start"
    assert json.loads(json.dumps(inputs)) == inputs, "the sidecar must be plain JSON"


def leave_an_old_clip(harness, job, start_s) -> None:
    """A finished clip waiting in clips/ with its sidecar, as after a restart."""
    harness.storage.clip_path(job.job_id).write_bytes(b"old clip")
    old_task = suspensao_task(job, pass_result_start_s=start_s)
    harness.storage.clip_sidecar_path(job.job_id).write_text(json.dumps(render_inputs(old_task)))


def test_a_moved_mark_renders_again_instead_of_reusing_the_clip(harness, raw_bytes):
    # Arrange: a clip already rendered with the result from 6.2 s.
    job = hold_raw(harness, raw_bytes)
    leave_an_old_clip(harness, job, MARK_S)

    # Act: the same job comes back with the mark at 7.0 s.
    harness.claim_and_run(suspensao_task(job, pass_result_start_s=7.0))

    # Assert: a fresh render was delivered, not the old clip.
    stored = harness.orchestrator.stored_upload("outbox", job.job_id)
    assert stored.read_bytes().startswith(b"fake final render"), "a moved mark must re-render"


def test_the_same_start_reuses_the_clip(harness, raw_bytes):
    # Arrange: a clip already rendered with exactly this line and start.
    job = hold_raw(harness, raw_bytes)
    leave_an_old_clip(harness, job, MARK_S)

    # Act: the same task again (e.g. after a restart).
    harness.claim_and_run(suspensao_task(job))

    # Assert: nothing was rendered, the old clip went out.
    renders = [what for what, _ in harness.media.commands if what == "final render"]
    assert renders == [], "an unchanged start must not render again"


def test_a_clip_left_by_a_worker_before_0_10_0_is_rendered_again(harness, raw_bytes):
    # Arrange: a clip with a whole-clip result left by 0.9.0, whose sidecar
    # has no pass_result_start_s key at all.
    job = hold_raw(harness, raw_bytes)
    harness.storage.clip_path(job.job_id).write_bytes(b"old clip")
    old_inputs = render_inputs(suspensao_task(job, pass_result_start_s=None))
    del old_inputs["pass_result_start_s"]
    harness.storage.clip_sidecar_path(job.job_id).write_text(json.dumps(old_inputs))

    # Act: after the update, the same job comes with a start.
    harness.claim_and_run(suspensao_task(job))

    # Assert: rendered again (from the start), not the old clip reused.
    stored = harness.orchestrator.stored_upload("outbox", job.job_id)
    assert stored.read_bytes().startswith(b"fake final render"), "an old sidecar must re-render"


def test_the_report_carries_the_start_as_drawn(harness, raw_bytes):
    # Arrange: a held raw.
    job = hold_raw(harness, raw_bytes)

    # Act: render with the result from the mark.
    harness.claim_and_run(suspensao_task(job))

    # Assert: the report names the line and the start, and a whole-clip
    # render reports none.
    [(_, report)] = harness.orchestrator.render_inputs
    assert report.pass_result_text == SUSPENSAO_LINE, "the line as drawn"
    assert report.pass_result_start_s == MARK_S, "and where it started"
    whole_clip = render_inputs_report(suspensao_task(job, pass_result_start_s=None), "0" * 64)
    assert whole_clip.pass_result_start_s is None, "a whole-clip result reports no start"
