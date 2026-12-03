"""The event's results tables and their columns, for the Settings form (LIVESTACK-77).

    GET /admin/pass-results/tables              → event_tables()
    GET /admin/pass-results/tables/{resultado}  → table_columns()

The pass-results form offers "Tabela de resultados" as a list of the
event's tables (evento.php's `resultados`), and every column picker the
chosen table's real columns (resultado.php's `columns`: header and kind).

* The list is asked of the API at most once a minute per event (the last
  good one is kept in memory, results_tables_cache.py); when the API
  fails, the last good list comes back with the failure. With no list at
  all the form falls back to a text field and "Carregar".
* A table's columns come from fetching the table the way "Testar" does
  (pass_results_fetch.fetch_if_older_than, reusing an answer from the last
  5 s), so the answer is stored like any fetched table and the next
  "Testar" or job page finds it.
"""

import json
from datetime import timedelta
from typing import Any

from orchestrator.clients.results_api import ResultsApiError, clean_name
from orchestrator.context import OrchestratorContext
from orchestrator.domain import pass_results_fetch
from orchestrator.domain.pass_results import fetch_status
from orchestrator.domain.results_tables_cache import CachedTablesList
from orchestrator.repositories import pass_results as pass_results_repo
from shared.models import (
    PassResultProblem,
    ResultsTableColumn,
    ResultsTableColumnsResponse,
    ResultsTableListing,
    ResultsTablesResponse,
)

# How long a listed set of tables is used before the API is asked again.
LIST_REUSE = timedelta(minutes=1)


def event_tables(context: OrchestratorContext) -> ResultsTablesResponse:
    """The event's results tables, from the API or its last good list."""
    settings = context.admin_settings.current
    event_id = settings.event_id
    if not event_id:
        return ResultsTablesResponse()
    base_url = settings.results_api_base_url
    now = context.clock.now()
    cached = context.results_tables_cache.get(base_url, event_id)
    if cached is not None and now - cached.fetched_at < LIST_REUSE:
        return _listing(event_id, cached)
    try:
        tables = context.results_api.event_results_tables(base_url, event_id)
    except ResultsApiError as error:
        # The last good list, if any, with the failure said beside it.
        answer = _listing(event_id, cached) if cached else ResultsTablesResponse(event_id=event_id)
        return answer.model_copy(update={"error": str(error), "error_code": error.code})
    fresh = CachedTablesList(tables=tables, fetched_at=now)
    context.results_tables_cache.put(base_url, event_id, fresh)
    return _listing(event_id, fresh)


def _listing(event_id: str, cached: CachedTablesList) -> ResultsTablesResponse:
    return ResultsTablesResponse(
        event_id=event_id,
        tables=[
            ResultsTableListing(
                resultado_id=table.resultado_id,
                # "26BR_MAN" → "MAN", what the configuration's `resultado` holds.
                short_id=table.resultado_id.split("_", 1)[1],
                name=table.name,
                provas=list(table.provas),
            )
            for table in cached.tables
        ],
    )


def table_columns(context: OrchestratorContext, short_id: str) -> ResultsTableColumnsResponse:
    """One table's columns ("MAN" → table "26BR_MAN"), fetched now unless fetched in the last 5 s.

    `short_id` is already checked by the route (1 to 3 letters or digits).
    """
    event_id = context.admin_settings.current.event_id
    if not event_id:
        return ResultsTableColumnsResponse(problem=PassResultProblem.NO_EVENT)
    resultado_id = f"{event_id}_{short_id}"
    pass_results_fetch.fetch_if_older_than(context, resultado_id, pass_results_fetch.TEST_REUSE)
    with context.database.transaction() as connection:
        row = pass_results_repo.get_table_row(connection, resultado_id)
    answer = ResultsTableColumnsResponse(
        resultado_id=resultado_id, fetch=fetch_status(row, resultado_id)
    )
    if row is None or row["body_json"] is None:
        # Never fetched successfully: `fetch` says what went wrong.
        return answer.model_copy(update={"problem": PassResultProblem.NOT_FETCHED})
    body = json.loads(row["body_json"])
    return answer.model_copy(
        update={
            "name": clean_name(body.get("name")),
            "provas": [prova for prova in body.get("provas") or [] if isinstance(prova, str)],
            "columns": columns_of(body),
        }
    )


def columns_of(body: Any) -> list[ResultsTableColumn]:
    """A table answer's columns in order, each with its header and kind.

    Columns without a text header are left out: no configuration can name them.
    """
    columns = body.get("columns") if isinstance(body, dict) else None
    found = []
    for column in columns if isinstance(columns, list) else []:
        if not isinstance(column, dict) or not isinstance(column.get("header"), str):
            continue
        kind = column.get("kind")
        found.append(
            ResultsTableColumn(
                header=column["header"], kind=kind if isinstance(kind, str) else None
            )
        )
    return found
