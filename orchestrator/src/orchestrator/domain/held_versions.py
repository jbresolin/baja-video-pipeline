""" "Marcar para revisão antes de publicar": a version kept for review, then published or dropped.

LIVESTACK-92, design §55. With the toggle on (jobs.hold_for_review, saved
with "Pronto" or "Salvar e reprocessar"):

1. the render is offered as usual, but always with delivery through the
   outbox (task_rules.delivery_plan), so the worker never pushes it to
   the studio;
2. when the clip reaches the outbox it is recorded as a version as
   always, and marked held (clip_archive.hold_new_version_if_wanted). The job is
   `uploaded`, and the studio is not offered it (task_rules._evaluate_deliver);
3. the reviewer watches it (the outbox copy, through Caddy's reviewer
   download path) and then:
   * "Publicar" (publish_held_version): the studio may take it now, exactly
     as a normal version. If the outbox copy is gone, the copy the master
     archived is brought back first (kept_copy_return.py); if that is gone
     too, nothing changes and the reviewer is told (409 kept_copy_missing);
   * "Descartar esta versão" (drop_held_version): the version is removed,
     and the job goes back to where it was before it: the previous version
     current again, untouched on air, or the review queue when there was
     none.

A held version's copies: the VPS outbox (kept while the job is
`uploaded`), the master's archive (it archives every version), and the
rendering worker's kept clip until the master has it. So the rendering
PC can go away without losing it.
"""

import sqlite3
from datetime import datetime

from orchestrator.context import OrchestratorContext
from orchestrator.db.database import to_db_time
from orchestrator.domain.job_view import load_job, require_job_row
from orchestrator.domain.kept_copy_return import start_kept_copy_return
from orchestrator.domain.transitions import CLEARED_CLIP_COLUMNS, move_job, revoke_job_leases
from orchestrator.domain.version_actions import (
    clip_columns_for_version,
    kept_copy_missing,
    require_expected_version,
    restored_review_columns,
)
from orchestrator.domain.version_history import (
    has_kept_copy,
    held_version_row,
    previous_live_version_row,
    was_delivered,
)
from orchestrator.errors import ApiError
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.storage import delete_file_and_partials
from shared.models import (
    ErrorCode,
    Job,
    JobState,
    TaskKind,
    VersionActionRequest,
    VersionRemoval,
)


def drop_held_version_on_the_way_out(
    connection: sqlite3.Connection, job_row: sqlite3.Row, reviewer: str, now: datetime
) -> None:
    """A reprocess or discard of a job whose current version is held: that version is dropped.

    It never reached the studio, so nothing is withdrawn; it stays in the
    history as "removed" instead of waiting for a "Publicar" forever.
    """
    held = held_version_row(connection, job_row)
    if held is not None:
        _mark_dropped(connection, job_row["id"], held, reviewer, now)


def publish_held_version(
    context: OrchestratorContext, reviewer: str, job_id: str, request: VersionActionRequest
) -> Job:
    """POST /jobs/{id}/publish-held-version: the studio may take the held version now."""
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = require_job_row(connection, job_id)
        require_expected_version(job_row, request)
        held = _require_held(connection, job_row)
        outbox_has_it = context.layout.outbox_path(job_id).exists()
        if not outbox_has_it and not has_kept_copy(connection, held):
            raise kept_copy_missing(held["version"])
        clips_repo.update_version(
            connection,
            job_id,
            held["version"],
            {"published_at": to_db_time(now), "published_by": reviewer},
        )
        actor = events_repo.reviewer_actor(reviewer)
        if not outbox_has_it:
            # The VPS copy is gone (never expected while held): the kept
            # copy comes back to the outbox first, then the studio takes it.
            start_kept_copy_return(context.layout, connection, job_id, now, actor)
        jobs_repo.update_job(connection, job_id, now, {}, bump_version=True)
        events_repo.record_event(
            connection,
            now,
            actor=actor,
            kind="version_published",
            job_id=job_id,
            reason=f"version {held['version']} released to the studio after review",
        )
        return load_job(connection, job_id, context.layout, now)


