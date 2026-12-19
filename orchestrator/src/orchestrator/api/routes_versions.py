"""Routes: a job's clip versions held for review, published, dropped, rolled back (LIVESTACK-92).

The rules are in domain/held_versions.py and domain/roll_back.py; the
upload that brings a kept version back to the outbox is in
domain/kept_copy_return.py.
"""

import sqlite3

from fastapi import APIRouter, Depends, Header, Request
from starlette.concurrency import run_in_threadpool

from orchestrator.api.auth import get_context, require_reviewer, require_worker
from orchestrator.context import OrchestratorContext
from orchestrator.domain import held_versions, kept_copy_return, roll_back
from shared.models import ChunkAccepted, Job, VersionActionRequest
from shared.protocol import LEASE_ID_HEADER

router = APIRouter()


@router.post("/jobs/{job_id}/publish-held-version", tags=["review"], response_model=Job)
def publish_held_version(
    job_id: str,
    body: VersionActionRequest,
    reviewer: str = Depends(require_reviewer),
    context: OrchestratorContext = Depends(get_context),
) -> Job:
    """ "Publicar": the version held for review goes to the studio."""
    return held_versions.publish_held_version(context, reviewer, job_id, body)


@router.post("/jobs/{job_id}/drop-held-version", tags=["review"], response_model=Job)
def drop_held_version(
    job_id: str,
    body: VersionActionRequest,
    reviewer: str = Depends(require_reviewer),
    context: OrchestratorContext = Depends(get_context),
) -> Job:
    """ "Descartar esta versão": the held version is dropped; the job goes back."""
    return held_versions.drop_held_version(context, reviewer, job_id, body)


@router.post("/jobs/{job_id}/roll-back-version", tags=["review"], response_model=Job)
def roll_back_version(
    job_id: str,
    body: VersionActionRequest,
    reviewer: str = Depends(require_reviewer),
    context: OrchestratorContext = Depends(get_context),
) -> Job:
    """ "Voltar para a versão anterior"."""
    return roll_back.roll_back_version(context, reviewer, job_id, body)


@router.post("/jobs/{job_id}/kept-clip-upload", response_model=ChunkAccepted)
async def upload_kept_clip(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ChunkAccepted:
    """A PC that keeps the version brings it back to the outbox (upload_clip lease)."""
    chunk = await request.body()
    return await run_in_threadpool(
        kept_copy_return.accept_kept_copy_chunk,
        context,
        worker_row,
        job_id,
        lease_id,
        request.headers,
        chunk,
    )
