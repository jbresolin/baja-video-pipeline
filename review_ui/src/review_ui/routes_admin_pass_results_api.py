"""JSON endpoints behind the pass-results form on Settings (LIVESTACK-77).

    GET  /review/api/admin/pass-results/tables          the event's results tables
    GET  /review/api/admin/pass-results/tables/{id}     one table's columns
    POST /review/api/admin/pass-results/check           {config_text} → each problem, in pt-BR
    POST /review/api/admin/pass-results/preview         {config_text, prova_id, car_number,
                                                         passagem} → "Testar", unsaved

The browser cannot reach the orchestrator, so each one relays an
orchestrator admin route as the signed-in admin (a reviewer gets the
orchestrator's 403) and answers what pass_results_configurator_view.py
makes of it. Nothing here saves: the form writes its changes into the JSON
box, and "Salvar" posts the box like before (routes_admin_pass_results.py).
The POSTs need a JSON body, like every /review/api/ endpoint (routes_api.py).
"""

from fastapi import APIRouter, Path, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from review_ui.catalog import text
from review_ui.errors import UiRequestError
from review_ui.orchestrator_client import OrchestratorError
from review_ui.pass_results_configurator_view import (
    check_answer,
    columns_answer,
    preview_answer,
    preview_refusal,
    tables_answer,
)
from review_ui.request_context import admin_client_for, orchestrator_for
from review_ui.routes_api import read_json_body
from shared.models import MAX_PASS_RESULTS_CONFIG_LENGTH, PassResultTestRequest, utc_now

router = APIRouter(prefix="/review/api/admin/pass-results")


def _config_text(body: dict) -> str:
    """The form's text: a string, not longer than a save accepts."""
    config_text = body.get("config_text")
    if not isinstance(config_text, str) or len(config_text) > MAX_PASS_RESULTS_CONFIG_LENGTH:
        raise UiRequestError(400, "validation_error", text("error.validation_error"))
    return config_text


@router.get("/tables")
def list_tables(request: Request) -> JSONResponse:
    listing = admin_client_for(request).results_tables()
    return JSONResponse(tables_answer(listing))


@router.get("/tables/{short_id}")
def table_columns(
    request: Request, short_id: str = Path(pattern=r"^[A-Za-z0-9]{1,3}$")
) -> JSONResponse:
    columns = admin_client_for(request).results_table_columns(short_id)
    return JSONResponse(columns_answer(columns))


@router.post("/check")
async def check_config(request: Request) -> JSONResponse:
    config_text = _config_text(await read_json_body(request))
    admin = admin_client_for(request)
    check = await run_in_threadpool(admin.check_pass_results_config, config_text)
    return JSONResponse(check_answer(check))


@router.post("/preview")
async def preview(request: Request) -> JSONResponse:
    body = await read_json_body(request)
    try:
        test = PassResultTestRequest(
            prova_id=body.get("prova_id"),
            car_number=body.get("car_number"),
            passagem=body.get("passagem"),
            config_text=_config_text(body),
        )
    except ValidationError as error:
        raise UiRequestError(
            400, "validation_error", text("pass_results.test.missing_fields")
        ) from error
    admin = admin_client_for(request)
    try:
        answer = await run_in_threadpool(admin.run_pass_result_test, test)
    except OrchestratorError as error:
        if error.status_code == 422 and error.details.get("problem"):
            # The form's text does not pass the check: the problems show
            # beside their fields; the preview says it could not run.
            return JSONResponse(preview_refusal(error))
        raise
    # The names the clip shows for the car (None when the teams table lacks it).
    team = await run_in_threadpool(orchestrator_for(request).get_team, test.car_number)
    return JSONResponse(preview_answer(test, answer, team, utc_now()))
