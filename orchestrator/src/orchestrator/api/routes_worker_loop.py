"""Routes: the worker loop (heartbeat, next, claim, results, uploads, file auth)."""

import sqlite3

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, Response
from starlette.concurrency import run_in_threadpool

from orchestrator.api.auth import (
    get_context,
    require_worker,
    require_worker_matching_path,
)
from orchestrator.context import OrchestratorContext
from orchestrator.domain import (
    clip_archive,
    clip_downloads,
    clip_previews,
    clip_withdrawal,
    delivery,
    fleet,
    media_info,
    render_inputs_report,
    task_results,
    uploads,
    worker_loop,
)
from orchestrator.domain.file_access import authorize_file_request
from orchestrator.domain.vertical_reply import send_vertical_reply
from shared.models import (
    ChunkAccepted,
    ClaimRequest,
    ClaimResponse,
    ClipArchivedRequest,
    ClipWithdrawnRequest,
    DeliveredRequest,
    FailedRequest,
    HeartbeatRequest,
    HeartbeatResponse,
    HolderConfirmRequest,
    HolderConfirmResponse,
    JobStateResponse,
    LeaseRenewRequest,
    LeaseRenewResponse,
    NextTaskRequest,
    NextTaskResponse,
    PeersResponse,
    RenderInputsReport,
)
from shared.protocol import FRAME_RATE_HEADER, LEASE_ID_HEADER

router = APIRouter(tags=["worker loop"])


# exclude_none: `role` is left out unless the worker asked for it, because
# older workers refuse unknown fields in the answer.
@router.post(
    "/workers/{worker_id}/heartbeat",
    response_model=HeartbeatResponse,
    response_model_exclude_none=True,
)
def heartbeat(
    body: HeartbeatRequest,
    worker_row: sqlite3.Row = Depends(require_worker_matching_path),
    context: OrchestratorContext = Depends(get_context),
) -> HeartbeatResponse:
    return worker_loop.process_heartbeat(context, worker_row, body)


@router.post("/workers/{worker_id}/next", response_model=NextTaskResponse)
def next_task(
    body: NextTaskRequest,
    worker_row: sqlite3.Row = Depends(require_worker_matching_path),
    context: OrchestratorContext = Depends(get_context),
) -> NextTaskResponse:
    return worker_loop.offer_next_task(context, worker_row, body)


@router.get("/workers", response_model=PeersResponse, dependencies=[Depends(require_worker)])
def list_peers(context: OrchestratorContext = Depends(get_context)) -> PeersResponse:
    return fleet.list_peers(context)


