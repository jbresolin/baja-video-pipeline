"""Contract: admin Enrollment, Workers and Settings pages, and the admin audit (LIVESTACK-37).

POST /admin/enrollment-tokens (issuing a token) is in routes_intake_enrollment.
"""

from fastapi import APIRouter, Path, Query

from shared.models import (
    AdminArea,
    EnrollmentTokenInfo,
    EnrollmentTokensResponse,
    EventsResponse,
    MusicPackActionRequest,
    PassResultsConfigCheckRequest,
    PassResultsConfigCheckResponse,
    PassResultsSettings,
    PassResultTestRequest,
    PassResultTestResponse,
    ResultsSyncReport,
    ResultsTableColumnsResponse,
    ResultsTablesResponse,
    SettingsResponse,
    UpdatePassResultsConfigRequest,
    UpdateSettingsRequest,
    UpdateWorkerRequest,
    Worker,
)
from tools.openapi_contract.auth import error_responses, not_implemented
from tools.openapi_contract.routes_admin_people import ADMIN_ONLY

router = APIRouter()


@router.get(
    "/admin/enrollment-tokens",
    tags=["enrollment"],
    summary="Every enrollment token: unused, used (by which worker), expired or revoked",
    response_model=EnrollmentTokensResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403),
)
def list_enrollment_tokens() -> EnrollmentTokensResponse:
    not_implemented()


@router.post(
    "/admin/enrollment-tokens/{token_id}/revoke",
    tags=["enrollment"],
    summary="Revoke a token nobody used yet",
    response_model=EnrollmentTokenInfo,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403, 404, 409),
)
def revoke_enrollment_token(token_id: str) -> EnrollmentTokenInfo:
    """A revoked token gets 401 `enrollment_token_invalid` at /enroll. A used
    token → 409 `conflict` (revoke the worker instead). Revoking twice is
    harmless."""
    not_implemented()


@router.patch(
    "/admin/workers/{worker_id}",
    tags=["admin"],
    summary="Set a worker's display name (shown everywhere instead of the host name)",
    response_model=Worker,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403, 404),
)
def rename_worker(worker_id: str, body: UpdateWorkerRequest) -> Worker:
    """`Worker.name` is the display name: every page, event line and the
    fleet show it, with `Worker.hostname` (as reported at enrollment) as
    secondary text. Revoked workers can be renamed too. Recorded in the
    audit as `worker_renamed`."""
    not_implemented()


@router.post(
    "/admin/workers/{worker_id}/make-master",
    tags=["admin"],
    summary="Make this worker the master; the current master becomes a worker",
    response_model=Worker,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403, 404, 409),
)
def make_master(worker_id: str) -> Worker:
    """One master at a time: in one step the worker becomes `master` and the
    current master `worker` (its `archive_clip` leases end). Both PCs learn
    it from their next heartbeat answer (`HeartbeatResponse.role`), save it
    and restart; no config edit. Only between master and worker: a studio
    (other tailnet tag, needs a new enrollment) or a revoked worker → 409
    `conflict`. Promoting the master again changes nothing. Audited as
    `master_changed`."""
    not_implemented()


@router.post(
    "/admin/workers/{worker_id}/music-pack",
    tags=["admin"],
    summary="Ask a worker to install (or repair) or remove its optional music pack",
    response_model=Worker,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403, 404, 409),
)
def request_music_pack_action(worker_id: str, body: MusicPackActionRequest) -> Worker:
    """Frota's "Instalar remoção de música" and "Remover" (LIVESTACK-87). The
    request is stored with a fresh id and repeated in the worker's heartbeat
    answers (`HeartbeatResponse.music_pack_command`) until its report names
    that id (`MusicPackReport.last_command_id`); meanwhile
    `Worker.music_pack.pending_action` shows it. A new request replaces one
    still waiting. 409 `conflict`: a revoked worker, one that never reported
    a music pack (before 0.13.0), or an install on a PC that reported
    `unsupported` (no NVIDIA GPU with 4 GB). The pack downloads the Bandit v2
    weights (CC BY-SA 4.0) from Zenodo onto that PC; the page shows the
    attribution before asking. Audited as `music_pack_requested`."""
    not_implemented()


@router.post(
    "/admin/workers/{worker_id}/revoke",
    tags=["admin"],
    summary="Revoke a worker: its bearer token stops working",
    response_model=Worker,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403, 404),
)
def revoke_worker(worker_id: str) -> Worker:
    """Every call with the worker's token then answers 401. Its leases end
    (their tasks go to other workers) and it stops being a holder of any
    raw. Removing the device from the tailnet stays manual (Tailscale admin
    console). Revoking twice is harmless."""
    not_implemented()


@router.get(
    "/admin/settings",
    tags=["admin"],
    summary="Editable settings, plus Evolution state, secrets configured/missing, disk use",
    response_model=SettingsResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403),
)
def get_settings() -> SettingsResponse:
    """Secrets (Evolution key, Tailscale OAuth secret, webhook secret, admin
    token) stay in .env and are never sent: only "configured" or "missing".
    The settings' .env values are first-start defaults only."""
    not_implemented()


@router.patch(
    "/admin/settings",
    tags=["admin"],
    summary="Change intake mode, inbox soft cap, proxy eviction threshold or installer URL",
    response_model=SettingsResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403),
)
def update_settings(body: UpdateSettingsRequest) -> SettingsResponse:
    """`inbox_hold_gb` must not exceed BVP_INBOX_CAP_GB (400). A new
    `event_id` (or API address) syncs provas and teams at once; a failed
    sync does not undo the change (see `status.results_sync`)."""
    not_implemented()


