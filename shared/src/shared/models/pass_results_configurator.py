"""The pass-results configurator on Settings (LIVESTACK-77): what its form reads.

Configurações → "Resultados das passagens" edits the configuration (one
JSON text, docs/design.md §32) with a form per prova. The form needs three
things the orchestrator alone knows:

* the event's results tables, as the results API lists them (evento.php's
  `resultados`), so "Tabela de resultados" is a list to pick from;
* a table's real columns (header and kind), so every column picker offers
  them;
* the configuration check, the very one a save runs, with one problem per
  part (the top level, the penalties, each prova), so each problem shows
  next to its field while the admin edits.

Nothing here is stored: the configuration is still saved as one text by
PUT /admin/pass-results/config.
"""

from typing import Any

from pydantic import Field

from shared.models.common import ReadByClients, ReceivedByServer
from shared.models.enums import PassResultProblem
from shared.models.pass_results import MAX_PASS_RESULTS_CONFIG_LENGTH, PassResultFetch


class ResultsTableListing(ReadByClients):
    """One results table of the event, as evento.php lists it.

    Read by clients: unknown fields are ignored.
    """

    # The results API's resultado id: the event id, "_", 1 to 3 letters or digits.
    resultado_id: str
    # What the configuration's `resultado` holds: the part after "_" ("MAN").
    short_id: str
    # The table's name on the results site ("Manobrabilidade"), if the API gave one.
    name: str | None = None
    # The provas the table is for (["ST1", "ST2", "ST3", "PRS"] for Suspensão).
    provas: list[str] = Field(default_factory=list)


class ResultsTablesResponse(ReadByClients):
    """GET /admin/pass-results/tables: the event's results tables.

    Empty with `error` when the results API could not answer (the form then
    offers a text field and "Carregar"); empty without an error when the
    API lists none. Read by clients: unknown fields are ignored.
    """

    # The Settings' event id; None while none is set (then nothing is listed).
    event_id: str | None = None
    tables: list[ResultsTableListing] = Field(default_factory=list)
    # The results API's failure, in English, and its code ("unreachable").
    error: str | None = None
    error_code: str | None = None


class ResultsTableColumn(ReadByClients):
    """One column of a results table: its header and the API's kind for it.

    Read by clients: unknown fields are ignored.
    """

    header: str
    # "list" (one value per run), "formula", "position", "team", … as the API says.
    kind: str | None = None


class ResultsTableColumnsResponse(ReadByClients):
    """GET /admin/pass-results/tables/{resultado}: one table's columns.

    The table is fetched now (an answer from the last 5 s is reused, as by
    "Testar") and stored like any fetched table. Without an answer,
    `problem` says why (no event set, never fetched) and `fetch` holds the
    failure. Read by clients: unknown fields are ignored.
    """

    # "26BR_MAN", or None while no event is set.
    resultado_id: str | None = None
    name: str | None = None
    provas: list[str] = Field(default_factory=list)
    columns: list[ResultsTableColumn] = Field(default_factory=list)
    fetch: PassResultFetch | None = None
    problem: PassResultProblem | None = None


class PassResultsConfigCheckRequest(ReceivedByServer):
    """POST /admin/pass-results/check: check a configuration text without saving it.

    Received by the orchestrator: unknown fields are refused.
    """

    config_text: str = Field(max_length=MAX_PASS_RESULTS_CONFIG_LENGTH)


class PassResultsConfigProblem(ReadByClients):
    """One reason a save would be refused, with where it is.

    `details` is exactly the `details` of the 422 a save would answer for it
    ({path, problem, and the problem's own values}); `message` is its
    English sentence. Read by clients: unknown fields are ignored.
    """

    path: str
    problem: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class PassResultsConfigCheckResponse(ReadByClients):
    """What POST /admin/pass-results/check found.

    `valid` is true exactly when a save of the same text would be accepted.
    `problems` holds the first problem of each part (the document's shape,
    the penalties, each prova in order), so several provas' problems show
    at once; a save reports the first of them. Read by clients: unknown
    fields are ignored.
    """

    valid: bool
    problems: list[PassResultsConfigProblem] = Field(default_factory=list)
