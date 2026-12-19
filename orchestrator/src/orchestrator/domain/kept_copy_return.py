"""Bringing a kept clip version back to the VPS outbox, so the studio can take it again.

LIVESTACK-92, design §55. "Voltar para a versão anterior" delivers the
previous version again, and never renders it again: its bytes must be the
very ones that were on air. The VPS no longer has them (the outbox copy
goes once the studio and the master have it), so the version is fetched
from where it is kept:

1. the job is stamped `kept_copy_requested_at` (start_kept_copy_return);
2. a PC that keeps it is offered `upload_clip`, the task "Baixar clipe"
   already uses (LIVESTACK-52), with this module's upload URL: the master
   first (its archive keeps every version), then a worker that still
   keeps it. The studio never: it is where the clip is going. So no
   worker needs an update for this;
3. the chunks land in returning_clips/<job_id>.mp4; when the upload is
   complete, its SHA-256 checked, and the job still wants exactly that
   version, the file moves into the outbox and the stamp is cleared
   (accept_kept_copy_chunk);
4. the studio's deliver task takes it from the outbox as for any clip
   (task_rules._evaluate_deliver refuses it while the stamp is there).

A roll back that happens again before the copy arrived (v3 → v2 → v1)
simply asks for another version: a late upload of the one no longer
wanted is refused and never reaches the outbox.
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime

from orchestrator.context import OrchestratorContext
from orchestrator.db.database import to_db_time
from orchestrator.domain.task_decision import TaskDecision, refuse
from orchestrator.domain.transitions import revoke_job_leases
from orchestrator.domain.uploads import (
    MAX_CLIP_BYTES,
    check_upload_lease,
    finish_upload_under_lease,
    parse_upload_headers,
    receive_chunk,
)
from orchestrator.domain.version_history import current_version_row, kept_copy_sources_online
from orchestrator.errors import ApiError
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.repositories import leases as leases_repo
from orchestrator.storage import VpsLayout, delete_file_and_partials
from shared.layout import archive_relative_path, clip_version_relative_path
from shared.models import (
    ChunkAccepted,
    ErrorCode,
    TaskKind,
    UploadClipTask,
)


def start_kept_copy_return(
    layout: VpsLayout, connection: sqlite3.Connection, job_id: str, now: datetime, actor: str
) -> None:
    """Ask for the job's current version from a kept copy (the caller set the clip columns).

    Whatever the outbox held (the version being replaced) goes, and so does
    a half-arrived copy of a version that is no longer wanted.
    """
    revoke_job_leases(
        connection, job_id, now, actor=actor, reason="another clip version is wanted",
        kinds={TaskKind.UPLOAD_CLIP, TaskKind.DELIVER},
    )  # fmt: skip
    delete_file_and_partials(layout.outbox_path(job_id))
    delete_file_and_partials(layout.returning_clip_path(job_id))
    jobs_repo.update_job(connection, job_id, now, {"kept_copy_requested_at": to_db_time(now)})


def evaluate_kept_copy_upload(
    connection: sqlite3.Connection,
    layout: VpsLayout,
    job_row: sqlite3.Row,
    worker_row: sqlite3.Row,
    now: datetime,
) -> TaskDecision | None:
    """The upload_clip offer for a returning version; None when none is wanted.

    None lets the caller go on with "Baixar clipe" (clip_downloads.py);
    a returning version comes first, because the studio waits for it.
    """
    if job_row["kept_copy_requested_at"] is None:
        return None
    version_row = current_version_row(connection, job_row)
    if version_row is None:
        return refuse(ErrorCode.NOT_CLAIMABLE, "the job has no current clip version")
    sources = kept_copy_sources_online(connection, version_row, now)
    if worker_row["id"] not in sources:
        return refuse(ErrorCode.NOT_CLAIMABLE, "this PC is not recorded as keeping that version")
    if worker_row["id"] != sources[0]:
        return refuse(ErrorCode.NOT_CLAIMABLE, "another PC comes first for that version")
    job_id = job_row["id"]
    for lease in leases_repo.list_leases_for_job(connection, job_id, TaskKind.UPLOAD_CLIP):
        if lease.worker_id != worker_row["id"]:
            return refuse(ErrorCode.ALREADY_CLAIMED, f"worker {lease.worker_id} is uploading it")
    first_name = version_row["relative_path"]
    return TaskDecision(
        UploadClipTask(
            job_id=job_id,
            version=version_row["version"],
            sha256=version_row["sha256"],
            size_bytes=version_row["size_bytes"],
            archive_relative_path=archive_relative_path(first_name, version_row["version"]),
            studio_relative_path=clip_version_relative_path(first_name, version_row["version"]),
            upload_url=layout.api_url(f"/jobs/{job_id}/kept-clip-upload"),
        )
    )


def accept_kept_copy_chunk(
    context: OrchestratorContext,
    worker_row: sqlite3.Row,
    job_id: str,
    lease_id: str,
    headers: Mapping[str, str],
    chunk: bytes,
) -> ChunkAccepted:
    """POST /jobs/{id}/kept-clip-upload: a chunk of the returning version, under the lease."""
    upload = parse_upload_headers(headers)
    job_row = check_upload_lease(context, worker_row, job_id, lease_id, TaskKind.UPLOAD_CLIP)
    _require_wanted(job_row, upload.sha256)
    staging = context.layout.returning_clip_path(job_id)
    accepted = receive_chunk(context, staging, MAX_CLIP_BYTES, upload, chunk)
    if not accepted.complete:
        return accepted

    def move_into_the_outbox(connection: sqlite3.Connection, job_row: sqlite3.Row) -> None:
        try:
            # Another roll back may have come while the bytes were travelling.
            _require_wanted(job_row, upload.sha256)
        except ApiError:
            delete_file_and_partials(staging)
            raise
        staging.replace(context.layout.outbox_path(job_id))
        now = context.clock.now()
        jobs_repo.update_job(connection, job_id, now, {"kept_copy_requested_at": None})
        events_repo.record_event(
            connection,
            now,
            actor=events_repo.worker_actor(worker_row["id"]),
            kind="kept_clip_returned",
            job_id=job_id,
            worker_id=worker_row["id"],
            reason=f"clip {upload.sha256[:12]}… is back in the outbox for the studio",
        )

    finish_upload_under_lease(
        context, worker_row, job_id, lease_id, TaskKind.UPLOAD_CLIP, move_into_the_outbox
    )
    return accepted


def _require_wanted(job_row: sqlite3.Row, sha256: str) -> None:
    """Refuse a copy the job no longer waits for (another version, or none)."""
    if job_row["kept_copy_requested_at"] is None or job_row["clip_sha256"] != sha256:
        raise ApiError(
            409, ErrorCode.CONFLICT, "that clip version is no longer wanted back in the outbox"
        )