@router.post(
    "/admin/results-sync",
    tags=["admin"],
    summary="Fetch the configured event's provas and teams from the Baja results API now",
    response_model=ResultsSyncReport,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403, 422, 503),
)
def sync_from_results_api() -> ResultsSyncReport:
    """Also runs by itself when the event id changes and every 6 h while one
    is set. Provas are keyed by the API's prova id, teams by car number; a
    sync adds and renames, and marks rows the API stopped listing inactive
    (never deletes them). Admin corrections of synced teams are kept.

    No event id set → 400. Event id unknown to the API → 422 (details: the
    report). API unreachable or rate-limited → 503 `upstream_error`. The
    report is kept either way (GET /admin/settings, `status.results_sync`).
    """
    not_implemented()


@router.get(
    "/admin/pass-results",
    tags=["admin"],
    summary="The pass-results configuration and how fetching each prova's results goes",
    response_model=PassResultsSettings,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403),
)
def get_pass_results() -> PassResultsSettings:
    """LIVESTACK-47. `config_text` exactly as saved ("" = none). One entry per
    configured prova: our prova with that results API id (null when none was
    synced), its table ("26BR_MAN"), whether jobs need it now (then it is
    fetched every 30 s, every 5 min once the event is finished) and the
    last fetch: when, whether it worked, the error, since when it fails."""
    not_implemented()


@router.put(
    "/admin/pass-results/config",
    tags=["admin"],
    summary="Replace the pass-results configuration (a JSON text, checked before it is stored)",
    response_model=PassResultsSettings,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403, 422),
)
def update_pass_results_config(body: UpdatePassResultsConfigRequest) -> PassResultsSettings:
    """A configuration that is not valid answers 422 `validation_error` with
    `details` = {`path` (e.g. "provas.MAN.result.decimals"), `problem` (one of
    not_json, wrong_type, unknown_key, missing_key, empty_text, too_long,
    out_of_range, not_one_of, bad_id, bad_name, nothing_to_show,
    speed_needs_clock, more_than_and_at_most, not_with_verdict,
    count_needs_verdict, empty_verdict, same_verdict_word, not_both,
    not_with_clock), and the problem's own values (`line`/`column` for
    not_json, `expected`, `minimum`/`maximum`, `more_than`/`maximum`,
    `choices`, `allowed`, `max_length`, `refused_key`, `other_key`, `word`)};
    the one in force stays. Audited as `pass_results_config_updated`.
    Shape: docs/design.md §32 (the `speed` block: §40, `seconds_before_end`:
    §42, a `verdict` result: §43, when the result appears: §45)."""
    not_implemented()


@router.post(
    "/admin/pass-results/test",
    tags=["admin"],
    summary='"Testar": the result line for one prova, car and passagem, from live data',
    response_model=PassResultTestResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403, 422),
)
def test_pass_result(body: PassResultTestRequest) -> PassResultTestResponse:
    """Fetches the prova's table now (an answer from the last 5 s is reused)
    and builds the text exactly as a render would, with the car's row as the
    API sent it. `config_text`, when given, is tried instead of the saved
    configuration (422 as for PUT …/config when it is not valid)."""
    not_implemented()


@router.post(
    "/admin/pass-results/check",
    tags=["admin"],
    summary="Check a pass-results configuration without saving it, one problem per part",
    response_model=PassResultsConfigCheckResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403),
)
def check_pass_results_config(
    body: PassResultsConfigCheckRequest,
) -> PassResultsConfigCheckResponse:
    """LIVESTACK-77, the Settings form. Runs the check a save runs (PUT
    …/config) on each part of the document: the top level, `penalties`, then
    each prova in order. `problems` holds each part's first problem as
    {`path`, `problem`, `message` (English), `details`} where `details` is
    exactly what a save's 422 would carry for it; `valid` is true exactly
    when a save of the same text is accepted, and the problem a save would
    report is always among `problems`. Nothing is stored."""
    not_implemented()


@router.get(
    "/admin/pass-results/tables",
    tags=["admin"],
    summary="The event's results tables, as the results API lists them",
    response_model=ResultsTablesResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(401, 403),
)
def list_results_tables() -> ResultsTablesResponse:
    """LIVESTACK-77. evento.php's `resultados` for the Settings' event: each
    table's id ("26BR_MAN"), `short_id` (what the configuration's
    `resultado` holds, "MAN"), name and provas. The API is asked at most
    once a minute; when it fails, the last good list (or none) comes back
    with `error`/`error_code`. No event set: an empty answer."""
    not_implemented()


@router.get(
    "/admin/pass-results/tables/{resultado}",
    tags=["admin"],
    summary="One results table's columns (header and kind), fetched now",
    response_model=ResultsTableColumnsResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403),
)
def results_table_columns(
    resultado: str = Path(pattern=r"^[A-Za-z0-9]{1,3}$"),
) -> ResultsTableColumnsResponse:
    """LIVESTACK-77. `resultado` is the configuration's short id ("MAN"); the
    table is "<event>_<resultado>". Fetched like "Testar" does (an answer
    from the last 5 s is reused) and stored like any fetched table. Without
    an answer `problem` is `no_event` or `not_fetched`, and `fetch` says how
    the last try went."""
    not_implemented()


@router.get(
    "/admin/audit",
    tags=["admin"],
    summary="The newest admin changes (newest first), optionally of one admin page",
    response_model=EventsResponse,
    dependencies=ADMIN_ONLY,
    responses=error_responses(400, 401, 403),
)
def admin_audit(
    area: AdminArea | None = Query(None),
    limit: int = Query(20, ge=1, le=500),
) -> EventsResponse:
    """Events whose actor is "admin" (the token) or "admin:<username>"; each
    carries `details: {before, after}`. Unlike GET /events: newest first."""
    not_implemented()
