"""A delivered clip whose result would now start elsewhere is out of date (LIVESTACK-75).

What this module is for: every clip version remembers what it was
rendered from (its render inputs, design §25), and the job page warns
when a render now would look different ("desatualizado"). Where the
result line starts is one of those inputs now
(`RenderInputs.pass_result_start_s`): moving the "Resultado" mark, moving
the cut-out in the "N s before the end" mode, or switching the prova's
mode makes the clip on air out of date, **when the start actually moves**.

What these tests prove, through a real orchestrator, a 0.10.0 master that
reports what it drew and a studio that receives the clip: the version
keeps the start as drawn; each of those changes lists `result_start`; a
change that lands on the same moment (within half a millisecond, or a
start at the cut-in, which is the whole clip on screen) flags nothing; a
clip from a worker before 0.10.0 (no start reported, the whole clip) is
not flagged by the upgrade; the orchestrator's own snapshot keeps the
start when the worker reports nothing.

What they do not cover: the pt-BR sentences (tests/review_ui/
test_result_from_time_page.py) and the result hold, which is unchanged.
"""

import hashlib

from orchestrator.testing.scenarios import SAMPLE_CLIP, claim_ok
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.result_from_time_data import (
    FROM_MARK_CONFIG_TEXT,
    LAST_3_S_CONFIG_TEXT,
    WHOLE_CLIP_CONFIG_TEXT,
    save_config,
    st1_job,
)
from tests.orchestrator.test_pass_results_render import enroll_master
from tests.orchestrator.test_render_inputs import edit_review, report_inputs
from tests.orchestrator.test_result_from_time_render import FEATURES_0_10_0


def delivered_clip(harness, config_text: str, *, report_start: bool = True, **review) -> str:
    """Car 14's Suspensão 1 clip, cut 0.5–9.5 s, rendered and on air; its job id.

    The master reports what it drew as a 0.10.0 worker does (the line and
    where it started); `report_start=False` leaves the start out, as a
    worker before 0.10.0 would (such a worker only ever got whole-clip
    results). The studio then receives the clip.
    """
    master = enroll_master(harness, FEATURES_0_10_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = st1_job(harness, config_text, worker=master)
    edit_review(harness, job_id, action="ready", cut_in_s=0.5, cut_out_s=9.5, **review)
    lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)
    sha256 = hashlib.sha256(SAMPLE_CLIP).hexdigest()
    drawn = {"pass_result_text": task["pass_result_text"]}
    if report_start:
        drawn["pass_result_start_s"] = task["pass_result_start_s"]
    reported = report_inputs(harness, master, job_id, lease_id, task, sha256, **drawn)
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
    return job_id


def changed_inputs(harness, job_id) -> list[str]:
    """The inputs the job page would list as changed since the clip on air."""
    return harness.job(job_id)["clip_inputs"]["changed"]


def test_the_clip_remembers_where_its_result_started(harness):
    # Arrange and act: a clip rendered with the result from the mark at 6.2 s.
    job_id = delivered_clip(harness, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2)

    # Assert: the version's inputs hold the start, and nothing differs now.
    inputs = harness.job(job_id)["clip_inputs"]
    assert inputs["clip"]["pass_result_start_s"] == 6.2, "the start as drawn"
    assert inputs["now"]["pass_result_start_s"] == 6.2, "a render now would start there too"
    assert inputs["changed"] == [], "a clip just made matches the review"


def test_moving_the_mark_flags_the_result_start(harness):
    # Arrange: the clip on air, its result from 6.2 s.
    job_id = delivered_clip(harness, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2)

    # Act: the reviewer moves the mark to 7.0 s and saves.
    edit_review(harness, job_id, result_mark_s=7.0)

    # Assert: only where the result starts changed.
    assert changed_inputs(harness, job_id) == ["result_start"], "the moved mark must flag it"
    now = harness.job(job_id)["clip_inputs"]["now"]
    assert now["pass_result_start_s"] == 7.0, "a reprocess would start the result at 7.0 s"


def test_removing_the_mark_flags_the_result_start(harness):
    # Arrange: the clip on air, its result from 6.2 s.
    job_id = delivered_clip(harness, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2)

    # Act: the reviewer clears the mark ("Limpar") and saves.
    edit_review(harness, job_id, clear_result_mark=True)

    # Assert: a render now would show it on the whole clip: flagged.
    assert changed_inputs(harness, job_id) == ["result_start"], "the whole clip is a change"
    assert harness.job(job_id)["clip_inputs"]["now"]["pass_result_start_s"] is None, "no start"


