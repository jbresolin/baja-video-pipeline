"""Taking a discarded video's clip back from the studio (LIVESTACK-90, design §51).

A reviewer may discard a video whose clip was already delivered. The
orchestrator cannot touch the studio PC's folder, so it asks the studio:

0. **Before the discard** the reviewer must have said yes to losing the
   delivered clip (`require_delivered_clip_acknowledged`).
1. **At the discard** (domain/discard.py), a job that has a clip version
   gets `clip_withdrawal_requested_at`. A clip version exists as soon as a
   clip reached the outbox or the studio, so "has a version" is how the
   orchestrator knows a clip is, or may be, in the studio.
2. **Every heartbeat of the studio** is answered with the clips still to
   withdraw: for each such job, where its versions were delivered and the
   SHA-256 of each version. The studio deletes a file only when its
   content has one of those hashes (worker/studio/withdrawal.py): the
   path may by now hold another video's clip.
3. **The studio confirms** (POST /jobs/{id}/clip-withdrawn) once nothing
   of the clip is left; `clip_withdrawn_at` is set and the job is no
   longer listed. A file held open on air is simply not confirmed yet,
   so it is asked for again on the next beat.

"Restaurar" drops the request (both columns cleared, domain/discard.py).

A clip can also arrive *after* the discard: a worker was pushing it to
the studio at that very moment. The studio's ACK is then refused as
before (409), but the clip it names is recorded and the request is opened
(again), so that late file is withdrawn too.

This module does not import domain/job_view.py or domain/render_features.py:
job_view imports this one for Job.studio_withdrawal, and render_features
reaches job_view through the review queue.
"""

import json
import sqlite3
from datetime import datetime

from orchestrator.context import OrchestratorContext
from orchestrator.db.database import from_db_time, to_db_time
from orchestrator.errors import ApiError, forbidden, not_found
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.repositories import workers as workers_repo
from shared.layout import clip_version_relative_path, unversioned_clip_relative_path
from shared.models import (
    ClipToWithdraw,
    ClipWithdrawnRequest,
    ErrorCode,
    JobState,
    JobStateResponse,
    RenderFeature,
    StudioWithdrawal,
    StudioWithdrawalState,
    WorkerRole,
)

# ReviewUpdate's field a discard of a delivered clip must carry.
ACKNOWLEDGE_FIELD = "acknowledge_delivered_clip"

# What "Restaurar" writes: no withdrawal is wanted any more.
WITHDRAWAL_COLUMNS_CLEARED = {
    "clip_withdrawal_requested_at": None,
    "clip_withdrawn_at": None,
}


def clip_may_be_in_studio(connection: sqlite3.Connection, job_id: str) -> bool:
    """True when the job has a clip version: a clip reached the outbox or the studio."""
    return len(clips_repo.list_versions(connection, job_id)) > 0


def require_delivered_clip_acknowledged(
    connection: sqlite3.Connection, job_id: str, acknowledged: bool
) -> None:
    """Refuse to discard a video whose clip may be in the studio without the say-so.

    The discard takes the clip out of the studio's list and folder, and
    what playout already loaded or aired cannot be undone. The job page
    asks the reviewer first and then sends the field; a script that does
    not know about it gets this error, which names it.
    """
    if acknowledged or not clip_may_be_in_studio(connection, job_id):
        return
    raise ApiError(
        422,
        ErrorCode.VALIDATION_ERROR,
        "this video's clip was already delivered to the studio (or is on its way):"
        " the discard removes it from the studio's list and folder, and what playout"
        f" already loaded or aired cannot be undone. Send {ACKNOWLEDGE_FIELD}: true to"
        " discard it anyway",
        {"field": ACKNOWLEDGE_FIELD},
    )


def withdrawal_columns_for_discard(
    connection: sqlite3.Connection, job_id: str, now: datetime
) -> dict[str, str | None]:
    """The job columns a discard writes: a request when there is a clip to take back."""
    if not clip_may_be_in_studio(connection, job_id):
        return dict(WITHDRAWAL_COLUMNS_CLEARED)
    return {"clip_withdrawal_requested_at": to_db_time(now), "clip_withdrawn_at": None}


def studio_can_withdraw(worker_row: sqlite3.Row) -> bool:
    """A studio whose worker version declared the "withdraw_clip" feature (0.12.0)."""
    if worker_row["role"] != WorkerRole.STUDIO:
        return False
    capabilities = json.loads(worker_row["capabilities_json"] or "{}")
    return RenderFeature.WITHDRAW_CLIP.value in (capabilities.get("render_features") or [])


def clips_to_withdraw_for(
    connection: sqlite3.Connection, worker_row: sqlite3.Row
) -> list[ClipToWithdraw] | None:
    """What the heartbeat answer tells this worker to withdraw.

    None (the field is left out of the answer) for every worker that is
    not a studio able to withdraw; an empty list when there is nothing.
    """
    if not studio_can_withdraw(worker_row):
        return None
    return [
        _clip_to_withdraw(connection, job_row)
        for job_row in jobs_repo.list_job_rows_awaiting_clip_withdrawal(connection)
    ]


