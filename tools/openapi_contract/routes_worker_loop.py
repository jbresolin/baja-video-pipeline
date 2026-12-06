"""Contract: the worker loop (heartbeat, next, claim, transfers, ACKs)."""

from fastapi import APIRouter, Body, Depends, Header, Response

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
    ProbeReport,
    RenderInputsReport,
)
from tools.openapi_contract.auth import (
    error_responses,
    not_implemented,
    octet_stream_body,
    worker_bearer,
)

router = APIRouter(dependencies=[Depends(worker_bearer)])

_CHUNK_BODY = octet_stream_body(
    "One chunk of the file, starting at byte Upload-Offset. See docs/api.md, Chunked uploads."
)


@router.post(
    "/workers/{worker_id}/heartbeat",
    tags=["worker loop"],
    summary="Every 15 s: disk, measurements, and renew listed leases",
    response_model=HeartbeatResponse,
    responses=error_responses(400, 401, 403),
)
def heartbeat(worker_id: str, body: HeartbeatRequest) -> HeartbeatResponse:
    """`worker_id` must be the caller's own id (else 403). The answer's
    `deletable_job_ids` lists held raws of discarded jobs. A request with
    `role` gets `role` back: the role the orchestrator has for this worker
    (an admin may switch master and worker); without it the field is left
    out of the answer entirely, for older workers.

    `render_features` (contract 2.6.0) replaces the worker's declared render
    features on every beat; left out = none. An orchestrator older than
    2.6.0 answers 400 to it; the worker then beats without it for 5 min.

    `clips_to_withdraw` (contract 2.20.0, LIVESTACK-90) is in the answer
    only for a studio that declared the render feature "withdraw_clip":
    the clips of videos discarded after delivery, each with the paths its
    versions were delivered under and their SHA-256. The studio deletes a
    file only when its content has one of those hashes, and confirms with
    `POST /jobs/{id}/clip-withdrawn`; until then the clip is listed on
    every beat. Left out of the answer for every other worker."""
    not_implemented()


@router.post(
    "/workers/{worker_id}/next",
    tags=["worker loop"],
    summary="Pull: what should I do next? (an offer; claim it to start)",
    response_model=NextTaskResponse,
    responses=error_responses(400, 401, 403),
)
def next_task(worker_id: str, body: NextTaskRequest) -> NextTaskResponse:
    """Returns at most one task among `accept_kinds`, or `task: null`.

    Never offers `download_raw` to a studio or to a worker that is not
    accepting new raws; never offers `make_proxy`/`process` to a worker
    that is not a confirmed holder; only offers `deliver` to studios.
    Offers that move bytes carry an absolute `download_url`: Caddy's
    tailnet listener (`http://<vps tailscale ip>:8080/inbox/<name>` or
    `/outbox/<name>`, send your bearer token) or a peer's file server
    (`http://<peer tailscale ip>:8710/raw/<job_id>`, no token).

    `process` offers carry `delivery`: `direct` with the studio's
    `studio_url` when a studio heartbeated in the last 45 s, else `outbox`.
    A `process` task lists `required_render_features` (a turned picture or
    one that is not 16:9 needs `framing`; "Sem áudio" on a raw with sound
    needs `no_audio`; a result line `pass_result` and `clock_top_right`, a
    clock `clock` and `clock_top_right`, a speed under the clock `speed`, a
    general video `general_video`, a result line that starts at a moment of
    the clip, `pass_result_start_s`, `result_from_time`)
    and is offered only to a holder whose declared render features include
    them all (LIVESTACK-50).
    The master is also offered `download_raw` for every non-discarded job
    it does not hold (including `done` and `failed`), after all live work.
    """
    not_implemented()


@router.get(
    "/workers",
    tags=["worker loop"],
    summary="Peer list with tailnet addresses (for peer raw fetches and studio push)",
    response_model=PeersResponse,
    responses=error_responses(401),
)
def list_peers() -> PeersResponse:
    not_implemented()


