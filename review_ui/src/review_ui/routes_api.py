"""JSON endpoints called by the job page's scripts.

The browser cannot reach the orchestrator's API (Caddy only routes /review*
to this service), so these endpoints relay the calls, as the same reviewer.

Every endpoint that changes something requires a JSON body. Browsers send
the session cookie on same-site requests only (SameSite=Lax), and
a plain HTML form on another site cannot send `Content-Type:
application/json` without a CORS preflight, which we never allow. That
stops cross-site request forgery without tokens.
"""

import json

from fastapi import APIRouter, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from review_ui.catalog import text
from review_ui.errors import UiRequestError
from review_ui.job_view import describe_waiting_reason, discard_message, save_message
from review_ui.orchestrator_client import VERSION_ACTIONS
from review_ui.pass_clock_view import (
    overlay_preview_data,
    overlay_preview_pass_data,
    pass_clock_box,
)
from review_ui.pass_result_view import pass_result_box
from review_ui.presence_view import presence_sentence
from review_ui.request_context import orchestrator_for, render_fragment
from review_ui.routes_job import build_passagem_help
from review_ui.templating import media_url
from shared.models import (
    Job,
    MusicChoice,
    ReviewAction,
    ReviewUpdate,
    VersionActionRequest,
    utc_now,
)

router = APIRouter(prefix="/review/api")

# What the page says after each successful action.
SUCCESS_MESSAGES = {action: text(f"action_done.{action.value}") for action in ReviewAction}


async def read_json_body(request: Request) -> dict:
    content_type = request.headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() != "application/json":
        raise UiRequestError(415, "validation_error", text("error.send_as_json"))
    try:
        body = json.loads(await request.body() or b"{}")
    except json.JSONDecodeError as error:
        raise UiRequestError(400, "validation_error", text("error.body_not_json")) from error
    if not isinstance(body, dict):
        raise UiRequestError(400, "validation_error", text("error.body_not_object"))
    return body


@router.patch("/jobs/{job_id}/review")
async def update_review(request: Request, job_id: str) -> JSONResponse:
    body = await read_json_body(request)
    try:
        update = ReviewUpdate.model_validate(body)
    except ValidationError as error:
        # Checked here too so an obviously bad request (e.g. out <= in)
        # gets a clear message without a round trip.
        # Pydantic's sentences are English: they go after the pt-BR words.
        messages = "; ".join(item["msg"] for item in error.errors())
        people_text = f"{text('error.validation_error')} ({messages})"
        raise UiRequestError(400, "validation_error", people_text) from error
    orchestrator = orchestrator_for(request)
    # The orchestrator call blocks, so it runs in a worker thread.
    job = await run_in_threadpool(orchestrator.update_review, job_id, update)
    message = SUCCESS_MESSAGES[update.action]
    if update.action == ReviewAction.SAVE:
        message = save_message(job)
    if update.action == ReviewAction.DISCARD:
        message = discard_message(job)
    return JSONResponse(
        {
            "job": job.model_dump(mode="json"),
            "message": message,
            # A save on a job with a clip reloads the page, so the warning
            # about the clip on air (LIVESTACK-43) appears at once.
            "refresh_page": update.action == ReviewAction.SAVE and job.clip_inputs is not None,
        }
    )


# What the page says after each version action (LIVESTACK-92).
VERSION_ACTION_MESSAGES = {
    "publish-held-version": "action_done.publish_held",
    "drop-held-version": "action_done.drop_held",
    "roll-back-version": "action_done.roll_back",
}


@router.post("/jobs/{job_id}/versions/{action}")
async def version_action(request: Request, job_id: str, action: str) -> JSONResponse:
    """ "Publicar", "Descartar esta versão", "Voltar para a versão anterior" (js/versions.js)."""
    if action not in VERSION_ACTIONS:
        raise UiRequestError(404, "not_found", text("error.not_found"))
    body = await read_json_body(request)
    try:
        version_request = VersionActionRequest.model_validate(body)
    except ValidationError as error:
        messages = "; ".join(item["msg"] for item in error.errors())
        people_text = f"{text('error.validation_error')} ({messages})"
        raise UiRequestError(400, "validation_error", people_text) from error
    orchestrator = orchestrator_for(request)
    job = await run_in_threadpool(orchestrator.version_action, job_id, action, version_request)
    message_key = VERSION_ACTION_MESSAGES[action]
    # "Voltando para a versão {version}": the version that is current now.
    version = job.clip.version if job.clip is not None else None
    return JSONResponse(
        {"job": job.model_dump(mode="json"), "message": text(message_key, version=version)}
    )


