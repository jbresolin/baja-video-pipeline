"""The provas, jobs and workers the "Não concluiu" tests use (LIVESTACK-91).

What this module is for: a run that was abandoned (the car broke down or
left the track) has no official time. The reviewer ticks "Não concluiu" on
the job page and marks the moment of the abandonment. The tests need two
kinds of prova, both already used by earlier tests with real results data:

* **Manobrabilidade**, a prova *with a clock* (tests/orchestrator/
  pass_results_data.py): car 26's second run took 66 s, so its clock
  normally freezes on "66,0". For an abandoned run it stops at the abort
  mark instead, and "NÃO CONCLUIU" takes its place.
* **Suspensão 1**, a prova *without a clock* (tests/orchestrator/
  suspensao_data.py): car 14's first attempt is "Passou · 1 cone". For an
  abandoned run the abort text goes in the result line's place.

Every test video is 12 s long (the harness's probe report). The marks
below are inside it: largada at 1.5 s, abandonment at 4.25 s.
"""

import copy
import json

from orchestrator.domain.pass_results_fetch import poll_due_tables
from tests.orchestrator.general_video_data import FEATURES_0_9_0
from tests.orchestrator.pass_results_data import (
    MANOBRABILIDADE_CONFIG,
    job_in_review,
    set_up_manobrabilidade,
)
from tests.orchestrator.suspensao_data import (
    SUSPENSAO_CONFIG,
    set_up_suspensao,
    suspensao_job_in_review,
)

# The render feature a worker of this release declares for it.
ABORTED_RUN = "aborted_run"
# What a worker declared before this release (0.10.0 added result_from_time,
# 0.12.0 the layout engine; nothing these tests need came after).
FEATURES_BEFORE = [*FEATURES_0_9_0, "result_from_time", "layout_engine_1"]
# What a worker of this release declares.
FEATURES_NOW = [*FEATURES_BEFORE, ABORTED_RUN]

# The text when the prova does not set one.
DEFAULT_TEXT = "NÃO CONCLUIU"
# Where the car took off, and where it broke down (raw-video seconds).
LARGADA_S = 1.5
ABORT_MARK_S = 4.25
# The clock at the abort mark: 4.25 − 1.5 = 2.75 s, shown with one decimal
# and rounded down like a running clock: "2,7", 27 units.
UNITS_AT_THE_ABORT = 27


def manobrabilidade_config_text(**prova_keys) -> str:
    """The Manobrabilidade configuration with `prova_keys` added to MAN (e.g. abort_text)."""
    config = copy.deepcopy(MANOBRABILIDADE_CONFIG)
    config["provas"]["MAN"].update(prova_keys)
    return json.dumps(config, ensure_ascii=False, indent=2)


def suspensao_config_text(**st1_keys) -> str:
    """The Suspensão configuration with `st1_keys` added to ST1 (e.g. abort_text)."""
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    config["provas"]["ST1"].update(st1_keys)
    return json.dumps(config, ensure_ascii=False, indent=2)


def man_job(harness, *, worker=None, config_text: str | None = None) -> str:
    """Car 26's second Manobrabilidade run in review, the table fetched (a prova with a clock)."""
    set_up_manobrabilidade(harness, config_text=config_text or manobrabilidade_config_text())
    job_id = job_in_review(harness, car=26, passagem=2, worker=worker)
    poll_due_tables(harness.context)
    return job_id


def st1_job(harness, *, worker=None, config_text: str | None = None) -> str:
    """Car 14's first Suspensão 1 attempt in review, the table fetched (no clock)."""
    set_up_suspensao(harness, config_text=config_text or suspensao_config_text())
    job_id = suspensao_job_in_review(harness, obstacle=1, car=14, passagem=1, worker=worker)
    poll_due_tables(harness.context)
    return job_id


def save_review(harness, job_id, action: str = "save", **fields):
    """A reviewer's PATCH, as the job page sends it; the answer, whatever it is."""
    body = {"action": action, "expected_version": harness.job(job_id)["version"], **fields}
    return harness.client.patch(f"/jobs/{job_id}/review", json=body, auth=harness.reviewer_auth)