@router.post(
    "/jobs/{job_id}/claim",
    tags=["worker loop"],
    summary="Take a lease on one task of a job",
    response_model=ClaimResponse,
    responses=error_responses(400, 401, 404, 409),
)
def claim(job_id: str, body: ClaimRequest) -> ClaimResponse:
    """409 `already_claimed` if someone else won; 409 `not_claimable` if
    the job is not in a state for that task or the caller is not eligible.
    Claiming `process` moves the job ready → claimed."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/lease/renew",
    tags=["worker loop"],
    summary="Extend one lease (heartbeats also renew)",
    response_model=LeaseRenewResponse,
    responses=error_responses(401, 404, 409),
)
def renew_lease(job_id: str, body: LeaseRenewRequest) -> LeaseRenewResponse:
    """409 `lease_lost` if the lease already expired or was revoked."""
    not_implemented()


@router.get(
    "/auth/file",
    tags=["worker loop"],
    summary="Caddy forward_auth target for /inbox/* and /outbox/* on the tailnet listener",
    status_code=204,
    response_class=Response,
    responses={
        204: {
            "description": "Allowed: Caddy serves the file",
            "headers": {
                "X-Worker-Id": {
                    "description": "Id of the authenticated worker (for Caddy's access log)",
                    "schema": {"type": "string"},
                }
            },
        },
        **error_responses(401, 403),
    },
)
def authorize_file(
    forwarded_uri: str = Header(
        ..., alias="X-Forwarded-Uri", description="Path Caddy is about to serve, e.g. /inbox/x.mp4"
    ),
    forwarded_method: str | None = Header(None, alias="X-Forwarded-Method"),
) -> Response:
    """Caddy calls this (forward_auth) before serving a file, copying the
    worker's `Authorization: Bearer` header. 2xx allows; anything else is
    passed back to the worker as the answer.

    * `/inbox/<job_id>.<ext>` → allowed while the caller holds a
      download_raw lease for that job (or is the master backfilling).
    * `/outbox/<job_id>.mp4` → allowed for studio workers only.
    * Missing/unknown bearer → 401. Other paths, dot-files, `..`, other
      workers' jobs, methods other than GET/HEAD → 403.
    """
    not_implemented()


@router.post(
    "/jobs/{job_id}/failed",
    tags=["worker loop"],
    summary="Report an unrecoverable task error (a reviewer decides retry or discard)",
    response_model=JobStateResponse,
    responses=error_responses(400, 401, 404, 409),
)
def report_failure(job_id: str, body: FailedRequest) -> JobStateResponse:
    """Ends the lease named in the body (409 `lease_lost` if it is gone).
    The worker is never offered that task on that job again, whatever the
    scope.

    * `scope: "job"` (bad input: hash mismatch at the source, undecodable
      file) fails the job at once. `scope: "worker"` (the default: disk,
      local ffmpeg crash, network) re-offers the task to other workers; it
      fails the job only once two different workers reported `worker`
      scope for the same task on this job.
    * Failing the job is only possible from `received`, `proxy_ready` (any
      task) or `claimed` (the `process` lease): job → failed, `Job.failure`
      set, `Job.failed_from` records the state, other leases are revoked.
      The review UI offers retry (back to `failed_from`, `claimed` →
      `ready`) or discard.
    * Otherwise (worker scope below the threshold, or a state that cannot
      fail, e.g. a second holder's download after review) the job keeps its
      state (a `claimed` job goes back to `ready`) and `Job.failure` and
      `waiting_reason` are set.
    """
    not_implemented()


@router.post(
    "/jobs/{job_id}/holder-confirm",
    tags=["worker loop"],
    summary="I hold the raw and its SHA-256 matched",
    response_model=HolderConfirmResponse,
    responses=error_responses(400, 401, 404, 409, 422),
)
def holder_confirm(job_id: str, body: HolderConfirmRequest) -> HolderConfirmResponse:
    """Ends the download_raw lease. 422 `hash_mismatch` if the reported hash
    differs from the job's (the caller is dropped as holder and must delete
    its copy)."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/proxy",
    tags=["worker loop"],
    summary="Chunked upload of the 480p proxy (MP4)",
    response_model=ChunkAccepted,
    openapi_extra=_CHUNK_BODY,
    responses=error_responses(400, 401, 404, 409, 413, 422),
)
def upload_proxy(
    job_id: str,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    upload_length: int = Header(..., alias="Upload-Length"),
    upload_sha256: str = Header(..., alias="Upload-SHA256"),
    lease_id: str = Header(..., alias="Lease-Id"),
    frame_rate: float | None = Header(
        None,
        alias="Frame-Rate",
        gt=0,
        description="Proxy frames per second from ffprobe, e.g. 29.97 (stored as Job.frame_rate)",
    ),
) -> ChunkAccepted:
    """On the completing chunk: proxy stored, `proxy_available` true,
    `Job.frame_rate` set from the `Frame-Rate` header (send it on every
    chunk; the completing one counts), a `received` job moves to
    proxy_ready → awaiting_review, and the make_proxy lease ends. Upload
    the thumbnail *before* the proxy."""
    not_implemented()


