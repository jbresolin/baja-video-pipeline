"""Contract: clip versions held for review, published, dropped, rolled back (LIVESTACK-92).

Design §55. A job's clip versions (Job.clip_versions) each say whether
they are held, published or removed; these routes are the job page's
"Publicar", "Descartar esta versão" and "Voltar para a versão anterior",
and the upload that brings a kept version back to the outbox for the studio.
"""

from fastapi import APIRouter, Depends, Header

from shared.models import ChunkAccepted, Job, VersionActionRequest
from tools.openapi_contract.auth import (
    error_responses,
    not_implemented,
    octet_stream_body,
    session_bearer,
    worker_bearer,
)

router = APIRouter()

_reviewer_only = [Depends(session_bearer)]
_CHUNK_BODY = octet_stream_body(
    "One chunk of the file, starting at byte Upload-Offset. See docs/api.md, Chunked uploads."
)


@router.post(
    "/jobs/{job_id}/publish-held-version",
    tags=["review"],
    summary='"Publicar": the version held for review goes to the studio',
    response_model=Job,
    dependencies=_reviewer_only,
    responses=error_responses(401, 404, 409, 422),
)
def publish_held_version(job_id: str, body: VersionActionRequest) -> Job:
    """The job's current version must be held (Job.held_version), else 409
    conflict. It is offered to the studio as any outbox clip from now on.
    Its VPS outbox copy is used; if that is gone, the kept copy (master's
    archive, a worker) is brought back first (Job.kept_copy_return); if
    that is recorded nowhere either, 409 kept_copy_missing and nothing
    changes. 409 version_conflict on a stale expected_version."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/drop-held-version",
    tags=["review"],
    summary='"Descartar esta versão": the held version is dropped, the job goes back',
    response_model=Job,
    dependencies=_reviewer_only,
    responses=error_responses(401, 404, 409, 422),
)
def drop_held_version(job_id: str, body: VersionActionRequest) -> Job:
    """The held version is marked removed ("dropped") and its outbox copy
    deleted (the master's archive keeps its own). The job goes back to
    the version before it, which stays on air untouched (state done,
    with that version's review data), or to awaiting_review when it was
    the first rendering. 409 conflict when nothing is held."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/roll-back-version",
    tags=["review"],
    summary='"Voltar para a versão anterior"',
    response_model=Job,
    dependencies=_reviewer_only,
    responses=error_responses(401, 404, 409, 422),
)
def roll_back_version(job_id: str, body: VersionActionRequest) -> Job:
    """Only when Job.roll_back_to_version is set (409 conflict otherwise).
    Needs acknowledge_delivered_clip: true (422 validation_error naming the
    field). The current version is marked removed ("rolled_back") and the
    studio is asked to withdraw it (HeartbeatResponse.clips_to_withdraw,
    by hash, as for a discard); the job's review data goes back to that
    version's (when recorded: ClipVersion.review_data_kept); the earlier
    version becomes the job's clip, state uploaded, and comes back to the
    outbox from a kept copy (Job.kept_copy_return) before the studio pulls
    it. 409 kept_copy_missing when it is kept nowhere: nothing changes."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/kept-clip-upload",
    tags=["worker loop"],
    summary="Chunked upload of a kept clip version back to the outbox (upload_clip)",
    response_model=ChunkAccepted,
    dependencies=[Depends(worker_bearer)],
    openapi_extra=_CHUNK_BODY,
    responses=error_responses(400, 401, 404, 409, 413, 422),
)
def upload_kept_clip(
    job_id: str,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    upload_length: int = Header(..., alias="Upload-Length"),
    upload_sha256: str = Header(..., alias="Upload-SHA256"),
    lease_id: str = Header(..., alias="Lease-Id"),
) -> ChunkAccepted:
    """Under an upload_clip lease whose task's upload_url is this route
    (LIVESTACK-92). Upload-SHA256 must be the job's current clip while
    Job.kept_copy_return is set, else 409 conflict. On the completing
    chunk the clip moves into the outbox and the studio can pull it."""
    not_implemented()
