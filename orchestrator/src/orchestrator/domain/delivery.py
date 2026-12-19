"""Studio ACKs (direct push and outbox) and the clip manifest (design §7).

Both ACK routes end with the clip `delivered` and then `done`. The outbox
copy (if any) is deleted only once the master has archived that clip too
(or outbox_keep_unarchived_hours after the ACK): domain/clip_archive.py.
If deleting fails, the background outbox cleanup tries again.
"""

import logging
import sqlite3
from datetime import UTC, datetime

from orchestrator.context import OrchestratorContext
from orchestrator.db.database import from_db_time, to_db_time
from orchestrator.domain.clip_archive import (
    outbox_copy_still_needed,
    record_clip_version,
    record_version_delivered,
)
from orchestrator.domain.clip_names import clip_names_for_job, name_styles
from orchestrator.domain.clip_preview_status import preview_status
from orchestrator.domain.clip_withdrawal import withdraw_clip_that_arrived_after_discard
from orchestrator.domain.job_view import clip_download_file_name, require_job_row
from orchestrator.domain.leases import require_active_lease, sweep_expired_leases
from orchestrator.domain.render_inputs import compare_newest_clip
from orchestrator.domain.transitions import end_lease, move_job, revoke_job_leases
from orchestrator.errors import ApiError, forbidden, from_illegal_transition, hash_mismatch
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.repositories import leases as leases_repo
from orchestrator.storage import VpsLayout, delete_file_and_partials
from shared.layout import is_safe_relative_path, slugify_prova, unversioned_clip_relative_path
from shared.models import (
    DeliveredRequest,
    DeliveryRoute,
    ErrorCode,
    JobState,
    JobStateResponse,
    ManifestEntry,
    ManifestResponse,
    OutboxAckRequest,
    TaskKind,
    WorkerRole,
)
from shared.state_machine import IllegalTransitionError

logger = logging.getLogger(__name__)
ALREADY_DELIVERED_STATES = frozenset({JobState.DELIVERED, JobState.DONE})


def require_studio(worker_row: sqlite3.Row) -> None:
    if worker_row["role"] != WorkerRole.STUDIO:
        raise forbidden("only the studio may acknowledge deliveries")


def finish_delivery(
    context: OrchestratorContext,
    connection: sqlite3.Connection,
    job_id: str,
    now: datetime,
    actor: str,
) -> None:
    """delivered → done; the outbox copy goes now unless the master still needs it."""
    move_job(
        connection,
        require_job_row(connection, job_id),
        JobState.DONE,
        now,
        actor=actor,
        reason="delivered to the studio",
    )
    delete_outbox_copy_if_unneeded(context, connection, require_job_row(connection, job_id), now)


def delete_outbox_copy_if_unneeded(
    context: OrchestratorContext,
    connection: sqlite3.Connection,
    job_row: sqlite3.Row,
    now: datetime,
) -> bool:
    """Delete the job's outbox file unless studio or master still need it. True if gone."""
    path = context.layout.outbox_path(job_row["id"])
    if not path.exists():
        return True
    keep = context.admin_settings.outbox_keep_unarchived
    if outbox_copy_still_needed(connection, job_row, now, keep):
        return False
    try:
        delete_file_and_partials(path)
    except OSError as error:
        logger.warning("outbox copy of %s not deleted yet: %s", job_row["id"], error)
        return False
    return True