@router.put(
    "/jobs/{job_id}/thumbnail",
    tags=["worker loop"],
    summary="Upload the review-queue thumbnail (one JPEG, single request)",
    status_code=204,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
    responses=error_responses(400, 401, 404, 409, 413),
)
def upload_thumbnail(job_id: str, lease_id: str = Header(..., alias="Lease-Id")) -> None:
    not_implemented()


@router.put(
    "/jobs/{job_id}/media-info",
    tags=["worker loop"],
    summary="Upload the raw's ffprobe report (JSON, single request)",
    status_code=204,
    responses=error_responses(400, 401, 404, 409, 413),
)
def upload_media_info(
    job_id: str, body: ProbeReport = Body(...), lease_id: str = Header(..., alias="Lease-Id")
) -> None:
    """Under the make_proxy lease, before the thumbnail and proxy. The body
    is ffprobe's `format` and `streams` for the raw with every location tag
    removed (`location_present` says there was one; the orchestrator strips
    them again). Stored as `Job.media_info`; sets `Job.frame_rate` while it
    is still empty (the proxy's `Frame-Rate` header then replaces it), and
    `Job.display_width`/`display_height` (the picture after the rotation
    note). The job's first report of a vertical video makes the bot quote
    it once with `AdminSettings.vertical_video_message` (LIVESTACK-50).
    Over 512 KB → 413. Machine activity: does not bump `Job.version`."""
    not_implemented()


