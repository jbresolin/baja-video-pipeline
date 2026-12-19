"""A run that was not completed: the abort text in the clip (LIVESTACK-91, design §54).

    the prova's `abort_text` (Settings)     ─┐
    the job's "Não concluiu" and its mark   ─┼─► pass_abort_for_job ─► Job.pass_abort
    whether the clip has a clock            ─┘          │
                                                        └─► .render: what a process task
                                                            draws (ProcessTask.pass_abort)

Any prova in the pass-results configuration offers "Não concluiu" (it has
a result line or a clock, so it is a prova whose runs get an official
outcome). A general video never does. An abandoned run then shows, from
the reviewer's abort mark to the end of the clip, the prova's abort text:
in the clock's place when the clip has a clock (which stops at the mark,
domain/pass_clock.py), else in the result line's place (for a prova
without a clock this is the brief's conservative default, a decision
left to João). The
result line itself is never drawn for such a run (pass_results.render_text).

Like the result and the clock, the job page, the render task, the render
features and the "clip no longer matches" check all come through here.
"""

import sqlite3
from typing import Any

from orchestrator.domain.pass_clock import pass_clock_for_job
from orchestrator.domain.pass_results import api_prova_id, current_config
from shared.models import AbortPlace, PassAbort, PassClock, RenderAbort


def pass_abort_for_job(
    connection: sqlite3.Connection, job_row: Any, clock: PassClock | None = None
) -> PassAbort:
    """Job.pass_abort: whether the prova offers it, its text, where it goes, what a render draws.

    `job_row` is a jobs row, or a dict of its columns. `clock` is the job's
    Job.pass_clock when the caller already has it (it decides the place).
    """
    if job_row["general_video"]:
        return PassAbort()
    prova_config = current_config(connection).for_prova(api_prova_id(connection, job_row["prova"]))
    if prova_config is None:
        return PassAbort()
    if clock is None:
        clock = pass_clock_for_job(connection, job_row)
    aborted = bool(job_row["run_aborted"])
    mark = job_row["abort_mark_s"]
    render = None
    if aborted and mark is not None:
        render = RenderAbort(mark_s=mark, text=prova_config.abort_text)
    return PassAbort(
        configured=True,
        aborted=aborted,
        abort_mark_s=mark,
        text=prova_config.abort_text,
        place=abort_place(clock),
        render=render,
    )


def abort_place(clock: PassClock) -> AbortPlace:
    """The clock's place when the clip has a clock to stop, else the result line's.

    "Has a clock" is the prova's clock block with "Mostrar cronômetro" on
    and the largada marked: exactly when the clock would be drawn once the
    abort mark is set.
    """
    clip_has_a_clock = clock.configured and clock.show and clock.largada_s is not None
    return AbortPlace.CLOCK if clip_has_a_clock else AbortPlace.RESULT_LINE


def abort_for_render(connection: sqlite3.Connection, job_row: Any) -> RenderAbort | None:
    """ProcessTask.pass_abort for this job now (None = a run like any other)."""
    return pass_abort_for_job(connection, job_row).render


def needs_abort_mark(connection: sqlite3.Connection, job_row: Any) -> bool:
    """True when the job is marked "Não concluiu" for a prova that offers it, with no mark.

    "Pronto" and "Salvar e reprocessar" refuse then: the clip would have
    neither the official result nor the abort text.
    """
    abort = pass_abort_for_job(connection, job_row)
    return abort.configured and abort.aborted and abort.abort_mark_s is None