def drop_held_version(
    context: OrchestratorContext, reviewer: str, job_id: str, request: VersionActionRequest
) -> Job:
    """POST /jobs/{id}/drop-held-version: "Descartar esta versão"; the job goes back."""
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = require_job_row(connection, job_id)
        require_expected_version(job_row, request)
        held = _require_held(connection, job_row)
        actor = events_repo.reviewer_actor(reviewer)
        revoke_job_leases(
            connection, job_id, now, actor=actor, reason="held version dropped",
            kinds={TaskKind.DELIVER, TaskKind.UPLOAD_CLIP},
        )  # fmt: skip
        # The held copy leaves the VPS; the master's archive keeps its own.
        delete_file_and_partials(context.layout.outbox_path(job_id))
        _mark_dropped(connection, job_id, held, reviewer, now)
        previous = previous_live_version_row(connection, job_id, held["version"])
        if previous is None:
            _back_to_the_review_queue(connection, job_row, now, actor)
        else:
            _back_to_the_previous_version(context, connection, job_row, previous, now, actor)
        return load_job(connection, job_id, context.layout, now)


def _require_held(connection: sqlite3.Connection, job_row: sqlite3.Row) -> sqlite3.Row:
    held = held_version_row(connection, job_row)
    if held is None:
        raise ApiError(409, ErrorCode.CONFLICT, "this job has no clip version held for review")
    return held


def _mark_dropped(
    connection: sqlite3.Connection,
    job_id: str,
    version_row: sqlite3.Row,
    reviewer: str,
    now: datetime,
) -> None:
    clips_repo.update_version(
        connection,
        job_id,
        version_row["version"],
        {
            "removed_at": to_db_time(now),
            "removed_by": reviewer,
            "removal": str(VersionRemoval.DROPPED),
        },
    )
    events_repo.record_event(
        connection,
        now,
        actor=events_repo.reviewer_actor(reviewer),
        kind="version_dropped",
        job_id=job_id,
        reason=f"version {version_row['version']} dropped without being published",
    )


def _back_to_the_review_queue(
    connection: sqlite3.Connection, job_row: sqlite3.Row, now: datetime, actor: str
) -> None:
    """The dropped version was the first rendering: the reviewer starts again from review."""
    move_job(
        connection,
        job_row,
        JobState.AWAITING_REVIEW,
        now,
        actor=actor,
        reason="held version dropped; no earlier version",
        changes={**CLEARED_CLIP_COLUMNS, "finished_at": None},
        bump_version=True,
    )


def _back_to_the_previous_version(
    context: OrchestratorContext,
    connection: sqlite3.Connection,
    job_row: sqlite3.Row,
    previous: sqlite3.Row,
    now: datetime,
    actor: str,
) -> None:
    """The version before the dropped one is current again, with the review that made it.

    It normally is in the studio, untouched (the held one never got
    there): the job is simply done again. One that never reached the
    studio (a reprocess came before its delivery) is delivered now from
    its kept copy, as after a roll back.
    """
    job_id = job_row["id"]
    review = restored_review_columns(previous)
    reviewed_job = {**dict(job_row), **review}
    if was_delivered(previous) or not has_kept_copy(connection, previous):
        columns = clip_columns_for_version(connection, reviewed_job, previous, for_delivery=False)
        move_job(
            connection,
            job_row,
            JobState.DONE,
            now,
            actor=actor,
            reason=f"held version dropped; version {previous['version']} stays on air",
            changes={**review, **columns},
            bump_version=True,
        )
        return
    columns = clip_columns_for_version(connection, reviewed_job, previous, for_delivery=True)
    jobs_repo.update_job(connection, job_id, now, {**review, **columns}, bump_version=True)
    start_kept_copy_return(context.layout, connection, job_id, now, actor)