@router.put(
    "/jobs/{job_id}/render-inputs",
    tags=["worker loop"],
    summary="Say what the clip about to be delivered was rendered from",
    status_code=204,
    responses=error_responses(400, 401, 404, 409, 422),
)
def report_render_inputs(
    job_id: str,
    body: RenderInputsReport = Body(...),
    lease_id: str = Header(..., alias="Lease-Id"),
) -> None:
    """Under the process lease, after rendering and before the outbox
    upload or the studio push (LIVESTACK-43). The values the clip was
    rendered from, the overlay texts as drawn, the overlay theme version
    (SHA-256 of the worker's tokens.css), the render options as used
    (rotation, framing, crop_position, no_audio; contract 2.6.0) and the
    clip's SHA-256. When that
    clip becomes a version it keeps these as `ClipVersion.render_inputs`
    (with the Settings' name choices from the claim). Without a report the
    version keeps the orchestrator's snapshot of the claim. 422 if
    `raw_sha256` is not the job's; no live process lease → 409
    `lease_lost`. Never changes the job's state or `Job.version`; a worker
    that gets an error delivers anyway."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/clip",
    tags=["worker loop"],
    summary="Chunked upload of the finished clip to the VPS outbox (fallback route)",
    response_model=ChunkAccepted,
    openapi_extra=_CHUNK_BODY,
    responses=error_responses(400, 401, 404, 409, 413, 422),
)
def upload_clip(
    job_id: str,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    upload_length: int = Header(..., alias="Upload-Length"),
    upload_sha256: str = Header(..., alias="Upload-SHA256"),
    lease_id: str = Header(..., alias="Lease-Id"),
) -> ChunkAccepted:
    """On the completing chunk: clip stored in the outbox, job claimed →
    uploaded (route `outbox`), process lease released, and a `deliver` task
    becomes available to the studio."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/original-upload",
    tags=["worker loop"],
    summary="Chunked upload of a raw a reviewer asked for (upload_original)",
    response_model=ChunkAccepted,
    openapi_extra=_CHUNK_BODY,
    responses=error_responses(400, 401, 404, 409, 413, 422),
)
def upload_original(
    job_id: str,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    upload_length: int = Header(..., alias="Upload-Length"),
    upload_sha256: str = Header(..., alias="Upload-SHA256"),
    lease_id: str = Header(..., alias="Lease-Id"),
) -> ChunkAccepted:
    """Under an upload_original lease (LIVESTACK-41 item 15). Upload-SHA256
    must be the job's sha256 (422 otherwise). On the completing chunk the
    raw is in originals/ and the lease ends; the job does not change and
    the VPS copy is never a holder."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/clip-preview",
    tags=["worker loop"],
    summary="Chunked upload of a clip's 480p preview (LIVESTACK-52), after delivery",
    response_model=ChunkAccepted,
    openapi_extra=_CHUNK_BODY,
    responses=error_responses(400, 401, 403, 404, 409, 413, 422),
)
def upload_clip_preview(
    job_id: str,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    upload_length: int = Header(..., alias="Upload-Length"),
    upload_sha256: str = Header(..., alias="Upload-SHA256"),
    clip_sha256: str = Header(
        ..., alias="Clip-SHA256", description="The SHA-256 of the clip the preview was made from"
    ),
) -> ChunkAccepted:
    """To ProcessTask.preview_upload_url, after the clip was delivered; no
    lease (the delivery ended it). Only the worker that rendered that clip
    version may send it (403), and only while it is the job's newest
    version (409 conflict: a reprocess replaced it; also re-checked on the
    completing chunk). On the completing chunk the preview is in
    previews/<job_id>.<clip sha256>.mp4 (Caddy /previews/*, signed-in
    users) and the older version's preview is deleted."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/clip-download-upload",
    tags=["worker loop"],
    summary='Chunked upload of a clip a reviewer asked for ("Baixar clipe", upload_clip)',
    response_model=ChunkAccepted,
    openapi_extra=_CHUNK_BODY,
    responses=error_responses(400, 401, 404, 409, 413, 422),
)
def upload_requested_clip(
    job_id: str,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    upload_length: int = Header(..., alias="Upload-Length"),
    upload_sha256: str = Header(..., alias="Upload-SHA256"),
    lease_id: str = Header(..., alias="Lease-Id"),
) -> ChunkAccepted:
    """Under an upload_clip lease (LIVESTACK-52). Upload-SHA256 must be the
    requested clip version's (422 otherwise). On the completing chunk the
    clip is in requested_clips/<job_id>.mp4 and the lease ends; the job
    does not change."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/clip-archived",
    tags=["delivery"],
    summary="Master: confirm one clip version is in the archive (sha256 checked)",
    response_model=JobStateResponse,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
def clip_archived(job_id: str, body: ClipArchivedRequest) -> JobStateResponse:
    """Master only (403 otherwise), under its archive_clip lease. Marks the
    clip version with that sha256 archived and ends the lease; 422
    hash_mismatch when the sha256 is no version of this job (the lease
    stays, so the master can fetch from another source). Archived clips
    may then be evicted by the workers that keep them, and the outbox copy
    may go once the studio has ACKed it. The job's state does not change."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/clip-withdrawn",
    tags=["delivery"],
    summary="Studio: nothing of a discarded job's clip is left in the clip folder",
    response_model=JobStateResponse,
    responses=error_responses(400, 401, 403, 404),
)
def clip_withdrawn(job_id: str, body: ClipWithdrawnRequest) -> JobStateResponse:
    """Studio role only (403 otherwise). Answers what the heartbeat's
    `clips_to_withdraw` asked (LIVESTACK-90): the clip is out of
    latest.m3u and every file of it is deleted (or none was there).
    `Job.studio_withdrawal` becomes `withdrawn` and the clip is no longer
    listed. Not sent while a file is still held open. Repeating it, or
    sending it for a job that is not waiting for it (restored meanwhile),
    is a no-op 200. The job's state does not change."""
    not_implemented()


@router.post(
    "/jobs/{job_id}/delivered",
    tags=["delivery"],
    summary="Studio ACK after a direct push from a worker",
    response_model=JobStateResponse,
    responses=error_responses(400, 401, 403, 404, 409),
)
def delivered(job_id: str, body: DeliveredRequest = Body(...)) -> JobStateResponse:
    """Studio role only (403 otherwise). Accepted from `claimed` (the
    orchestrator records claimed → uploaded → delivered, route `direct`)
    or from `uploaded`. Then → done. Repeating the call is a no-op 200.
    For a job discarded meanwhile: 409 as for any other state, and the
    clip named is listed for withdrawal (LIVESTACK-90)."""
    not_implemented()
