"""The worker's side of a run not completed: the task, the render, the report (LIVESTACK-91).

What this module is for: for a run that was abandoned, the orchestrator
sends the abort text and its mark in the process task
(`ProcessTask.pass_abort`), with a clock that stops at the mark when the
prova has one. The worker:

* says it can draw it (the render feature "aborted_run"), so the
  orchestrator sends such tasks only to workers of this release; an older
  one would draw the clock frozen at the mark as an official time;
* passes the text and the mark to the layout (worker.overlay_data), which
  draws the text on its own picture, laid on from the mark;
* remembers it in the clip's sidecar, so a moved mark renders again;
* reports it back with the other render inputs.

What these tests prove: the points above, with the test harness's fake
ffmpeg, which only records the commands it is given.

What they do not cover: how the text looks and when, frame by frame
(test_aborted_run_overlay.py, test_aborted_run_real_ffmpeg.py).
"""

import json
from pathlib import Path

from shared.models import RenderAbort, RenderClock
from tests.worker.test_process import hold_raw, process_task
from worker.enrollment import detect_capabilities
from worker.tasks.process import overlay_text_for, render_inputs, render_inputs_report

# Car 26's Manobrabilidade run broke down at 6.2 s raw; the largada was at
# 2.5 s, so its clock stops on 3,7 s (37 units, one decimal). The test
# task is cut 2.0–9.5 s.
ABORT = RenderAbort(mark_s=6.2, text="NÃO CONCLUIU")
CLOCK_STOPPED_AT_THE_ABORT = RenderClock(largada_s=2.5, official_units=37, decimals=1, unit="s")


def aborted_task(job, **changes):
    """Car 26's abandoned Manobrabilidade run, as the orchestrator sends it."""
    fields = {
        "prova": "Manobrabilidade",
        "car_number": 26,
        "passagem": 2,
        "pass_clock": CLOCK_STOPPED_AT_THE_ABORT,
        "pass_abort": ABORT,
        **changes,
    }
    return process_task(job, **fields)


def final_render_command(harness) -> list[str]:
    """The last final render the fake ffmpeg was asked for."""
    command = harness.media.command_for("final render")
    assert command, "the render did not run"
    return command


def test_every_heartbeat_and_enrollment_declare_the_new_feature(harness):
    # Arrange: nothing beyond a running worker.

    # Act: send one heartbeat, and work out the enrollment capabilities.
    harness.heartbeater.beat_once()
    capabilities = detect_capabilities("/no/such/ffmpeg")

    # Assert: both name it.
    [sent] = harness.orchestrator.heartbeats
    assert "aborted_run" in sent.render_features, "the heartbeat must declare it"
    assert "aborted_run" in capabilities.render_features, "enrollment must declare it too"


def test_the_task_reaches_the_overlay(harness, raw_bytes):
    # Arrange: a held raw and the abandoned run's task.
    task = aborted_task(hold_raw(harness, raw_bytes))

    # Act: what the overlay is told.
    overlay = overlay_text_for(task)

    # Assert: the text with its mark, and the clock stopped at it.
    assert overlay.abort == ABORT, "the overlay gets the abort text and its mark"
    assert overlay.clock == CLOCK_STOPPED_AT_THE_ABORT, "and the clock that stops there"


def test_the_render_lays_the_text_on_from_the_mark(harness, raw_bytes):
    # Arrange: a held raw, and watch the render command for the text's picture.
    job = hold_raw(harness, raw_bytes)

    # Act: run the whole process task.
    harness.claim_and_run(aborted_task(job))

    # Assert: the text's own picture went to ffmpeg, switched on 4 200 000 µs
    # into the clip (cut-in 2 s, mark 6.2 s raw), and the clock's switched off then.
    command = final_render_command(harness)
    pictures = [Path(argument).name for argument in command if argument.endswith(".png")]
    assert f"{job.job_id}.abort-in-clock-place.png" in pictures, "the text has its own picture"
    graph = command[command.index("-filter_complex") + 1]
    assert "gte(round(t*1000000)-4200000,0)" in graph, "it comes in at the mark"


def test_the_sidecar_includes_the_abort(harness, raw_bytes):
    # Arrange: a held raw and the abandoned run's task.
    task = aborted_task(hold_raw(harness, raw_bytes))

    # Act: work out what the sidecar would record.
    inputs = render_inputs(task)

    # Assert: the text and its mark are there, as plain JSON.
    assert inputs["pass_abort"] == {"mark_s": 6.2, "text": "NÃO CONCLUIU"}, "remembered"
    assert json.loads(json.dumps(inputs)) == inputs, "the sidecar must be plain JSON"


def test_a_moved_mark_renders_again_instead_of_reusing_the_clip(harness, raw_bytes):
    # Arrange: a clip already rendered with the mark at 6.2 s, waiting in clips/.
    job = hold_raw(harness, raw_bytes)
    harness.storage.clip_path(job.job_id).write_bytes(b"old clip")
    old_inputs = render_inputs(aborted_task(job))
    harness.storage.clip_sidecar_path(job.job_id).write_text(json.dumps(old_inputs))

    # Act: the same job comes back with the mark at 7.0 s.
    moved = RenderAbort(mark_s=7.0, text="NÃO CONCLUIU")
    harness.claim_and_run(aborted_task(job, pass_abort=moved))

    # Assert: a fresh render was delivered, not the old clip.
    stored = harness.orchestrator.stored_upload("outbox", job.job_id)
    assert stored.read_bytes().startswith(b"fake final render"), "a moved mark must re-render"


def test_the_report_carries_the_abort_as_drawn(harness, raw_bytes):
    # Arrange: a held raw.
    job = hold_raw(harness, raw_bytes)

    # Act: render the abandoned run.
    harness.claim_and_run(aborted_task(job))

    # Assert: the report names the text and its mark; a run like any other reports none.
    [(_, report)] = harness.orchestrator.render_inputs
    assert report.pass_abort is not None, "the report must say the text was drawn"
    assert (report.pass_abort.mark_s, report.pass_abort.text) == (6.2, "NÃO CONCLUIU")
    assert report.pass_result_text is None, "and no result line"
    ordinary = render_inputs_report(aborted_task(job, pass_abort=None), "0" * 64)
    assert ordinary.pass_abort is None, "a run like any other reports no abort text"