@router.post("/jobs/{job_id}/claim", response_model=ClaimResponse)
def claim(
    job_id: str,
    body: ClaimRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ClaimResponse:
    return worker_loop.claim_task(context, worker_row, job_id, body.task_kind)


@router.post("/jobs/{job_id}/lease/renew", response_model=LeaseRenewResponse)
def renew_lease(
    job_id: str,
    body: LeaseRenewRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> LeaseRenewResponse:
    return worker_loop.renew_one_lease(context, worker_row, job_id, body.lease_id)


@router.get("/auth/file", status_code=204, response_class=Response)
def authorize_file(
    forwarded_uri: str = Header(..., alias="X-Forwarded-Uri"),
    forwarded_method: str | None = Header(None, alias="X-Forwarded-Method"),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> Response:
    authorize_file_request(context, worker_row, forwarded_uri, forwarded_method)
    return Response(status_code=204, headers={"X-Worker-Id": worker_row["id"]})


@router.post("/jobs/{job_id}/failed", response_model=JobStateResponse)
def report_failure(
    job_id: str,
    body: FailedRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> JobStateResponse:
    return task_results.report_failure(context, worker_row, job_id, body)


@router.post("/jobs/{job_id}/holder-confirm", response_model=HolderConfirmResponse)
def holder_confirm(
    job_id: str,
    body: HolderConfirmRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> HolderConfirmResponse:
    return task_results.confirm_holder(context, worker_row, job_id, body)


# Uploads are async only to read the body; the file and DB work runs in a thread.


@router.post("/jobs/{job_id}/proxy", response_model=ChunkAccepted)
async def upload_proxy(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    frame_rate: float | None = Header(None, alias=FRAME_RATE_HEADER, gt=0),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ChunkAccepted:
    chunk = await request.body()
    return await run_in_threadpool(
        uploads.accept_proxy_chunk,
        context,
        worker_row,
        job_id,
        lease_id,
        request.headers,
        chunk,
        frame_rate,
    )


@router.put("/jobs/{job_id}/thumbnail", status_code=204, response_class=Response)
async def upload_thumbnail(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> Response:
    jpeg = await request.body()
    await run_in_threadpool(uploads.store_thumbnail, context, worker_row, job_id, lease_id, jpeg)
    return Response(status_code=204)


@router.put("/jobs/{job_id}/media-info", status_code=204, response_class=Response)
async def upload_media_info(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> Response:
    # Read the body ourselves so an oversized one is refused before parsing.
    body = await request.body()
    media_info.check_media_info_size(body)
    report = media_info.parse_media_info(body)
    vertical_reply = await run_in_threadpool(
        media_info.store_media_info, context, worker_row, job_id, lease_id, report
    )
    # The bot's "grave na horizontal" reply (LIVESTACK-50) goes out after
    # the answer, so the worker never waits for Evolution.
    background = BackgroundTasks()
    if vertical_reply is not None:
        background.add_task(send_vertical_reply, context, vertical_reply)
    return Response(status_code=204, background=background)


@router.put("/jobs/{job_id}/render-inputs", status_code=204, response_class=Response)
def report_render_inputs(
    job_id: str,
    body: RenderInputsReport,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> Response:
    """What the clip about to be delivered was rendered from (LIVESTACK-43)."""
    render_inputs_report.store_render_inputs_report(context, worker_row, job_id, lease_id, body)
    return Response(status_code=204)


@router.post("/jobs/{job_id}/clip", response_model=ChunkAccepted)
async def upload_clip(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ChunkAccepted:
    chunk = await request.body()
    return await run_in_threadpool(
        uploads.accept_clip_chunk, context, worker_row, job_id, lease_id, request.headers, chunk
    )


@router.post("/jobs/{job_id}/original-upload", response_model=ChunkAccepted)
async def upload_original(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ChunkAccepted:
    """A holder uploads the raw a reviewer asked for (LIVESTACK-41 item 15)."""
    chunk = await request.body()
    return await run_in_threadpool(
        uploads.accept_original_chunk, context, worker_row, job_id, lease_id, request.headers, chunk
    )


@router.post("/jobs/{job_id}/clip-preview", response_model=ChunkAccepted)
async def upload_clip_preview(
    job_id: str,
    request: Request,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ChunkAccepted:
    """The worker that rendered a clip sends its 480p preview (LIVESTACK-52); no lease."""
    chunk = await request.body()
    return await run_in_threadpool(
        clip_previews.accept_preview_chunk, context, worker_row, job_id, request.headers, chunk
    )


@router.post("/jobs/{job_id}/clip-download-upload", response_model=ChunkAccepted)
async def upload_requested_clip(
    job_id: str,
    request: Request,
    lease_id: str = Header(..., alias=LEASE_ID_HEADER),
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> ChunkAccepted:
    """A PC that has the clip uploads it for "Baixar clipe" (LIVESTACK-52)."""
    chunk = await request.body()
    return await run_in_threadpool(
        clip_downloads.accept_clip_download_chunk,
        context,
        worker_row,
        job_id,
        lease_id,
        request.headers,
        chunk,
    )


@router.post("/jobs/{job_id}/clip-archived", response_model=JobStateResponse, tags=["delivery"])
def clip_archived(
    job_id: str,
    body: ClipArchivedRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> JobStateResponse:
    return clip_archive.confirm_clip_archived(context, worker_row, job_id, body)


@router.post("/jobs/{job_id}/clip-withdrawn", response_model=JobStateResponse, tags=["delivery"])
def clip_withdrawn(
    job_id: str,
    body: ClipWithdrawnRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> JobStateResponse:
    return clip_withdrawal.confirm_clip_withdrawn(context, worker_row, job_id, body)


@router.post("/jobs/{job_id}/delivered", response_model=JobStateResponse, tags=["delivery"])
def delivered(
    job_id: str,
    body: DeliveredRequest,
    worker_row: sqlite3.Row = Depends(require_worker),
    context: OrchestratorContext = Depends(get_context),
) -> JobStateResponse:
    return delivery.acknowledge_direct_push(context, worker_row, job_id, body)
