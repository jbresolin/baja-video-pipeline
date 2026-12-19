"""An abandoned run's render task, who may draw it, the hold, "no longer matches" (LIVESTACK-91).

What this module is for: when a job is marked "Não concluiu" with its
abort mark, the process task carries the abort text and its mark
(`ProcessTask.pass_abort`) and never a result line. With a clock, the
clock in the task stops at the abort mark (its `official_units` is the
count there), and the worker draws the text in its place from the mark;
without one, the worker draws the text in the result line's place.

An older worker does not know `pass_abort`: it would draw the clock
frozen at the mark as if it were the official time, and no text. So such
a task needs the new render feature `aborted_run`, and only workers that
declared it are offered it; the job says it waits for an updated PC.

What these tests prove, through a real orchestrator with the real
Manobrabilidade and Suspensão tables:

* the task with a clock: the clock stopped at the mark, the text, no
  result line, the feature; the task without a clock: the text only;
* an older worker is neither offered nor allowed to claim it;
* "Esperar o resultado oficial" never holds an abandoned run (there is
  no official result to wait for);
* a delivered clip is flagged when the abort text is added, its mark
  moved, or its text changed in Settings, and not when nothing changed;
* the worker's report of what it drew is accepted and kept.

What they do not cover: drawing the text (tests/worker/
test_aborted_run_overlay.py) and the job page (tests/review_ui/).
"""

import hashlib

from orchestrator.background.sweepers import expire_leases_once
from orchestrator.domain.pass_results_fetch import poll_due_tables
from orchestrator.domain.render_features import NO_HOLDER_CAN_RENDER_ABORTED_RUN
from orchestrator.testing.scenarios import SAMPLE_CLIP, ask_next, claim, claim_ok
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.aborted_run_data import (
    ABORT_MARK_S,
    ABORTED_RUN,
    DEFAULT_TEXT,
    FEATURES_BEFORE,
    FEATURES_NOW,
    LARGADA_S,
    UNITS_AT_THE_ABORT,
    man_job,
    manobrabilidade_config_text,
    st1_job,
)
from tests.orchestrator.pass_results_data import car_row, save_config
from tests.orchestrator.test_pass_results_render import enroll_master
from tests.orchestrator.test_render_inputs import edit_review, report_inputs

# The cut every clip here is made with: inside the 12 s test video.
CUTS = {"cut_in_s": 1.0, "cut_out_s": 9.0}
ABORTED = {"run_aborted": True, "abort_mark_s": ABORT_MARK_S}


def ready_man_job(harness, master, **review) -> str:
    """Car 26's Manobrabilidade run, largada at 1.5 s, made ready with these fields."""
    job_id = man_job(harness, worker=master)
    edit_review(harness, job_id, action="ready", largada_s=LARGADA_S, **CUTS, **review)
    return job_id


def deliver_as_drawn(harness, master, job_id) -> dict:
    """The master claims, reports exactly what the task asked for, and the studio ACKs."""
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)
    sha256 = hashlib.sha256(SAMPLE_CLIP).hexdigest()
    reported = report_inputs(
        harness, master, job_id, lease_id, task, sha256,
        pass_result_text=task["pass_result_text"],
        pass_clock=task["pass_clock"],
        pass_abort=task["pass_abort"],
    )  # fmt: skip
    assert reported.status_code == 204, reported.text
    ack = harness.client.post(
        f"/jobs/{job_id}/delivered",
        json={
            "sha256": sha256,
            "size_bytes": len(SAMPLE_CLIP),
            "relative_path": task["clip_relative_path"],
        },
        headers=studio.headers,
    )
    assert ack.status_code == 200, ack.text
    return task


def changed_inputs(harness, job_id) -> list[str]:
    """The inputs the job page would list as changed since the clip on air."""
    return harness.job(job_id)["clip_inputs"]["changed"]


# --- The task ---


