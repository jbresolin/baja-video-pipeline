"""The admin pages' calls to the orchestrator (/admin/*), as the signed-in admin.

Same rules as OrchestratorClient: the browser's session goes along as a
bearer token, and the orchestrator decides (403 for a reviewer).
"""

from urllib.parse import quote

from review_ui.orchestrator_client import OrchestratorClient
from shared.models import (
    AdminArea,
    Contact,
    ContactCreated,
    ContactsResponse,
    ContactStatus,
    CreateContactRequest,
    CreateEnrollmentTokenRequest,
    CreateProvaRequest,
    CreateUserRequest,
    EnrollmentTokenCreated,
    EnrollmentTokensResponse,
    Event,
    EventsResponse,
    MusicPackAction,
    MusicPackActionRequest,
    PassResultsConfigCheckRequest,
    PassResultsConfigCheckResponse,
    PassResultsSettings,
    PassResultTestRequest,
    PassResultTestResponse,
    Prova,
    ProvasResponse,
    ReorderProvasRequest,
    ResultsSyncReport,
    ResultsTableColumnsResponse,
    ResultsTablesResponse,
    SaveTeamRequest,
    SettingsResponse,
    TeamRow,
    TeamsResponse,
    UpdateContactRequest,
    UpdatePassResultsConfigRequest,
    UpdateProvaRequest,
    UpdateSettingsRequest,
    UpdateUserRequest,
    UpdateWorkerRequest,
    User,
    UsersResponse,
    WelcomeSendResponse,
    Worker,
)


def _segment(value: str | int) -> str:
    return quote(str(value), safe="")


def _body(model) -> dict:
    # Only what the form actually set: a field left out keeps its value,
    # an explicit None (e.g. "no default prova") clears it.
    return model.model_dump(mode="json", exclude_unset=True)


