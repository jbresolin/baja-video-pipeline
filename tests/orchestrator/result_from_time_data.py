"""The configurations and jobs the "result line from a moment" tests use (LIVESTACK-75).

What this module is for: a prova without a clock may now say when its
result line appears in the clip, in its `result` block:

* `"from_mark": true`: from the reviewer's "Resultado" mark (the frame
  where the car crossed the line or got stuck);
* `"seconds_before_end": 3`: for the last 3 seconds of the cut clip.

The brief's two examples are built here from the existing test data:
Suspensão 1 with a mark (tests/orchestrator/suspensao_data.py: car 14's
first attempt is "SIM (1 )", shown as "Passou · 1 cone"), and Suspensão 1
with the last 3 seconds. Every test video is 12 s long (the harness's
probe report), so "no cut-out" means a clip that ends at 12 s.
"""

import copy
import json

from orchestrator.domain.pass_results_fetch import poll_due_tables
from tests.orchestrator.suspensao_data import (
    SUSPENSAO_CONFIG,
    set_up_suspensao,
    suspensao_job_in_review,
)

# Car 14's first attempt at obstacle 1, as the line shows it.
ST1_LINE = "Passou · 1 cone"
# The length of every test video (the harness's probe report).
VIDEO_DURATION_S = 12.0


def suspensao_config_text(**result_keys) -> str:
    """The Suspensão configuration with `result_keys` added to ST1's result block.

    suspensao_config_text(from_mark=True) is the brief's "Suspensão with a
    mark"; suspensao_config_text(seconds_before_end=3) its "last 3 s".
    Nothing given: ST1 as on main, its result on the whole clip.
    """
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    config["provas"]["ST1"]["result"].update(result_keys)
    return json.dumps(config, ensure_ascii=False, indent=2)


FROM_MARK_CONFIG_TEXT = suspensao_config_text(from_mark=True)
LAST_3_S_CONFIG_TEXT = suspensao_config_text(seconds_before_end=3)
WHOLE_CLIP_CONFIG_TEXT = suspensao_config_text()


def st1_job(harness, config_text: str, *, worker=None, car: int = 14, passagem: int = 1) -> str:
    """Car 14's first "Suspensão 1" attempt in review, ST1 configured so, the table fetched.

    No cuts are saved yet ("Salvar" leaves empty cuts empty).
    """
    set_up_suspensao(harness, config_text=config_text)
    job_id = suspensao_job_in_review(harness, obstacle=1, car=car, passagem=passagem, worker=worker)
    poll_due_tables(harness.context)
    return job_id


def save_config(harness, config_text: str) -> None:
    """The admin saves this configuration on the Settings page (a mode changed mid-event)."""
    saved = harness.client.put(
        "/admin/pass-results/config",
        json={"config_text": config_text},
        auth=harness.admin_auth,
    )
    assert saved.status_code == 200, saved.text