def test_with_a_clock_the_task_stops_the_clock_at_the_mark_and_carries_the_text(harness):
    # Arrange: a worker of this release holding car 26's abandoned run, ready.
    master = enroll_master(harness, FEATURES_NOW)
    job_id = ready_man_job(harness, master, **ABORTED)

    # Act: the master claims the render.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the clock stops on 2,7 s, the text from the mark, no result line.
    assert task["pass_clock"] == {
        "largada_s": LARGADA_S,
        "official_units": UNITS_AT_THE_ABORT,
        "decimals": 1,
        "unit": "s",
    }, "the clock runs from the largada and stops at the abort mark"
    assert task["pass_abort"] == {"mark_s": ABORT_MARK_S, "text": DEFAULT_TEXT}, (
        "the text and the moment it takes the clock's place"
    )
    assert task["pass_result_text"] is None, "an abandoned run has no result line"
    assert ABORTED_RUN in task["required_render_features"], "only this release may draw it"


def test_without_a_clock_the_task_carries_only_the_text(harness):
    # Arrange: a worker of this release holding car 14's abandoned Suspensão 1 attempt.
    master = enroll_master(harness, FEATURES_NOW)
    job_id = st1_job(harness, worker=master)
    edit_review(harness, job_id, action="ready", **CUTS, **ABORTED)

    # Act: the master claims the render.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: no clock, so the worker puts the text in the result line's place.
    assert task["pass_clock"] is None, "Suspensão 1 has no clock"
    assert task["pass_abort"] == {"mark_s": ABORT_MARK_S, "text": DEFAULT_TEXT}, "the text"
    assert task["pass_result_text"] is None, "and not 'Passou · 1 cone'"
    assert ABORTED_RUN in task["required_render_features"], "only this release may draw it"


def test_a_run_like_any_other_needs_nothing_new(harness):
    # Arrange: an older worker holding car 26's run, not marked as abandoned.
    master = enroll_master(harness, FEATURES_BEFORE)
    job_id = ready_man_job(harness, master)

    # Act: it claims the render.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the clock stops on the official 66,0 and the result line is there, as before.
    assert task["pass_abort"] is None, "no abort text"
    assert task["pass_clock"]["official_units"] == 660, "the official time"
    assert task["pass_result_text"] == "66 s · 4 cones → 86 s", "the result line"
    assert ABORTED_RUN not in task["required_render_features"], "any up-to-date worker"


def test_an_older_worker_is_not_offered_an_abandoned_run(harness):
    # Arrange: a worker from before this release, holding car 26's abandoned run.
    master = enroll_master(harness, FEATURES_BEFORE)
    job_id = ready_man_job(harness, master, **ABORTED)

    # Act: it asks for work, tries to claim anyway, and the sweeper (every
    # 5 s) works out why the job is waiting.
    offered = ask_next(harness, master, [TaskKind.PROCESS])
    refused = claim(harness, master, job_id, TaskKind.PROCESS)
    expire_leases_once(harness.context)

    # Assert: no offer, the claim refused, and the job asks for an updated PC.
    assert offered is None, "it would draw the clock frozen at the mark as an official time"
    assert refused.status_code == 409, "so it may not claim it either"
    assert ABORTED_RUN in refused.json()["error"]["message"], "the refusal names the feature"
    assert harness.job(job_id)["waiting_reason"] == NO_HOLDER_CAN_RENDER_ABORTED_RUN, (
        "the job page says which PC it waits for"
    )


# --- "Esperar o resultado oficial" ---


def test_an_abandoned_run_is_never_held_for_the_official_result(harness):
    # Arrange: car 26's run whose official time is not in the table (the
    # judges never enter one for an abandoned run).
    master = enroll_master(harness, FEATURES_NOW)
    job_id = man_job(harness, worker=master)
    row = car_row(harness.results_api.tables["26BR_MAN"], 26)
    row["cells"][3]["raw"][1] = None
    harness.clock.advance(30)
    poll_due_tables(harness.context)
    assert harness.job(job_id)["pass_clock"]["official_units"] is None, "no official time yet"

    # Act: "Pronto" with "Esperar o resultado oficial" ticked.
    edit_review(
        harness, job_id, action="ready", largada_s=LARGADA_S, wait_for_result=True,
        **CUTS, **ABORTED,
    )  # fmt: skip

    # Assert: not held: there is nothing to wait for.
    job = harness.job(job_id)
    assert job["result_hold_until"] is None, "an abandoned run has no official result to wait for"


