"""Heartbeat, /next offers, claims and lease renewal (docs/api.md §5)."""

import sqlite3
from datetime import datetime

from orchestrator.context import OrchestratorContext
from orchestrator.domain import clip_archive, clip_withdrawal
from orchestrator.domain.archive_rules import offer_archive_clip
from orchestrator.domain.discard import discard_grace_is_over
from orchestrator.domain.fleet_snapshot import FleetSnapshot, accepts_new_raws, is_paused
from orchestrator.domain.general_video import remember_promised_clip_path
from orchestrator.domain.job_view import require_job_row
from orchestrator.domain.leases import renew_lease, require_active_lease, sweep_expired_leases
from orchestrator.domain.music_pack import store_report_and_pick_command
from orchestrator.domain.render_features import store_render_features
from orchestrator.domain.render_inputs import remember_claimed_inputs
from orchestrator.domain.task_rules import evaluate_task
from orchestrator.domain.transitions import move_job, new_lease
from orchestrator.domain.version_history import review_data_json
from orchestrator.errors import ApiError
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.repositories import leases as leases_repo
from orchestrator.repositories import workers as workers_repo
from orchestrator.security import new_id
from shared.models import (
    ClaimResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    JobState,
    LeaseHeartbeatStatus,
    LeaseRenewResponse,
    NextTaskRequest,
    NextTaskResponse,
    TaskKind,
    WorkerRole,
)
from shared.protocol import (
    EMPTY_QUEUE_RETRY_SECONDS,
    HEARTBEAT_INTERVAL_SECONDS,
    REQUIRED_HOLDER_COUNT,
)

# Order in which /next looks at the kinds a worker accepts. Proxies first:
# they unblock the human reviewers, who are the slowest part of the line.
# Then an original or a clip a reviewer is waiting for (item 15,
# LIVESTACK-52), before renders.
KIND_PRIORITY = [
    TaskKind.MAKE_PROXY,
    TaskKind.UPLOAD_ORIGINAL,
    TaskKind.UPLOAD_CLIP,
    TaskKind.PROCESS,
    TaskKind.DOWNLOAD_RAW,
    TaskKind.DELIVER,
]
# After all of that, the master backfills raws of finished jobs it missed
# (design §17), and after that it archives clips (archive_rules.py): the
# lowest priority there is.


def process_heartbeat(
    context: OrchestratorContext, worker_row: sqlite3.Row, request: HeartbeatRequest
) -> HeartbeatResponse:
    worker_id = worker_row["id"]
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        workers_repo.record_heartbeat(
            connection,
            worker_id,
            now,
            free_bytes=request.free_bytes,
            storage_cap_bytes=request.storage_cap_bytes,
            tailnet_address=request.tailnet_address,
            file_server_port=request.file_server_port,
            receiver_port=request.receiver_port,
            paused=request.paused,
            shared_tailnet=request.shared_tailnet,
        )
        # What this worker's version can render (LIVESTACK-50); left out = none.
        store_render_features(connection, worker_row, request.render_features)
        # Its optional music pack, and an admin's request for it (LIVESTACK-87).
        music_pack_command = store_report_and_pick_command(
            connection, worker_row, request.music_pack
        )
        for measurement in request.measurements:
            workers_repo.insert_stat_sample(
                connection,
                worker_id,
                measurement.kind,
                measurement.byte_count,
                measurement.seconds,
                now,
            )

        lease_status = {}
        for lease_id in request.current_lease_ids:
            lease = leases_repo.get_lease(connection, lease_id)
            if lease is not None and lease.worker_id == worker_id and lease.expires_at > now:
                renew_lease(connection, lease, now)
                lease_status[lease_id] = LeaseHeartbeatStatus.RENEWED
            else:
                lease_status[lease_id] = LeaseHeartbeatStatus.LOST

        if worker_row["role"] != WorkerRole.STUDIO:
            _forget_raws_the_worker_no_longer_has(connection, worker_id, request, now)
        deletable = _deletable_job_ids(connection, request.held_job_ids, now)
        clip_archive.store_held_clips(connection, worker_id, request.held_clips)
        archived_clips = clip_archive.archived_among(connection, request.held_clips)
        refreshed_row = workers_repo.get_worker_row(connection, worker_id)
        # Clips of discarded videos the studio must take out of its folder
        # (LIVESTACK-90); None, so left out, for everyone but such a studio.
        clips_to_withdraw = clip_withdrawal.clips_to_withdraw_for(connection, refreshed_row, now)

    return HeartbeatResponse(
        lease_status=lease_status,
        heartbeat_interval_s=HEARTBEAT_INTERVAL_SECONDS,
        accepting_new_raws=accepts_new_raws(refreshed_row),
        deletable_job_ids=deletable,
        archived_clip_sha256s=archived_clips,
        clips_to_withdraw=clips_to_withdraw,
        # Only to workers that sent their own role (see HeartbeatRequest.role).
        role=WorkerRole(refreshed_row["role"]) if request.role is not None else None,
        music_pack_command=music_pack_command,
    )