def test_a_mark_moved_by_less_than_half_a_millisecond_flags_nothing(harness):
    # Arrange: the clip on air, its result from 6.2 s.
    job_id = delivered_clip(harness, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2)

    # Act: the same mark saved again a hair off (a float round trip).
    edit_review(harness, job_id, result_mark_s=6.2004)

    # Assert: the same moment on screen, so not out of date.
    assert changed_inputs(harness, job_id) == [], "a sub-millisecond change is the same mark"


def test_in_the_end_mode_moving_the_cut_out_flags_the_cut_and_the_start(harness):
    # Arrange: the clip on air, cut at 9.5 s, its result from 6.5 s.
    job_id = delivered_clip(harness, LAST_3_S_CONFIG_TEXT)

    # Act: the reviewer moves the cut-out to 10.0 s and saves.
    edit_review(harness, job_id, cut_out_s=10.0)

    # Assert: the cut changed, and with it where the result starts (7.0 s).
    assert changed_inputs(harness, job_id) == ["cut", "result_start"], "both must be flagged"


def test_switching_the_mode_flags_a_clip_whose_start_moves(harness):
    # Arrange: a clip with its result from the mark at 4.0 s (3 s before the
    # 9.5 s cut-out would be 6.5 s).
    job_id = delivered_clip(harness, FROM_MARK_CONFIG_TEXT, result_mark_s=4.0)

    # Act: the admin switches ST1 to "the last 3 s".
    save_config(harness, LAST_3_S_CONFIG_TEXT)

    # Assert: the result would now come in elsewhere: only that is flagged.
    assert changed_inputs(harness, job_id) == ["result_start"], "a different start must flag it"


def test_switching_the_mode_flags_nothing_when_the_start_is_the_same(harness):
    # Arrange: a clip from a mark at 6.5 s, exactly 3 s before its 9.5 s cut-out.
    job_id = delivered_clip(harness, FROM_MARK_CONFIG_TEXT, result_mark_s=6.5)

    # Act: the admin switches ST1 to "the last 3 s".
    save_config(harness, LAST_3_S_CONFIG_TEXT)

    # Assert: the clip would look the same, so it is not out of date.
    assert changed_inputs(harness, job_id) == [], "the same start changes nothing on screen"


def test_switching_to_the_whole_clip_flags_a_clip_with_a_start(harness):
    # Arrange: a clip with its result for the last 3 s.
    job_id = delivered_clip(harness, LAST_3_S_CONFIG_TEXT)

    # Act: the admin takes the key out: the whole clip again.
    save_config(harness, WHOLE_CLIP_CONFIG_TEXT)

    # Assert: a render now would show the result from the first frame.
    assert changed_inputs(harness, job_id) == ["result_start"], "the whole clip is a change"


def test_a_mark_before_the_cut_in_is_the_whole_clip_on_screen(harness):
    # Arrange: a clip with its result on the whole clip (no mode).
    job_id = delivered_clip(harness, WHOLE_CLIP_CONFIG_TEXT)

    # Act: the admin switches ST1 to the mark mode, and the reviewer marks
    # 0.2 s, before the clip's 0.5 s cut-in.
    save_config(harness, FROM_MARK_CONFIG_TEXT)
    edit_review(harness, job_id, result_mark_s=0.2)

    # Assert: the result is still on from the clip's first frame: no change.
    assert changed_inputs(harness, job_id) == [], "a start before the cut-in is the whole clip"


def test_a_clip_from_a_worker_before_0_10_0_is_not_flagged_by_the_upgrade(harness):
    # Arrange and act: a whole-clip result rendered and reported by a worker
    # that knows nothing of starts (it leaves the key out).
    job_id = delivered_clip(harness, WHOLE_CLIP_CONFIG_TEXT, report_start=False)

    # Assert: no start on record means the whole clip, which is what it drew.
    inputs = harness.job(job_id)["clip_inputs"]
    assert inputs["clip"]["pass_result_start_s"] is None, "nothing reported, the whole clip"
    assert inputs["changed"] == [], "the clip matches the review"


def test_without_a_report_the_claim_snapshot_keeps_the_start(harness):
    # Arrange: car 14's job marked at 6.2 s, claimed by a 0.10.0 master.
    master = enroll_master(harness, FEATURES_0_10_0)
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT, worker=master)
    edit_review(harness, job_id, action="ready", cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Act: the master claims the render (the orchestrator snapshots the task).
    claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the snapshot holds the start the task carried.
    with harness.context.database.transaction() as connection:
        row = connection.execute(
            "SELECT claimed_render_inputs_json FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
    assert '"pass_result_start_s":6.2' in row["claimed_render_inputs_json"], (
        "the claim snapshot must keep where the result starts"
    )