# --- The clip on air no longer matches ---


def test_the_delivered_clip_remembers_its_abort_text(harness):
    # Arrange + act: an abandoned run rendered and delivered.
    master = enroll_master(harness, FEATURES_NOW)
    job_id = ready_man_job(harness, master, **ABORTED)
    deliver_as_drawn(harness, master, job_id)

    # Assert: the version's inputs carry the text, and nothing differs.
    job = harness.job(job_id)
    inputs = job["clip_versions"][0]["render_inputs"]
    assert inputs["pass_abort"] == {"mark_s": ABORT_MARK_S, "text": DEFAULT_TEXT}, (
        "the worker's report is kept with the clip"
    )
    assert changed_inputs(harness, job_id) == [], "the clip matches the review"


def test_moving_the_abort_mark_flags_the_clip(harness):
    # Arrange: an abandoned run delivered with its mark at 4.25 s.
    master = enroll_master(harness, FEATURES_NOW)
    job_id = ready_man_job(harness, master, **ABORTED)
    deliver_as_drawn(harness, master, job_id)

    # Act: the reviewer moves the mark to 5.0 s and saves.
    edit_review(harness, job_id, abort_mark_s=5.0)

    # Assert: the text moved, and so did where the clock stops.
    changed = changed_inputs(harness, job_id)
    assert "abort" in changed, "the abort text now starts elsewhere"
    assert "clock" in changed, "and the clock stops elsewhere"


def test_marking_a_delivered_run_as_abandoned_flags_the_clip(harness):
    # Arrange: car 26's run delivered as a run like any other.
    master = enroll_master(harness, FEATURES_NOW)
    job_id = ready_man_job(harness, master)
    deliver_as_drawn(harness, master, job_id)

    # Act: the reviewer realises the car broke down, ticks the box and marks it.
    edit_review(harness, job_id, **ABORTED)

    # Assert: the text would be added, the result line removed, the clock changed.
    changed = changed_inputs(harness, job_id)
    assert {"abort", "pass_result", "clock"} <= set(changed), "all three differ on screen"


def test_changing_the_provas_text_flags_the_clip(harness):
    # Arrange: an abandoned run delivered with "NÃO CONCLUIU".
    master = enroll_master(harness, FEATURES_NOW)
    job_id = ready_man_job(harness, master, **ABORTED)
    deliver_as_drawn(harness, master, job_id)

    # Act: the admin changes Manobrabilidade's text in Settings.
    saved = save_config(harness, manobrabilidade_config_text(abort_text="Abandonou"))

    # Assert: only the abort text differs.
    assert saved.status_code == 200, saved.text
    assert changed_inputs(harness, job_id) == ["abort"], "the clip says another text"


def test_reprocessing_renders_the_abort_text_again(harness):
    # Arrange: an abandoned run delivered, then its mark moved.
    master = enroll_master(harness, FEATURES_NOW)
    job_id = ready_man_job(harness, master, **ABORTED)
    deliver_as_drawn(harness, master, job_id)

    # Act: "Salvar e reprocessar" with the mark at 5.0 s, and the master claims again.
    edit_review(harness, job_id, action="reprocess", abort_mark_s=5.0)
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the box and the new mark were kept and reach the new render.
    assert task["pass_abort"] == {"mark_s": 5.0, "text": DEFAULT_TEXT}, "the reprocess keeps it"
    assert task["pass_clock"]["official_units"] == 35, "the clock now stops on 3,5 s"
