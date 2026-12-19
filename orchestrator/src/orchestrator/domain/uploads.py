"""Proxy, thumbnail and clip uploads from workers (docs/api.md §6.2).

Chunks are assembled by shared's ChunkedUploadReceiver, exactly like the
studio receiver does. Bytes are written outside the DB lock (a chunk can be
8 MiB); a per-file lock keeps two chunks of the same file from
interleaving. Only the completing chunk changes the job.
"""

import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path

from orchestrator.context import OrchestratorContext
from orchestrator.domain import provas_catalog
from orchestrator.domain.clip_archive import hold_new_version_if_wanted, record_clip_version
from orchestrator.domain.general_video import general_clip_path_for, is_general_video
from orchestrator.domain.job_view import require_job_row
from orchestrator.domain.leases import require_active_lease, sweep_expired_leases
from orchestrator.domain.transitions import end_lease, move_job
from orchestrator.errors import ApiError
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from shared.http_transfer import partial_path_for
from shared.layout import clip_relative_path_in_folder, clip_version_relative_path
from shared.models import ChunkAccepted, DeliveryRoute, ErrorCode, JobState, TaskKind
from shared.upload_receiver import (
    ChunkedUploadReceiver,
    InvalidUploadHeadersError,
    UploadHashMismatchError,
    UploadHeaders,
    UploadOffsetMismatchError,
    UploadTooLargeError,
    read_upload_headers,
)

# Generous ceilings: a 480p proxy of a 2 GB raw is ~100 MB; a clip is a
# trimmed re-encode of at most the whole raw.
MAX_PROXY_BYTES = 1_000_000_000
MAX_CLIP_BYTES = 4_000_000_000
MAX_THUMBNAIL_BYTES = 5_000_000
# An original is the raw: WhatsApp documents stop at ~2 GB.
MAX_ORIGINAL_BYTES = 4_000_000_000
JPEG_MAGIC = b"\xff\xd8\xff"


def parse_upload_headers(headers: Mapping[str, str]) -> UploadHeaders:
    try:
        return read_upload_headers(headers)
    except InvalidUploadHeadersError as error:
        raise ApiError(400, ErrorCode.VALIDATION_ERROR, str(error)) from error


def check_upload_lease(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    kind: TaskKind,
) -> sqlite3.Row:
    with context.database.transaction() as connection:
        now = context.clock.now()
        sweep_expired_leases(connection, now)
        job_row = require_job_row(connection, job_id)
        require_active_lease(
            connection, lease_id, worker_id=worker_row["id"], job_id=job_id, kinds={kind}, now=now
        )
        return job_row


def receive_chunk(
    context: OrchestratorContext, path: Path, max_bytes: int, upload: UploadHeaders, chunk: bytes
) -> ChunkAccepted:
    receiver = ChunkedUploadReceiver(path, max_bytes=max_bytes)
    with context.upload_locks.lock_for(str(path)):
        try:
            return receiver.accept_chunk(upload, chunk)
        except UploadOffsetMismatchError as error:
            raise ApiError(
                409,
                ErrorCode.UPLOAD_OFFSET_MISMATCH,
                str(error),
                {"expected_offset": error.expected_offset},
            ) from error
        except UploadHashMismatchError as error:
            raise ApiError(422, ErrorCode.HASH_MISMATCH, str(error)) from error
        except UploadTooLargeError as error:
            raise ApiError(413, ErrorCode.UPLOAD_TOO_LARGE, str(error)) from error


def finish_upload_under_lease(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    kind: TaskKind,
    apply: Callable[[sqlite3.Connection, sqlite3.Row], None],
) -> None:
    """Re-check the lease, apply the completed upload to the job, end the lease."""
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = require_job_row(connection, job_id)
        lease = require_active_lease(
            connection, lease_id, worker_id=worker_row["id"], job_id=job_id, kinds={kind}, now=now
        )
        apply(connection, job_row)
        end_lease(
            connection,
            lease,
            now,
            actor=events_repo.worker_actor(worker_row["id"]),
            reason=f"{kind} upload complete",
        )


def accept_proxy_chunk(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    headers: Mapping[str, str],
    chunk: bytes,
    frame_rate: float | None = None,
) -> ChunkAccepted:
    """`frame_rate` (Frame-Rate header) is stored on the job when the upload completes."""
    upload = parse_upload_headers(headers)
    check_upload_lease(context, worker_row, job_id, lease_id, TaskKind.MAKE_PROXY)
    accepted = receive_chunk(
        context, context.layout.proxy_path(job_id), MAX_PROXY_BYTES, upload, chunk
    )
    if not accepted.complete:
        return accepted

    def proxy_is_in_place(connection: sqlite3.Connection, job_row: sqlite3.Row) -> None:
        now = context.clock.now()
        actor = events_repo.worker_actor(worker_row["id"])
        changes = {"proxy_available": 1, "proxy_requested": 0}
        if frame_rate is not None:
            changes["frame_rate"] = frame_rate
        if job_row["state"] != JobState.RECEIVED:
            # A re-rendered proxy (regenerate-proxy): no state change.
            jobs_repo.update_job(connection, job_id, now, changes)
            return
        move_job(
            connection,
            job_row,
            JobState.PROXY_READY,
            now,
            actor=actor,
            reason="proxy uploaded",
            changes=changes,
        )
        job_row = require_job_row(connection, job_id)
        move_job(
            connection,
            job_row,
            JobState.AWAITING_REVIEW,
            now,
            actor="system",
            reason="proxy ready: queued for review",
            changes={"waiting_reason": None},
        )

    finish_upload_under_lease(
        context, worker_row, job_id, lease_id, TaskKind.MAKE_PROXY, proxy_is_in_place
    )
    return accepted