@router.put("/jobs/{job_id}/presence")
async def ping_presence(request: Request, job_id: str) -> JSONResponse:
    """The job page is still open (every ~20 s, js/presence.js; LIVESTACK-51).
    Answers who else is on the video, as the sentence the page shows (null
    when nobody is)."""
    await read_json_body(request)
    orchestrator = orchestrator_for(request)
    others = await run_in_threadpool(orchestrator.ping_presence, job_id)
    return JSONResponse(
        {
            "others": [reviewer.model_dump(mode="json") for reviewer in others],
            "sentence": presence_sentence(others),
        }
    )


@router.post("/jobs/{job_id}/presence/leave")
async def leave_presence(request: Request, job_id: str) -> JSONResponse:
    """The job page is closing (a keepalive request on pagehide)."""
    await read_json_body(request)
    await run_in_threadpool(orchestrator_for(request).leave_presence, job_id)
    return JSONResponse({"left": True})


@router.post("/jobs/{job_id}/render-now")
async def render_now(request: Request, job_id: str) -> JSONResponse:
    """ "Renderizar agora" in the status strip (LIVESTACK-62): the render that
    waits for the official result goes now. The page reloads afterwards."""
    await read_json_body(request)
    orchestrator = orchestrator_for(request)
    job = await run_in_threadpool(orchestrator.render_now, job_id)
    return JSONResponse(
        {"job": job.model_dump(mode="json"), "message": text("result_hold.released")}
    )


@router.post("/jobs/{job_id}/keep-music")
async def keep_music(request: Request, job_id: str) -> JSONResponse:
    """ "Processar sem remover a música" (LIVESTACK-87): save "Música: manter" now.

    For a job waiting for a PC with the music pack. Only the music choice
    is sent; everything else of the review stays as saved.
    """
    orchestrator = orchestrator_for(request)

    def save_keep() -> Job:
        job = orchestrator.get_job(job_id)
        update = ReviewUpdate(
            expected_version=job.version, action=ReviewAction.SAVE, music=MusicChoice.KEEP
        )
        return orchestrator.update_review(job_id, update)

    job = await run_in_threadpool(save_keep)
    return JSONResponse({"job": job.model_dump(mode="json"), "message": text("music_wait.done")})


@router.post("/jobs/{job_id}/regenerate-proxy")
async def regenerate_proxy(request: Request, job_id: str) -> JSONResponse:
    await read_json_body(request)
    orchestrator = orchestrator_for(request)
    answer = await run_in_threadpool(orchestrator.regenerate_proxy, job_id)
    body = answer.model_dump(mode="json")
    if answer.waiting_reason:
        # The orchestrator's reason is English; the page shows this instead.
        described = describe_waiting_reason(answer.waiting_reason)
        body["waiting_text"] = " ".join(part for part in (described.text, described.detail) if part)
    return JSONResponse(body, status_code=202)


def _original_answer(request: Request, answer) -> JSONResponse:
    """The orchestrator's OriginalDownload or ClipDownload, with a link the browser can use."""
    body = answer.model_dump(mode="json")
    body["download_url"] = media_url(
        request.app.state.settings.public_base_url, answer.download_url
    )
    return JSONResponse(body)


@router.post("/jobs/{job_id}/original")
async def request_original(request: Request, job_id: str) -> JSONResponse:
    """ "Baixar original" (LIVESTACK-41 item 15)."""
    await read_json_body(request)
    orchestrator = orchestrator_for(request)
    return _original_answer(request, await run_in_threadpool(orchestrator.request_original, job_id))


@router.get("/jobs/{job_id}/original")
async def original_status(request: Request, job_id: str) -> JSONResponse:
    """Polled by the job page while the original is being prepared."""
    orchestrator = orchestrator_for(request)
    return _original_answer(request, await run_in_threadpool(orchestrator.get_original, job_id))