class AdminClient(OrchestratorClient):
    # --- Users ---

    def users(self) -> list[User]:
        return self._parse(UsersResponse, self._request("GET", "/admin/users")).users

    def create_user(self, request: CreateUserRequest) -> User:
        return self._parse(User, self._request("POST", "/admin/users", json=_body(request)))

    def update_user(self, username: str, request: UpdateUserRequest) -> User:
        path = f"/admin/users/{_segment(username)}"
        return self._parse(User, self._request("PATCH", path, json=_body(request)))

    # --- Contacts ---

    def contacts(self, status: ContactStatus | None = None) -> ContactsResponse:
        """The contacts, and whether a welcome message is set (to enable its controls)."""
        params = {"status": status.value} if status else {}
        response = self._request("GET", "/admin/contacts", params=params)
        return self._parse(ContactsResponse, response)

    def create_contact(self, request: CreateContactRequest) -> ContactCreated:
        """The new contact; `welcome` says what happened to the welcome message, if asked."""
        response = self._request("POST", "/admin/contacts", json=_body(request))
        return self._parse(ContactCreated, response)

    def send_welcome(self, phone: str) -> WelcomeSendResponse:
        """ "Enviar boas-vindas": 200 even when Evolution refused (welcome.sent false)."""
        path = f"/admin/contacts/{_segment(phone)}/welcome"
        return self._parse(WelcomeSendResponse, self._request("POST", path))

    def update_contact(self, phone: str, request: UpdateContactRequest) -> Contact:
        path = f"/admin/contacts/{_segment(phone)}"
        return self._parse(Contact, self._request("PATCH", path, json=_body(request)))

    # --- Provas ---

    def create_prova(self, name: str) -> Prova:
        body = _body(CreateProvaRequest(name=name))
        return self._parse(Prova, self._request("POST", "/admin/provas", json=body))

    def update_prova(self, prova_id: int, request: UpdateProvaRequest) -> Prova:
        path = f"/admin/provas/{_segment(prova_id)}"
        return self._parse(Prova, self._request("PATCH", path, json=_body(request)))

    def reorder_provas(self, prova_ids: list[int]) -> list[Prova]:
        body = _body(ReorderProvasRequest(prova_ids=prova_ids))
        return self._parse(
            ProvasResponse, self._request("PUT", "/admin/provas/order", json=body)
        ).provas

    # --- Teams ---

    def teams(self) -> list[TeamRow]:
        return self._parse(TeamsResponse, self._request("GET", "/admin/teams")).teams

    def save_team(self, car_number: int, request: SaveTeamRequest) -> TeamRow:
        path = f"/admin/teams/{_segment(car_number)}"
        return self._parse(TeamRow, self._request("PUT", path, json=_body(request)))

    def delete_team(self, car_number: int) -> None:
        self._request("DELETE", f"/admin/teams/{_segment(car_number)}")

    def sync_from_results_api(self) -> ResultsSyncReport:
        """Fetch the configured event's provas and teams now (the Sync button)."""
        return self._parse(ResultsSyncReport, self._request("POST", "/admin/results-sync"))

    # --- Enrollment and workers ---

    def enrollment_tokens(self) -> EnrollmentTokensResponse:
        response = self._request("GET", "/admin/enrollment-tokens")
        return self._parse(EnrollmentTokensResponse, response)

    def create_enrollment_token(
        self, request: CreateEnrollmentTokenRequest
    ) -> EnrollmentTokenCreated:
        # model_dump without exclude_unset: role and validity have defaults
        # the form always shows, so send them explicitly.
        body = request.model_dump(mode="json")
        response = self._request("POST", "/admin/enrollment-tokens", json=body)
        return self._parse(EnrollmentTokenCreated, response)

    def revoke_enrollment_token(self, token_id: str) -> None:
        self._request("POST", f"/admin/enrollment-tokens/{_segment(token_id)}/revoke")

    def rename_worker(self, worker_id: str, name: str) -> Worker:
        body = _body(UpdateWorkerRequest(name=name))
        path = f"/admin/workers/{_segment(worker_id)}"
        return self._parse(Worker, self._request("PATCH", path, json=body))

    def make_master(self, worker_id: str) -> Worker:
        """ "Tornar master": this worker becomes the master, the current one a worker."""
        response = self._request("POST", f"/admin/workers/{_segment(worker_id)}/make-master")
        return self._parse(Worker, response)

    def request_music_pack(self, worker_id: str, action: MusicPackAction) -> Worker:
        """Ask a worker PC to install (or repair) or remove its music pack (LIVESTACK-87)."""
        body = _body(MusicPackActionRequest(action=action))
        path = f"/admin/workers/{_segment(worker_id)}/music-pack"
        return self._parse(Worker, self._request("POST", path, json=body))

    def revoke_worker(self, worker_id: str) -> Worker:
        response = self._request("POST", f"/admin/workers/{_segment(worker_id)}/revoke")
        return self._parse(Worker, response)

    # --- Settings and audit ---

    def settings(self) -> SettingsResponse:
        return self._parse(SettingsResponse, self._request("GET", "/admin/settings"))

    def update_settings(self, request: UpdateSettingsRequest) -> SettingsResponse:
        response = self._request("PATCH", "/admin/settings", json=_body(request))
        return self._parse(SettingsResponse, response)

    # --- Pass results in the overlay (LIVESTACK-47) ---

    def pass_results(self) -> PassResultsSettings:
        """The configuration as saved, and each configured prova's fetch status."""
        return self._parse(PassResultsSettings, self._request("GET", "/admin/pass-results"))

    def update_pass_results_config(self, config_text: str) -> PassResultsSettings:
        """Replace the configuration; a bad one is 422 with details {path, problem, ...}."""
        body = _body(UpdatePassResultsConfigRequest(config_text=config_text))
        response = self._request("PUT", "/admin/pass-results/config", json=body)
        return self._parse(PassResultsSettings, response)

    def run_pass_result_test(self, request: PassResultTestRequest) -> PassResultTestResponse:
        """ "Testar": the text for one prova, car and passagem, with `config_text` if sent."""
        response = self._request("POST", "/admin/pass-results/test", json=_body(request))
        return self._parse(PassResultTestResponse, response)

    # --- The pass-results form on Settings (LIVESTACK-77) ---

    def check_pass_results_config(self, config_text: str) -> PassResultsConfigCheckResponse:
        """The check a save runs, one problem per part; nothing is stored."""
        body = _body(PassResultsConfigCheckRequest(config_text=config_text))
        response = self._request("POST", "/admin/pass-results/check", json=body)
        return self._parse(PassResultsConfigCheckResponse, response)

    def results_tables(self) -> ResultsTablesResponse:
        """The event's results tables, as the results API lists them."""
        response = self._request("GET", "/admin/pass-results/tables")
        return self._parse(ResultsTablesResponse, response)

    def results_table_columns(self, short_id: str) -> ResultsTableColumnsResponse:
        """One table's columns ("MAN" → the event's "26BR_MAN"), fetched now."""
        response = self._request("GET", f"/admin/pass-results/tables/{_segment(short_id)}")
        return self._parse(ResultsTableColumnsResponse, response)

    def audit(self, area: AdminArea, limit: int = 10) -> list[Event]:
        params = {"area": area.value, "limit": limit}
        return self._parse(
            EventsResponse, self._request("GET", "/admin/audit", params=params)
        ).events