def store_thumbnail(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    jpeg: bytes,
) -> None:
    check_upload_lease(context, worker_row, job_id, lease_id, TaskKind.MAKE_PROXY)
    if len(jpeg) > MAX_THUMBNAIL_BYTES:
        raise ApiError(413, ErrorCode.UPLOAD_TOO_LARGE, "thumbnail is over 5 MB")
    if not jpeg.startswith(JPEG_MAGIC):
        raise ApiError(400, ErrorCode.VALIDATION_ERROR, "thumbnail must be a JPEG")
    final_path = context.layout.thumbnail_path(job_id)
    partial = partial_path_for(final_path)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    with context.upload_locks.lock_for(str(final_path)):
        partial.write_bytes(jpeg)
        partial.replace(final_path)
    with context.database.transaction() as connection:
        require_job_row(connection, job_id)
        jobs_repo.update_job(connection, job_id, context.clock.now(), {"thumbnail_available": 1})


def outbox_clip_first_name(connection: sqlite3.Connection, job_row: sqlite3.Row) -> str:
    """The name a clip uploaded to the outbox is filed under (its version's name comes from it).

    A car's clip: built from prova, car and passagem. A general video
    (LIVESTACK-74): the very name its process claim handed out
    (jobs.general_clip_path), which is already free of every other clip's.
    """
    if is_general_video(job_row) and job_row["general_clip_path"] is not None:
        return job_row["general_clip_path"]
    if is_general_video(job_row):
        return general_clip_path_for(connection, job_row)
    return clip_relative_path_in_folder(
        provas_catalog.clip_folder_for(connection, job_row["prova"]),
        job_row["car_number"],
        job_row["passagem"],
    )


def accept_clip_chunk(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    headers: Mapping[str, str],
    chunk: bytes,
) -> ChunkAccepted:
    upload = parse_upload_headers(headers)
    job_row = check_upload_lease(context, worker_row, job_id, lease_id, TaskKind.PROCESS)
    if job_row["state"] != JobState.CLAIMED:
        raise ApiError(
            409,
            ErrorCode.ILLEGAL_TRANSITION,
            "clip uploads need a claimed job",
            {"current": job_row["state"], "requested": str(JobState.UPLOADED)},
        )
    accepted = receive_chunk(
        context, context.layout.outbox_path(job_id), MAX_CLIP_BYTES, upload, chunk
    )
    if not accepted.complete:
        return accepted

    def clip_is_in_outbox(connection: sqlite3.Connection, job_row: sqlite3.Row) -> None:
        first_name = outbox_clip_first_name(connection, job_row)
        version = record_clip_version(
            connection,
            job_id,
            sha256=upload.sha256,
            size_bytes=upload.total_length,
            relative_path=first_name,
            rendered_by=worker_row["id"],
            now=context.clock.now(),
        )
        # "Marcar para revisão antes de publicar" (LIVESTACK-92): kept here,
        # and not offered to the studio until "Publicar".
        hold_new_version_if_wanted(
            connection, job_row, upload.sha256, context.clock.now(),
            events_repo.worker_actor(worker_row["id"]),
        )  # fmt: skip
        # The studio stores it under its version's name (LIVESTACK-43):
        # a reprocess never writes over the clip on air.
        relative_path = clip_version_relative_path(first_name, version)
        move_job(
            connection,
            job_row,
            JobState.UPLOADED,
            context.clock.now(),
            actor=events_repo.worker_actor(worker_row["id"]),
            reason="clip uploaded to outbox",
            changes={
                "clip_sha256": upload.sha256,
                "clip_size_bytes": upload.total_length,
                "clip_relative_path": relative_path,
                "clip_route": str(DeliveryRoute.OUTBOX),
                "clip_rendered_by": worker_row["id"],
                "clip_delivered_at": None,
            },
        )

    finish_upload_under_lease(
        context, worker_row, job_id, lease_id, TaskKind.PROCESS, clip_is_in_outbox
    )
    return accepted


def accept_original_chunk(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    headers: Mapping[str, str],
    chunk: bytes,
) -> ChunkAccepted:
    """POST /jobs/{id}/original-upload (item 15): a holder sends the raw for a reviewer.

    Same chunk protocol as clips; the bytes go to originals/<job_id>.<ext>
    and must hash to the job's sha256 (the raw itself). The job's state
    never changes; the completing chunk ends the upload_original lease.
    """
    upload = parse_upload_headers(headers)
    job_row = check_upload_lease(context, worker_row, job_id, lease_id, TaskKind.UPLOAD_ORIGINAL)
    if upload.sha256 != job_row["sha256"]:
        raise ApiError(422, ErrorCode.HASH_MISMATCH, "that is not this job's raw")
    path = context.layout.original_path(job_id, job_row["raw_extension"])
    accepted = receive_chunk(context, path, MAX_ORIGINAL_BYTES, upload, chunk)
    if not accepted.complete:
        return accepted

    def original_is_on_the_vps(connection: sqlite3.Connection, job_row: sqlite3.Row) -> None:
        events_repo.record_event(
            connection,
            context.clock.now(),
            actor=events_repo.worker_actor(worker_row["id"]),
            kind="original_uploaded",
            job_id=job_id,
            worker_id=worker_row["id"],
            reason="the original is ready for download",
        )

    finish_upload_under_lease(
        context, worker_row, job_id, lease_id, TaskKind.UPLOAD_ORIGINAL, original_is_on_the_vps
    )
    return accepted