def _forget_raws_the_worker_no_longer_has(
    connection: sqlite3.Connection, worker_id: str, request: HeartbeatRequest, now
) -> None:
    """Reconcile holders: a confirmed raw missing from held_job_ids is gone from that disk."""
    held = set(request.held_job_ids)
    for job_id in leases_repo.list_confirmed_job_ids_for_worker(connection, worker_id):
        if job_id in held:
            continue
        leases_repo.remove_holder(connection, job_id, worker_id)
        events_repo.record_event(
            connection,
            now,
            actor=events_repo.worker_actor(worker_id),
            kind="holder_lost",
            job_id=job_id,
            worker_id=worker_id,
            reason="raw no longer listed in the worker's held_job_ids",
        )


def _deletable_job_ids(
    connection: sqlite3.Connection, held_job_ids: list[str], now: datetime
) -> list[str]:
    """Held raws of jobs discarded longer ago than the grace period (domain/discard.py).

    Within the grace period a discard can still be undone, so holders keep
    the raw. Unknown ids are never listed, to be safe.
    """
    deletable = []
    for job_id in held_job_ids:
        row = jobs_repo.get_job_row(connection, job_id)
        if row is not None and discard_grace_is_over(row, now):
            deletable.append(job_id)
    return deletable


def _candidate_rows(connection: sqlite3.Connection, worker_row: sqlite3.Row, kind: TaskKind):
    worker_id = worker_row["id"]
    if kind == TaskKind.DOWNLOAD_RAW:
        # A non-master never joins a job that already has master + 2 others.
        is_master = worker_row["role"] == WorkerRole.MASTER
        limit = None if is_master else REQUIRED_HOLDER_COUNT + 1
        return jobs_repo.list_download_candidates(connection, worker_id, limit)
    if kind == TaskKind.MAKE_PROXY:
        return [
            row
            for row in jobs_repo.list_job_rows_needing_proxy(connection)
            if any(
                h.worker_id == worker_id and h.status == "confirmed"
                for h in leases_repo.list_holders(connection, row["id"])
            )
        ]
    if kind == TaskKind.PROCESS:
        return jobs_repo.list_jobs_held_by(connection, worker_id, [JobState.READY])
    if kind == TaskKind.UPLOAD_ORIGINAL:
        return jobs_repo.list_original_request_rows(connection)
    if kind == TaskKind.UPLOAD_CLIP:
        # Versions coming back after a roll back first (LIVESTACK-92), then
        # "Baixar clipe" requests; a job in both lists is looked at once.
        returning = jobs_repo.list_kept_copy_return_rows(connection)
        returning_ids = {row["id"] for row in returning}
        requested = jobs_repo.list_clip_download_rows(connection)
        return returning + [row for row in requested if row["id"] not in returning_ids]
    return jobs_repo.list_outbox_deliver_candidates(connection)


def offer_next_task(
    context: OrchestratorContext, worker_row: sqlite3.Row, request: NextTaskRequest
) -> NextTaskResponse:
    """The first task this worker may do among the kinds it accepts; an offer, not a lease."""
    if is_paused(worker_row):
        # The volunteer paused it (tray icon): nothing new of any kind.
        return NextTaskResponse(task=None, retry_after_s=EMPTY_QUEUE_RETRY_SECONDS)
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        snapshot = FleetSnapshot.take(connection, now)
        accepted = set(request.accept_kinds)
        for kind in KIND_PRIORITY:
            if kind not in accepted:
                continue
            # One task per stage (design §5): a worker that still holds a
            # lease of this kind is told nothing new for it.
            if any(
                lease.task_kind == kind
                for lease in leases_repo.list_leases_for_worker(connection, worker_row["id"])
            ):
                continue
            for job_row in _candidate_rows(connection, worker_row, kind):
                decision = evaluate_task(
                    connection, context.layout, snapshot, job_row, worker_row, kind
                )
                if decision.task is not None:
                    context.task_counters.count_offer(kind)
                    return NextTaskResponse(task=decision.task, retry_after_s=0)
        backfill = _master_backfill_offer(context, connection, snapshot, worker_row, accepted)
        if backfill is not None:
            context.task_counters.count_offer(TaskKind.DOWNLOAD_RAW)
            return NextTaskResponse(task=backfill, retry_after_s=0)
        archive = offer_archive_clip(connection, context.layout, snapshot, worker_row, accepted)
        if archive is not None:
            context.task_counters.count_offer(TaskKind.ARCHIVE_CLIP)
            return NextTaskResponse(task=archive, retry_after_s=0)
    return NextTaskResponse(task=None, retry_after_s=EMPTY_QUEUE_RETRY_SECONDS)