def _clip_to_withdraw(connection: sqlite3.Connection, job_row: sqlite3.Row) -> ClipToWithdraw:
    job_id = job_row["id"]
    # A hash that is also the clip of a video that is NOT discarded is never
    # listed: two jobs of the same raw (a restored duplicate), reviewed the
    # same way, can render the very same bytes, and that file is not ours
    # to delete.
    protected = clips_repo.list_shas_shared_with_kept_jobs(connection, job_id)
    paths: list[str] = []
    hashes: list[str] = []
    for version in clips_repo.list_versions(connection, job_id):
        # The name the version was first stored under, and the name it was
        # delivered under ("…-v2.mp4" from the second version on).
        for path in (
            version["relative_path"],
            clip_version_relative_path(version["relative_path"], version["version"]),
        ):
            if path not in paths:
                paths.append(path)
        if version["sha256"] not in protected:
            hashes.append(version["sha256"])
    # The studio's own name for the current clip (it may have had to store
    # it beside a locked file, under the next free "-vN").
    current_path = job_row["clip_relative_path"]
    if current_path is not None and current_path not in paths:
        paths.append(current_path)
    return ClipToWithdraw(job_id=job_id, relative_paths=paths, sha256s=hashes)


def confirm_clip_withdrawn(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    request: ClipWithdrawnRequest,
) -> JobStateResponse:
    """The studio says nothing of the job's clip is left in its folder.

    Repeating it is harmless, and so is a confirmation that arrives after
    the job was restored: nothing is waiting for it then, so nothing changes.
    """
    if worker_row["role"] != WorkerRole.STUDIO:
        raise forbidden("only the studio may confirm a clip withdrawal")
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = jobs_repo.get_job_row(connection, job_id)
        if job_row is None:
            raise not_found("job")
        if _withdrawal_is_pending(job_row):
            jobs_repo.update_job(connection, job_id, now, {"clip_withdrawn_at": to_db_time(now)})
            deleted = request.deleted_relative_paths
            events_repo.record_event(
                connection,
                now,
                actor=events_repo.worker_actor(worker_row["id"]),
                kind="clip_withdrawn",
                job_id=job_id,
                worker_id=worker_row["id"],
                reason=("deleted " + ", ".join(deleted)) if deleted else "no file was left",
            )
        return JobStateResponse(job_id=job_id, state=JobState(job_row["state"]))


def _withdrawal_is_pending(job_row: sqlite3.Row) -> bool:
    return (
        job_row["state"] == JobState.DISCARDED
        and job_row["clip_withdrawal_requested_at"] is not None
        and job_row["clip_withdrawn_at"] is None
    )


def withdraw_clip_that_arrived_after_discard(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    *,
    sha256: str,
    size_bytes: int | None,
    relative_path: str,
) -> bool:
    """A studio ACK for a discarded job: remember that clip and ask for it back.

    Returns True when the job is discarded (the caller then refuses the
    ACK as it always did). The clip a direct-push ACK names becomes a clip
    version if it was not one, so its hash is listed, and the withdrawal is
    opened again even when the studio had already confirmed an earlier one.
    """
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = jobs_repo.get_job_row(connection, job_id)
        if job_row is None or job_row["state"] != JobState.DISCARDED:
            return False
        is_new_clip = clips_repo.get_version_by_sha(connection, job_id, sha256) is None
        # `size_bytes` is None for an outbox ACK, whose clip is always a
        # version already (it was recorded when it reached the outbox).
        if is_new_clip and size_bytes is not None:
            clips_repo.insert_version(
                connection,
                job_id,
                sha256,
                size_bytes,
                unversioned_clip_relative_path(relative_path),
                rendered_by=None,
                now=now,
            )
        jobs_repo.update_job(
            connection,
            job_id,
            now,
            {
                "clip_withdrawal_requested_at": to_db_time(now),
                "clip_withdrawn_at": None,
                # The studio's actual name for it, so it is among the paths listed.
                "clip_relative_path": relative_path,
            },
        )
        events_repo.record_event(
            connection,
            now,
            actor=events_repo.worker_actor(worker_row["id"]),
            kind="clip_withdrawal_requested",
            job_id=job_id,
            worker_id=worker_row["id"],
            reason=f"{relative_path} reached the studio after the discard",
        )
        return True


def studio_withdrawal_of(
    connection: sqlite3.Connection, job_row: sqlite3.Row
) -> StudioWithdrawal | None:
    """Job.studio_withdrawal: None unless the job is discarded with a clip to take back."""
    requested_at = from_db_time(job_row["clip_withdrawal_requested_at"])
    if job_row["state"] != JobState.DISCARDED or requested_at is None:
        return None
    withdrawn_at = from_db_time(job_row["clip_withdrawn_at"])
    if withdrawn_at is not None:
        return StudioWithdrawal(
            state=StudioWithdrawalState.WITHDRAWN,
            requested_at=requested_at,
            withdrawn_at=withdrawn_at,
        )
    return StudioWithdrawal(
        state=StudioWithdrawalState.PENDING,
        requested_at=requested_at,
        studio_needs_update=_every_studio_is_too_old(connection),
    )


def _every_studio_is_too_old(connection: sqlite3.Connection) -> bool:
    """There is a studio PC, and none of them runs a worker that can withdraw.

    "None of them" rather than "one of them": a studio PC registered twice
    leaves an old entry behind that never beats again, and that one must
    not keep the note up after the real one was updated.
    """
    studios = [
        row
        for row in workers_repo.list_worker_rows(connection)
        if row["role"] == WorkerRole.STUDIO and row["revoked_at"] is None
    ]
    return bool(studios) and not any(studio_can_withdraw(row) for row in studios)