@router.post("/jobs/{job_id}/clip-download")
async def request_clip_download(request: Request, job_id: str) -> JSONResponse:
    """ "Baixar clipe" (LIVESTACK-52); the same answer shape as the original's."""
    await read_json_body(request)
    orchestrator = orchestrator_for(request)
    answer = await run_in_threadpool(orchestrator.request_clip_download, job_id)
    return _original_answer(request, answer)


@router.get("/jobs/{job_id}/clip-download")
async def clip_download_status(request: Request, job_id: str) -> JSONResponse:
    """Polled by the page while the clip is being prepared."""
    orchestrator = orchestrator_for(request)
    answer = await run_in_threadpool(orchestrator.get_clip_download, job_id)
    return _original_answer(request, answer)


@router.get("/jobs/{job_id}/passagem-help")
def passagem_help(
    request: Request,
    job_id: str,
    prova: str = Query("", max_length=200),
    car_number: int | None = Query(None, ge=0, le=9999),
    passagem: int | None = Query(None, ge=1, le=999),
) -> JSONResponse:
    """The "Outros vídeos de <prova>, carro <n>" panel for what the form says
    now, saved or not (LIVESTACK-45). The page swaps `html` in and shows
    `warnings` next to the passagem field and the "Pronto" button."""
    orchestrator = orchestrator_for(request)
    job = orchestrator.get_job(job_id)
    panel = build_passagem_help(orchestrator, job, prova, car_number, passagem)
    return JSONResponse(
        {
            "html": render_fragment(request, "_passagem_help.html", {"help": panel}),
            "warnings": panel.warnings if panel else [],
            # The same warnings with the job page of the video each is about.
            "warning_items": [
                {"text": warning.text, "url": warning.other_video_url}
                for warning in (panel.warning_items if panel else [])
            ],
            "suggestion": panel.suggestion if panel else None,
        }
    )


@router.get("/jobs/{job_id}/pass-blocks")
def pass_blocks(
    request: Request,
    job_id: str,
    prova: str = Query("", max_length=64),
    car_number: int | None = Query(None, ge=0, le=9999),
    passagem: int | None = Query(None, ge=1, le=999),
) -> JSONResponse:
    """The blocks "Resultado da passagem" and "Cronômetro" (with the speed mark for
    AVF, LIVESTACK-67) for what the form says now, saved or not (LIVESTACK-53).
    `result_html` / `clock_html` are the blocks as the page draws them, or
    null when the prova has none; `preview` is the overlay preview's result
    line, official time and speed. The page keeps
    the fields the reviewer already set (js/pass_blocks.js)."""
    answer = orchestrator_for(request).pass_preview(
        job_id, prova.strip() or None, car_number, passagem
    )
    now = utc_now()
    result_box = pass_result_box(answer.pass_result, now)
    clock_box = pass_clock_box(
        answer.pass_clock, now, result_box_shown=result_box is not None, speed=answer.pass_speed
    )
    return JSONResponse(
        {
            "result_html": (
                render_fragment(request, "_pass_result.html", {"pass_box": result_box})
                if result_box
                else None
            ),
            "clock_html": (
                render_fragment(request, "_pass_clock.html", {"clock_box": clock_box})
                if clock_box
                else None
            ),
            "preview": overlay_preview_pass_data(
                answer.pass_result, answer.pass_clock, answer.pass_speed
            ),
        }
    )


@router.get("/jobs/{job_id}/overlay-preview")
def get_overlay_preview(request: Request, job_id: str) -> JSONResponse:
    """The overlay preview's server texts, fetched again by the page after a save."""
    job = orchestrator_for(request).get_job(job_id)
    return JSONResponse(overlay_preview_data(job))


@router.get("/teams/{car_number}")
def get_team(request: Request, car_number: int = Path(ge=0, le=9999)) -> JSONResponse:
    team = orchestrator_for(request).get_team(car_number)
    if team is None:
        message = text("error.car_not_in_teams", car_number=car_number)
        raise UiRequestError(404, "not_found", message)
    return JSONResponse(team.model_dump(mode="json"))