def _master_backfill_offer(
    context: OrchestratorContext,
    connection: sqlite3.Connection,
    snapshot: FleetSnapshot,
    worker_row: sqlite3.Row,
    accepted_kinds: set[TaskKind],
):
    """A download_raw of a done or failed job the master does not hold yet, or None.

    Only asked when nothing live was found. Same one-download-at-a-time rule
    as live downloads; evaluate_task picks the sources (inbox if it is still
    there, else online confirmed holders on :8710).
    """
    if worker_row["role"] != WorkerRole.MASTER or TaskKind.DOWNLOAD_RAW not in accepted_kinds:
        return None
    if any(
        lease.task_kind == TaskKind.DOWNLOAD_RAW
        for lease in leases_repo.list_leases_for_worker(connection, worker_row["id"])
    ):
        return None
    for job_row in jobs_repo.list_backfill_candidates(connection, worker_row["id"]):
        decision = evaluate_task(
            connection, context.layout, snapshot, job_row, worker_row, TaskKind.DOWNLOAD_RAW
        )
        if decision.task is not None:
            return decision.task
    return None


def claim_task(
    context: OrchestratorContext, worker_row: sqlite3.Row, job_id: str, kind: TaskKind
) -> ClaimResponse:
    worker_id = worker_row["id"]
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        job_row = require_job_row(connection, job_id)
        snapshot = FleetSnapshot.take(connection, now)
        decision = evaluate_task(connection, context.layout, snapshot, job_row, worker_row, kind)
        if decision.task is None:
            raise ApiError(409, decision.refusal, decision.reason)

        existing = [
            lease
            for lease in leases_repo.list_leases_for_job(connection, job_id, kind)
            if lease.worker_id == worker_id
        ]
        if existing:
            # Claiming again (e.g. the first answer was lost) renews the same lease.
            if kind == TaskKind.PROCESS:
                remember_claimed_inputs(connection, job_id, decision.task, now)
                remember_promised_clip_path(connection, job_id, decision.task, now)
                remember_claimed_review(connection, job_id, now)
            return ClaimResponse(
                lease=renew_lease(connection, existing[0], now), task=decision.task
            )

        lease = new_lease(new_id(), job_id, worker_id, kind, now)
        leases_repo.insert_lease(connection, lease)
        context.task_counters.count_claim(kind)
        actor = events_repo.worker_actor(worker_id)
        events_repo.record_event(
            connection,
            now,
            actor=actor,
            kind="lease_acquired",
            job_id=job_id,
            worker_id=worker_id,
            reason=f"{kind} lease {lease.lease_id}",
        )
        if kind == TaskKind.DOWNLOAD_RAW:
            leases_repo.add_assigned_holder(connection, job_id, worker_id, now)
        if kind == TaskKind.PROCESS:
            remember_claimed_inputs(connection, job_id, decision.task, now)
            # The review data this render comes from (LIVESTACK-92), kept
            # with its clip version so a roll back can put it back.
            remember_claimed_review(connection, job_id, now)
            # A general video's studio name (LIVESTACK-74), so no other clip gets it.
            remember_promised_clip_path(connection, job_id, decision.task, now)
            # Whether this render will bring a preview (LIVESTACK-52).
            jobs_repo.set_preview_wanted(
                connection, job_id, decision.task.preview_upload_url is not None
            )
            move_job(
                connection,
                job_row,
                JobState.CLAIMED,
                now,
                actor=actor,
                reason="holder claimed processing",
                changes={"waiting_reason": None},
            )
    return ClaimResponse(lease=lease, task=decision.task)


def remember_claimed_review(connection: sqlite3.Connection, job_id: str, now: datetime) -> None:
    """Snapshot the job's review data at a render claim (jobs.claimed_review_json)."""
    job_row = require_job_row(connection, job_id)
    snapshot = review_data_json(job_row)
    jobs_repo.update_job(connection, job_id, now, {"claimed_review_json": snapshot})


def renew_one_lease(
    context: OrchestratorContext, worker_row: sqlite3.Row, job_id: str, lease_id: str
) -> LeaseRenewResponse:
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        lease = require_active_lease(
            connection, lease_id, worker_id=worker_row["id"], job_id=job_id, now=now
        )
        return LeaseRenewResponse(lease=renew_lease(connection, lease, now))
