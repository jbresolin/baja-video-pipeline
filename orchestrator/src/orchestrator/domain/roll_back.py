""" "Voltar para a versão anterior": remove the current version, deliver the previous again.

LIVESTACK-92, design §55. Offered on a job whose current clip is
published and finished with (uploaded, delivered or done) and that has an
earlier version that was not removed (version_history.roll_back_target_row).
In one transaction:

1. the current version is marked removed (who, when). It stays in the
   history and in the master's archive. Because it reached the studio, or
   may have, the studio is asked to withdraw it with design §51's
   mechanism: deleted only where the file's SHA-256 is this version's,
   its playlist line removed, tried again while the file is held open
   (clip_withdrawal.py lists removed versions next to discarded jobs);
2. the job's review data goes back to what produced the previous version
   (kept with each version since this change), so a later reprocess
   starts from it. An older version without that record leaves the
   review as it is, and the job page says so;
3. the previous version becomes the job's clip, under the name it should
   have now, and the job is `uploaded` again;
4. its very bytes come back to the VPS outbox from a kept copy (the
   master's archive first, kept_copy_return.py), never from a new render,
   and the studio takes it from there as any delivery.

The request must carry `acknowledge_delivered_clip: true` (the job page
asks first): what playout already loaded or aired cannot be undone.
When the previous version is kept nowhere, nothing changes (409
kept_copy_missing). Several roll backs in a row work the same way
(v3 → v2 → v1); with one version left the action is not offered.
"""

import sqlite3

from orchestrator.context import OrchestratorContext
from orchestrator.db.database import to_db_time
from orchestrator.domain.clip_withdrawal import ACKNOWLEDGE_FIELD
from orchestrator.domain.job_view import load_job, require_job_row
from orchestrator.domain.kept_copy_return import start_kept_copy_return
from orchestrator.domain.transitions import move_job
from orchestrator.domain.version_actions import (
    clip_columns_for_version,
    kept_copy_missing,
    require_expected_version,
    restored_review_columns,
)
from orchestrator.domain.version_history import (
    current_version_row,
    has_kept_copy,
    roll_back_target_row,
)
from orchestrator.errors import ApiError
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from shared.models import ErrorCode, Job, JobState, VersionActionRequest, VersionRemoval


def roll_back_version(
    context: OrchestratorContext, reviewer: str, job_id: str, request: VersionActionRequest
) -> Job:
    """POST /jobs/{id}/roll-back-version."""
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = require_job_row(connection, job_id)
        require_expected_version(job_row, request)
        target = roll_back_target_row(connection, job_row)
        current = current_version_row(connection, job_row)
        if target is None or current is None:
            raise ApiError(
                409,
                ErrorCode.CONFLICT,
                "there is no earlier version to go back to (a held version is dropped"
                " instead, and a job being rendered must finish first)",
            )
        _require_acknowledged(request)
        if not has_kept_copy(connection, target):
            raise kept_copy_missing(target["version"])
        actor = events_repo.reviewer_actor(reviewer)
        _remove_and_ask_the_studio_to_withdraw(connection, job_id, current, reviewer, now)
        review = restored_review_columns(target)
        reviewed_job = {**dict(job_row), **review}
        columns = clip_columns_for_version(connection, reviewed_job, target, for_delivery=True)
        changes = {**review, **columns, "waiting_reason": None}
        reason = f"rolled back from version {current['version']} to {target['version']}"
        if job_row["state"] == JobState.UPLOADED:
            # Still waiting for the studio: no state change, only the clip.
            jobs_repo.update_job(connection, job_id, now, changes, bump_version=True)
        else:
            move_job(
                connection, job_row, JobState.UPLOADED, now, actor=actor, reason=reason,
                changes={**changes, "finished_at": None}, bump_version=True,
            )  # fmt: skip
        start_kept_copy_return(context.layout, connection, job_id, now, actor)
        events_repo.record_event(
            connection,
            now,
            actor=actor,
            kind="version_rolled_back",
            job_id=job_id,
            reason=reason + ("" if review else "; review data of that version not recorded"),
        )
        return load_job(connection, job_id, context.layout, now)


def _require_acknowledged(request: VersionActionRequest) -> None:
    """The version being removed reached the studio, or may have: the reviewer must say yes."""
    if request.acknowledge_delivered_clip:
        return
    raise ApiError(
        422,
        ErrorCode.VALIDATION_ERROR,
        "the current version was already delivered to the studio (or is on its way):"
        " going back removes it from the studio's list and folder, and what playout"
        f" already loaded or aired cannot be undone. Send {ACKNOWLEDGE_FIELD}: true to"
        " go back anyway",
        {"field": ACKNOWLEDGE_FIELD},
    )


def _remove_and_ask_the_studio_to_withdraw(
    connection: sqlite3.Connection,
    job_id: str,
    version_row: sqlite3.Row,
    reviewer: str,
    now,
) -> None:
    clips_repo.update_version(
        connection,
        job_id,
        version_row["version"],
        {
            "removed_at": to_db_time(now),
            "removed_by": reviewer,
            "removal": str(VersionRemoval.ROLLED_BACK),
            "withdrawal_requested_at": to_db_time(now),
            "withdrawal_listed_at": None,
            "withdrawn_at": None,
        },
    )
