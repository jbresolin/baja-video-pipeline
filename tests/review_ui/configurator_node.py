"""Running the pass-results form's scripts in Node, for the form's tests (LIVESTACK-77).

What this module is for: the form per prova on Settings is drawn by
browser scripts (static/js/results_config_*.js). Their decisions (which
fields, which choices, what a change writes into the JSON, where a problem
shows) are plain functions, so the tests run them in Node on stand-ins,
like the other page scripts' tests. This module

* runs a test's Node script with its cases (as JSON in the CASES variable)
  and a stand-in page whose only element is the catalog the scripts read,
  and gives back what the script printed;
* builds the cases' real data from the fixtures: the column lists the
  page gets for the four fixture tables (Manobrabilidade, Aceleração,
  Velocidade, Suspensão) and the event's table list, through the very
  view functions the review UI uses (pass_results_configurator_view.py).
"""

import json
import shutil
import subprocess

import pytest

from orchestrator.domain.results_tables_listing import columns_of
from review_ui.catalog import SCRIPT_TEXT
from review_ui.pass_results_configurator_view import columns_answer, tables_answer
from review_ui.templating import STATIC_DIR
from shared.models import ResultsTableColumnsResponse, ResultsTablesResponse
from tests.orchestrator.avf_data import avf_table
from tests.orchestrator.configurator_data import RESULTS_TABLES
from tests.orchestrator.pass_results_data import man_table
from tests.orchestrator.suspensao_data import suspensao_table

# The stand-in page: text.js reads the catalog from #ui-text.
PAGE_STAND_IN = """
globalThis.document = {
  getElementById: (id) => (id === "ui-text" ? { textContent: process.env.CATALOG } : null),
};
const scripts = process.env.SCRIPTS;
const input = JSON.parse(process.env.CASES);
"""

# The synced provas as the Settings page embeds them (configurator_page_data).
SYNCED_PROVAS = [
    {"id": "MAN", "name": "Manobrabilidade"},
    {"id": "AVF", "name": "Aceleração e Velocidade"},
    {"id": "ST1", "name": "Suspensão 1"},
    {"id": "ST2", "name": "Suspensão 2"},
    {"id": "ST3", "name": "Suspensão 3"},
]


def run_node(script: str, cases: dict) -> dict:
    """Run `script` (an ES module) with `cases`; it prints one JSON object, returned here."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    finished = subprocess.run(
        [node, "--input-type=module", "-e", PAGE_STAND_IN + script],
        env={
            "CASES": json.dumps(cases, ensure_ascii=False),
            "CATALOG": json.dumps(SCRIPT_TEXT, ensure_ascii=False),
            "SCRIPTS": (STATIC_DIR / "js").as_uri(),
            "PATH": "",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)


def fixture_columns() -> dict:
    """The column pickers' lists, per table id, as the page receives them."""
    bodies = {
        "MAN": man_table(),
        "ACE": avf_table("26BR_ACE"),
        "VEL": avf_table("26BR_VEL"),
        "SUS": suspensao_table(),
    }
    lists = {}
    for short_id, body in bodies.items():
        answer = ResultsTableColumnsResponse(
            resultado_id=f"26BR_{short_id}", name=body.get("name"), columns=columns_of(body)
        )
        lists[short_id] = columns_answer(answer)["columns"]
    return lists


def fixture_tables() -> list[dict]:
    """The event's tables as "Tabela de resultados" lists them."""
    listing = ResultsTablesResponse.model_validate(
        {
            "event_id": "26BR",
            "tables": [
                {
                    "resultado_id": table["id"],
                    "short_id": table["id"].split("_")[1],
                    "name": table["name"],
                    "provas": table["provas"],
                }
                for table in RESULTS_TABLES
            ],
        }
    )
    return tables_answer(listing)["tables"]