def acknowledge_direct_push(
    context: OrchestratorContext, worker_row: sqlite3.Row, job_id: str, request: DeliveredRequest
) -> JobStateResponse:
    require_studio(worker_row)
    if not is_safe_relative_path(request.relative_path):
        raise ApiError(400, ErrorCode.VALIDATION_ERROR, "relative_path is not a safe clip path")
    actor = events_repo.worker_actor(worker_row["id"])
    # The video was discarded while its clip was on the way: the ACK is
    # refused like any ACK that no longer applies, but the clip it names is
    # in the studio now, so it is asked back (LIVESTACK-90).
    if withdraw_clip_that_arrived_after_discard(
        context,
        worker_row,
        job_id,
        sha256=request.sha256,
        size_bytes=request.size_bytes,
        relative_path=request.relative_path,
    ):
        raise from_illegal_transition(
            IllegalTransitionError(JobState.DISCARDED, JobState.DELIVERED)
        )
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        job_row = require_job_row(connection, job_id)
        state = JobState(job_row["state"])
        if state in ALREADY_DELIVERED_STATES and job_row["clip_sha256"] == request.sha256:
            return JobStateResponse(job_id=job_id, state=state)  # a repeated ACK
        if state not in (JobState.CLAIMED, JobState.UPLOADED):
            raise from_illegal_transition(IllegalTransitionError(state, JobState.DELIVERED))

        process_leases = leases_repo.list_leases_for_job(connection, job_id, TaskKind.PROCESS)
        renderer = process_leases[0].worker_id if process_leases else job_row["clip_rendered_by"]
        # The ACK is what ends the pushing worker's process lease (docs/api.md §5).
        revoke_job_leases(
            connection,
            job_id,
            now,
            actor=actor,
            reason="studio acknowledged",
            kinds={TaskKind.PROCESS, TaskKind.DELIVER},
        )
        record_clip_version(
            connection,
            job_id,
            sha256=request.sha256,
            size_bytes=request.size_bytes,
            relative_path=request.relative_path,
            rendered_by=renderer or worker_row["id"],
            now=now,
        )
        clip_columns = {
            "clip_sha256": request.sha256,
            "clip_size_bytes": request.size_bytes,
            "clip_relative_path": request.relative_path,
            "clip_route": str(DeliveryRoute.DIRECT),
            "clip_rendered_by": renderer or worker_row["id"],
        }
        if state == JobState.CLAIMED:
            move_job(
                connection,
                job_row,
                JobState.UPLOADED,
                now,
                actor=actor,
                reason="clip pushed straight to the studio",
                changes=clip_columns,
            )
            clip_columns = {}
        move_job(
            connection,
            require_job_row(connection, job_id),
            JobState.DELIVERED,
            now,
            actor=actor,
            reason="studio acknowledged a direct push",
            changes={**clip_columns, "clip_delivered_at": to_db_time(now)},
        )
        record_version_delivered(
            connection, job_id, request.sha256, request.relative_path, now, DeliveryRoute.DIRECT
        )
        finish_delivery(context, connection, job_id, now, actor)
        final_state = JobState(require_job_row(connection, job_id)["state"])
    return JobStateResponse(job_id=job_id, state=final_state)


def acknowledge_outbox_pull(
    context: OrchestratorContext, worker_row: sqlite3.Row, job_id: str, request: OutboxAckRequest
) -> JobStateResponse:
    require_studio(worker_row)
    actor = events_repo.worker_actor(worker_row["id"])
    # Discarded while the studio was pulling it from the outbox: refused,
    # and the copy the studio now has is asked back (LIVESTACK-90).
    if is_safe_relative_path(request.relative_path) and withdraw_clip_that_arrived_after_discard(
        context,
        worker_row,
        job_id,
        sha256=request.sha256,
        size_bytes=None,
        relative_path=request.relative_path,
    ):
        raise from_illegal_transition(
            IllegalTransitionError(JobState.DISCARDED, JobState.DELIVERED)
        )
    mismatch = None
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        job_row = require_job_row(connection, job_id)
        state = JobState(job_row["state"])
        if state in ALREADY_DELIVERED_STATES and job_row["clip_sha256"] == request.sha256:
            return JobStateResponse(job_id=job_id, state=state)  # a repeated ACK
        lease = require_active_lease(
            connection,
            request.lease_id,
            worker_id=worker_row["id"],
            job_id=job_id,
            kinds={TaskKind.DELIVER},
            now=now,
        )
        if request.sha256 != job_row["clip_sha256"]:
            # Keep the lease: the studio may download again and retry.
            mismatch = hash_mismatch(job_row["clip_sha256"], request.sha256)
        else:
            end_lease(connection, lease, now, actor=actor, reason="studio stored the clip")
            move_job(
                connection,
                job_row,
                JobState.DELIVERED,
                now,
                actor=actor,
                reason="studio pulled the clip from the outbox",
                changes={
                    "clip_delivered_at": to_db_time(now),
                    "clip_relative_path": request.relative_path,
                },
            )
            record_version_delivered(
                connection, job_id, request.sha256, request.relative_path, now, DeliveryRoute.DIRECT
            )
            finish_delivery(context, connection, job_id, now, actor)
            final_state = JobState(require_job_row(connection, job_id)["state"])
    if mismatch is not None:
        raise mismatch
    return JobStateResponse(job_id=job_id, state=final_state)


