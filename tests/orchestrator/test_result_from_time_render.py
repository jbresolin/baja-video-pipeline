"""The render task carries where the result starts, and only 0.10.0 workers get it (LIVESTACK-75).

What this module is for: when a prova's result line starts at a moment
of the clip (the "Resultado" mark, or N seconds before the end), the
process task carries that moment next to the line
(`ProcessTask.pass_result_start_s`, raw-video seconds), and the worker
lays the result pill on from that frame. A worker before 0.10.0 would
not know the field and would show the result on the whole clip, giving
the outcome away; so such a task needs the new render feature
`result_from_time`, and only workers that declared it are offered it.
A result on the whole clip (no mode, or no mark yet) carries no start and
still goes to any worker that draws result lines.

What these tests prove, through a real orchestrator with the real
Suspensão table: the task's start in the mark mode and in the end mode,
with the feature; no start and no feature without a mark, without a
mode, without a line (toggle off, no result yet); a 0.9.0 worker is
neither offered nor allowed to claim such a render, and the job says it
waits for a 0.10.0 PC.

What they do not cover: the start's arithmetic (test_result_from_time_job.py),
the worker's drawing (tests/worker/test_result_from_time_*.py).
"""

import pytest

from orchestrator.background.sweepers import expire_leases_once
from orchestrator.domain.render_features import NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME
from orchestrator.testing.scenarios import ask_next, claim, claim_ok
from shared.models import TaskKind
from tests.orchestrator.general_video_data import FEATURES_0_9_0
from tests.orchestrator.result_from_time_data import (
    FROM_MARK_CONFIG_TEXT,
    LAST_3_S_CONFIG_TEXT,
    ST1_LINE,
    WHOLE_CLIP_CONFIG_TEXT,
    st1_job,
)
from tests.orchestrator.test_pass_results_render import enroll_master
from tests.orchestrator.test_render_inputs import edit_review

# What a 0.10.0 worker declares (the ones these tests need).
FEATURES_0_10_0 = [*FEATURES_0_9_0, "result_from_time"]
RESULT_FROM_TIME = "result_from_time"


def ready_st1_job(harness, master, config_text: str, **review) -> str:
    """Car 14's Suspensão 1 job, ST1 configured so, cut 0.5–9.5 s and made ready."""
    job_id = st1_job(harness, config_text, worker=master)
    edit_review(harness, job_id, action="ready", cut_in_s=0.5, cut_out_s=9.5, **review)
    return job_id


def test_the_task_carries_the_mark_and_needs_the_new_feature(harness):
    # Arrange: a 0.10.0 master holding car 14's job, marked at 6.2 s, ready.
    master = enroll_master(harness, FEATURES_0_10_0)
    job_id = ready_st1_job(harness, master, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2)

    # Act: the master claims the render.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the line, where it starts, and the feature that draws it so.
    assert task["pass_result_text"] == ST1_LINE, "the task carries the line"
    assert task["pass_result_start_s"] == 6.2, "and the moment it appears, in raw seconds"
    assert RESULT_FROM_TIME in task["required_render_features"], "only 0.10.0 may draw it"
    assert task["pass_clock"] is None, "a prova with a start never has a clock"


def test_the_task_carries_the_start_n_seconds_before_the_cut_out(harness):
    # Arrange: a 0.10.0 master, ST1 in the end mode, the job cut 0.5–9.5 s.
    master = enroll_master(harness, FEATURES_0_10_0)
    job_id = ready_st1_job(harness, master, LAST_3_S_CONFIG_TEXT)

    # Act: the master claims the render.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: 9.5 − 3 = 6.5 s, and the new feature.
    assert task["pass_result_start_s"] == 6.5, "3 s before the cut-out"
    assert RESULT_FROM_TIME in task["required_render_features"], "only 0.10.0 may draw it"


def test_a_worker_before_0_10_0_is_not_offered_a_result_with_a_start(harness):
    # Arrange: a 0.9.0 master holding car 14's job, marked at 6.2 s, ready.
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = ready_st1_job(harness, master, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2)

    # Act: it asks for work, tries to claim the render anyway, and the
    # sweeper (every 5 s) works out why the job is waiting.
    offered = ask_next(harness, master, [TaskKind.PROCESS])
    refused = claim(harness, master, job_id, TaskKind.PROCESS)
    expire_leases_once(harness.context)

    # Assert: no offer, the claim refused, and the job asks for 0.10.0.
    assert offered is None, "a 0.9.0 worker would show the result on the whole clip"
    assert refused.status_code == 409, "so it may not claim it either"
    assert RESULT_FROM_TIME in refused.json()["error"]["message"], "the refusal names it"
    waiting = harness.job(job_id)["waiting_reason"]
    assert waiting == NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME, "the job must ask for 0.10.0"


# Each row: the configuration, the review fields, and why the row exists.
WHOLE_CLIP_CASES = [
    # The mark mode with no mark: the whole clip, as before.
    pytest.param(FROM_MARK_CONFIG_TEXT, {}, id="mark-mode-nothing-marked"),
    # Neither key in the configuration: the whole clip, even with a mark sent.
    pytest.param(WHOLE_CLIP_CONFIG_TEXT, {"result_mark_s": 6.2}, id="no-mode"),
]


@pytest.mark.parametrize(("config_text", "review"), WHOLE_CLIP_CASES)
def test_a_result_on_the_whole_clip_goes_to_a_0_9_0_worker_as_before(harness, config_text, review):
    # Arrange: a 0.9.0 master and a ready job whose result is on the whole clip.
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = ready_st1_job(harness, master, config_text, **review)

    # Act: the 0.9.0 master claims it.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the line with no start, and nothing new needed.
    assert task["pass_result_text"] == ST1_LINE, "the line is drawn"
    assert task["pass_result_start_s"] is None, "no start: the whole clip"
    assert RESULT_FROM_TIME not in task["required_render_features"], (
        "any worker that draws result lines can render it"
    )


def test_a_start_without_a_line_needs_nothing_new(harness):
    # Arrange: a 0.9.0 master; car 14's job marked at 6.2 s with
    # "Mostrar resultado da passagem" turned off.
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = ready_st1_job(
        harness, master, FROM_MARK_CONFIG_TEXT, result_mark_s=6.2, show_pass_result=False
    )

    # Act: the 0.9.0 master claims it.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: no line, so no start and no feature: the mark alone asks for nothing.
    assert task["pass_result_text"] is None, "the reviewer turned the result off"
    assert task["pass_result_start_s"] is None, "no line, no start"
    assert RESULT_FROM_TIME not in task["required_render_features"], "nothing new to draw"


def test_a_result_not_published_yet_carries_no_start(harness):
    # Arrange: a 0.9.0 master; car 1's job (no attempt entered yet), marked at 6.2 s.
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT, worker=master, car=1, passagem=1)
    edit_review(harness, job_id, action="ready", cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Act: the 0.9.0 master claims it.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: nothing to draw yet, so nothing to start (the outdated flag
    # tells the reviewer when the attempt arrives).
    assert task["pass_result_text"] is None, "no result yet"
    assert task["pass_result_start_s"] is None, "so no start"
    assert RESULT_FROM_TIME not in task["required_render_features"], "and no feature"
