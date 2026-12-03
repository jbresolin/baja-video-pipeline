"""Where a job's result line starts in the clip (LIVESTACK-75).

    the prova's `result` block (Settings) ─┐
      seconds_before_end, or from_mark     │
    the job's cuts and duration            ├─► result_start_for_job ─► PassResult.result_start_s
    the job's "Resultado" mark             ┘                 (and ProcessTask.pass_result_start_s)

For a prova without a clock the result pill was on for the whole clip. It
may now appear later, in raw-video seconds:

* `seconds_before_end` (N): the last N seconds of the cut clip, the
  speed's rule (shared.pass_clock.start_before_clip_end, design §42):
  the cut-out (or the video's duration without one) minus N, rounded
  down to the millisecond, never before the cut-in;
* `from_mark`: the reviewer's "Resultado" mark (jobs.result_mark_s), the
  frame where the car crossed the line or got stuck. **No mark: the whole
  clip, as before**, and the job page says so;
* neither: the whole clip.

None means "the whole clip": the render then draws the result in the
still lower third, exactly as before this existed, and any worker can do
that. A start sends the render to a worker that declared the render
feature `result_from_time` (installer 0.10.0).
"""

from typing import Any

from orchestrator.domain.pass_results_config_result_start import ResultStartSpec
from shared.pass_clock import start_before_clip_end


def result_start_for_job(job_row: Any, spec: ResultStartSpec) -> float | None:
    """Where the result line starts, in raw-video seconds; None = the whole clip.

    `job_row` is a jobs row, or a dict of its columns (the pass preview
    puts unsaved values in). In the end mode with no cut-out and no
    duration (a raw no holder has probed yet) there is no end to count
    from, so the whole clip too; a render always has its cut-out.
    """
    if spec.seconds_before_end is not None:
        return start_before_clip_end(
            cut_in_s=job_row["cut_in_s"],
            cut_out_s=job_row["cut_out_s"],
            duration_s=job_row["duration_s"],
            seconds_before_end=spec.seconds_before_end,
        )
    if spec.from_mark:
        return job_row["result_mark_s"]
    return None