def build_manifest(
    context: OrchestratorContext, since: datetime | None, prova: str | None
) -> ManifestResponse:
    """Delivered clips, newest first, only the latest per (prova, car, passagem).

    A general video (LIVESTACK-74) has a name of its own, so each is listed.
    """
    try:
        wanted_slug = slugify_prova(prova) if prova else None
    except ValueError as error:
        raise ApiError(400, ErrorCode.VALIDATION_ERROR, str(error)) from error
    if since is not None and since.tzinfo is None:
        since = since.replace(tzinfo=UTC)  # docs/api.md §1: times are UTC
    with context.database.transaction() as connection:
        rows = jobs_repo.list_delivered_job_rows(connection)
        return _manifest_from_rows(context, connection, rows, since, wanted_slug)


def _current_version_number(connection: sqlite3.Connection, row: sqlite3.Row) -> int:
    version = clips_repo.get_version_by_sha(connection, row["id"], row["clip_sha256"])
    return version["version"] if version is not None else 1


def _manifest_from_rows(context, connection, rows, since, wanted_slug) -> ManifestResponse:
    styles = name_styles(connection)
    entries = []
    seen_paths = set()
    for row in rows:  # newest delivery first, so the first one per path wins
        # A reprocess is delivered as "…-v2.mp4" (LIVESTACK-43); it is still
        # the same pass as "….mp4" of an older job.
        pass_path = unversioned_clip_relative_path(row["clip_relative_path"])
        if pass_path in seen_paths:
            continue
        seen_paths.add(pass_path)
        delivered_at = from_db_time(row["clip_delivered_at"])
        in_outbox = context.layout.outbox_path(row["id"]).exists()
        if since is not None and delivered_at <= since:
            continue
        if wanted_slug is not None and not _of_prova(row, wanted_slug):
            continue
        names = clip_names_for_job(styles, row)
        version = _current_version_number(connection, row)
        entries.append(
            ManifestEntry(
                job_id=row["id"],
                prova=row["prova"],
                car_number=row["car_number"],
                team_name=row["team_name"],
                passagem=row["passagem"],
                relative_path=row["clip_relative_path"],
                sha256=row["clip_sha256"],
                size_bytes=row["clip_size_bytes"],
                delivered_at=delivered_at,
                version=version,
                in_outbox=in_outbox,
                download_url=(
                    VpsLayout.clip_download_public_path(
                        row["id"], clip_download_file_name(row["clip_relative_path"], version)
                    )
                    if in_outbox
                    else None
                ),
                clip_team_name=names.team,
                clip_school_name=names.school,
                clip_inputs=compare_newest_clip(connection, row, styles),
                # "Ver clipe" on the clips page (LIVESTACK-52).
                preview=preview_status(context.layout, connection, row, context.clock.now()),
                # A general video (LIVESTACK-74): listed by its title.
                general_video=bool(row["general_video"]),
                general_title=row["general_title"],
            )
        )
    return ManifestResponse(clips=entries, generated_at=context.clock.now())


def _of_prova(row: sqlite3.Row, wanted_slug: str) -> bool:
    """The clip's job is of the prova asked for; a general video without a
    prova (LIVESTACK-74) is of none."""
    return row["prova"] is not None and slugify_prova(row["prova"]) == wanted_slug
