"""The pass-results form on Settings, in words (LIVESTACK-77).

The form itself is drawn by the page's scripts (static/js/results_configurator.js
and its modules). It needs, from the orchestrator, things only the server
side can say in pt-BR; this module turns the orchestrator's answers into
the JSON the scripts read (routes_admin_pass_results_api.py sends it):

* the data embedded in the page: the synced provas and the teams to pick;
* the event's tables, with a label each, and why there are none;
* a table's columns, with their kind in pt-BR, and why there are none;
* the check's problems, each with the sentence a save's refusal would
  use (pass_results_settings_view.problem_words, so both read the same);
* the live preview: "Testar"'s answer in the words of the existing
  "Testar" block (pass_results_trial_view.trial_outcome) and the texts
  the pills show.

Sentences meant as HTML (`*_html`) are built here from the catalog with
every value escaped; plain texts (from the results API, the configuration)
are sent as plain strings and the scripts put them in as text.
"""

from datetime import datetime

from markupsafe import Markup, escape

from review_ui.catalog import has_text, markup, text
from review_ui.orchestrator_client import OrchestratorError
from review_ui.pass_result_view import problem_sentence
from review_ui.pass_results_settings_view import config_refusal, problem_words
from review_ui.pass_results_trial_view import trial_outcome
from shared.models import (
    CatalogSource,
    PassResultProblem,
    PassResultsConfigCheckResponse,
    PassResultTestRequest,
    PassResultTestResponse,
    Prova,
    ResultsTableColumnsResponse,
    ResultsTablesResponse,
    Team,
    TeamRow,
)


def _html(value: Markup | str | None) -> str | None:
    """A sentence as HTML text for the scripts: Markup as it is, plain text escaped."""
    return None if value is None else str(escape(value))


# --- What the page embeds ---


def configurator_page_data(provas: list[Prova], teams: list[TeamRow]) -> dict:
    """The synced provas (to configure) and the teams (to preview), for the page's script.

    Only active provas synced from the results API can have a result line
    (a manual prova has no results API id), so only they are offered.
    """
    synced = [
        {"id": prova.external_id, "name": prova.name}
        for prova in provas
        if prova.source == CatalogSource.RESULTS_API and prova.external_id and prova.active
    ]
    cars = [
        {
            "car_number": team.car_number,
            "label": text(
                "results_configurator.car_option", car=team.car_number, team=team.team_name
            ),
        }
        for team in sorted(teams, key=lambda team: team.car_number)
    ]
    return {"provas": synced, "teams": cars}


# --- The event's tables and a table's columns ---


def tables_answer(listing: ResultsTablesResponse) -> dict:
    """The tables for "Tabela de resultados", and a warning when the API did not answer."""
    tables = [
        {
            "short_id": table.short_id,
            "resultado_id": table.resultado_id,
            "label": text(
                "results_configurator.table_option",
                name=table.name or table.resultado_id,
                id=table.short_id,
                provas=", ".join(table.provas) or "—",
            ),
        }
        for table in listing.tables
    ]
    error_html = None
    if listing.error:
        key = (
            "results_configurator.tables_stale"
            if tables
            else "results_configurator.tables_unavailable"
        )
        error_html = _html(
            markup(key) + Markup(' <span lang="en" class="small">{}</span>').format(listing.error)
        )
    elif listing.event_id is None:
        error_html = _html(text("results_configurator.no_event"))
    return {"tables": tables, "error_html": error_html}


def column_kind_text(kind: str | None) -> str:
    """The API's kind of a column in pt-BR ("list" → "lista, um valor por passagem")."""
    key = f"results_configurator.column_kind.{kind}"
    return text(key) if kind and has_text(key) else (kind or "?")


def columns_answer(columns: ResultsTableColumnsResponse) -> dict:
    """A table's columns for the column pickers, or why there are none."""
    if columns.problem is not None:
        if columns.problem == PassResultProblem.NOT_FETCHED:
            problem = markup("results_configurator.columns.not_fetched", table=columns.resultado_id)
        else:
            problem = problem_sentence(columns.problem)
        detail = columns.fetch.last_error if columns.fetch is not None else None
        return {"columns": [], "problem_html": _html(problem), "detail": detail}
    return {
        "columns": [
            {
                "header": column.header,
                "kind": column.kind,
                "label": text(
                    "results_configurator.column_option",
                    column=column.header,
                    kind=column_kind_text(column.kind),
                ),
            }
            for column in columns.columns
        ],
        "name": columns.name,
        "problem_html": None,
        "loaded_html": _html(
            markup(
                "results_configurator.columns.loaded",
                table=columns.resultado_id,
                name=columns.name or "",
                count=len(columns.columns),
            )
        ),
    }


# --- The check ---


def check_answer(check: PassResultsConfigCheckResponse) -> dict:
    """Each problem with its place and the sentence a save's refusal would use."""
    problems = []
    for problem in check.problems:
        words = Markup(escape(problem_words(problem.details)))
        if not has_text(f"pass_results.config_problem.{problem.problem}"):
            # A rule this UI has no words for yet: the orchestrator's English after them.
            words += Markup(' <span lang="en" class="small">{}</span>').format(problem.message)
        problems.append({"path": problem.path, "message_html": _html(words)})
    return {"valid": check.valid, "problems": problems}


# --- The live preview ---


def preview_answer(
    request: PassResultTestRequest,
    answer: PassResultTestResponse,
    team: Team | None,
    now: datetime,
) -> dict:
    """ "Testar" for the unsaved form: the sentences, and what the pills show."""
    outcome = trial_outcome(request, answer, now, unsaved=True)
    return {
        "line": outcome.text,
        "problem": outcome.problem,
        "detail": outcome.detail,
        "result_timing_html": _html(outcome.result_timing),
        "clock_html": _html(outcome.clock),
        "speed_html": _html(outcome.speed),
        "fetched_html": _html(outcome.fetched),
        "fetch_warning": outcome.fetch_warning,
        "fetch_error": outcome.fetch_error,
        "unknown_penalties": outcome.unknown_penalties,
        "rows": [[list(cell) for cell in row] for row in outcome.rows],
        "pills": preview_pills(request, answer, team),
    }


def preview_pills(
    request: PassResultTestRequest, answer: PassResultTestResponse, team: Team | None
) -> dict:
    """The pills' texts: the car and its names as a clip shows them, the line, the
    clock stopped on the official time, the speed under it (only with the clock,
    as in a clip: design §40)."""
    return {
        "car_number": request.car_number,
        "team_name": (team.clip_team_name or team.team_name) if team else None,
        "school_name": (team.clip_school_name or team.school) if team else None,
        "result_text": answer.text,
        "clock": (
            {"text": answer.clock_text, "unit": answer.clock_unit}
            if answer.clock_text is not None
            else None
        ),
        "speed": (
            {"text": answer.speed_text, "unit": answer.speed_unit or ""}
            if answer.speed_text is not None and answer.clock_text is not None
            else None
        ),
    }


def preview_refusal(error: OrchestratorError) -> dict:
    """The form's text refused by "Testar" (422): why, in the words of "Testar"."""
    return {"refused_html": _html(config_refusal(error, for_test=True))}
