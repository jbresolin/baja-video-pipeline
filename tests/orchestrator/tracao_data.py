"""The Tração data and configuration the result-alternatives tests use (LIVESTACK-89).

What this module is for: in Tração a car pulls a load along a course. A
run that completes the course gets a **time** (column "Tempo", seconds);
a run where the car stops on the way gets a **distance** (column
"Distância", metres). So, run by run, one of the two columns has a value
and the other is empty. The configuration below tells the result line to
show the time, or else the distance:

    "result": {"column": "Tempo", "unit": "s", "decimals": 2,
               "or": [{"column": "Distância", "unit": "m", "decimals": 2}]}

The table is tests/fixtures/results_api/26SU_TRA.json, built by hand from
the values on the 2026 SU results page (its README says what is real and
what is assumed; the team names are invented). Run n is passagem n:

    car 2   passagem 1: stopped at 15,81 m      passagem 2: finished in 23,03 s
    car 9   passagem 1: stopped at 15,93 m      passagem 2: stopped at 22,6 m
    car 11  no run yet (every slot empty)

This module also sets up a test orchestrator whose fake results API
serves that table for an event "26SU" with the prova "Tração" (TRA).
"""

import copy
import json
from pathlib import Path

from orchestrator.domain.pass_results_fetch import poll_due_tables
from orchestrator.testing.fake_results_api import EXAMPLE_EVENT_26BR
from orchestrator.testing.scenarios import hold_raw, make_proxy, receive_job, save_review_fields
from shared.models import WorkerRole

FIXTURES = Path(__file__).parent.parent / "fixtures" / "results_api"
EVENT_ID = "26SU"
RESULTADO_ID = "26SU_TRA"
# Where each column's cell is in a row: Pos, #, Equipe, Distância, Tempo, Pontos.
CELL_OF_COLUMN = {"Distância": 3, "Tempo": 4}

# The configuration João pastes into Settings (the brief's).
TRACAO_CONFIG = {
    "provas": {
        "TRA": {
            "show_by_default": True,
            "result": {
                "column": "Tempo",
                "unit": "s",
                "decimals": 2,
                "or": [{"column": "Distância", "unit": "m", "decimals": 2}],
            },
        }
    }
}

# How the results API lists the prova in evento.php.
TRACAO_PROVA = {
    "id": "TRA",
    "name": "Tração",
    "type": "normal",
    "status": "final",
    "tournament": False,
    "lap_counted": False,
    "live_url": None,
}


def as_text(config: dict) -> str:
    """A configuration as the Settings box would hold it (accents kept)."""
    return json.dumps(config, ensure_ascii=False, indent=2)


TRACAO_CONFIG_TEXT = as_text(TRACAO_CONFIG)


def tracao_config_with(**result_changes) -> dict:
    """The brief's configuration with keys of TRA's `result` block changed.

    A value of None removes the key. Keys of the prova itself (such as
    "clock") are given with a "prova__" prefix.
    """
    config = copy.deepcopy(TRACAO_CONFIG)
    prova = config["provas"]["TRA"]
    for name, value in result_changes.items():
        if name.startswith("prova__"):
            place = prova
            key = name.removeprefix("prova__")
        else:
            place = prova["result"]
            key = name
        if value is None:
            del place[key]
        else:
            place[key] = value
    return config


def tracao_table() -> dict:
    """A fresh copy of the fixture table "26SU_TRA"."""
    return json.loads((FIXTURES / f"{RESULTADO_ID}.json").read_text(encoding="utf-8"))


def set_run(table: dict, car_number: int, column: str, passagem: int, value) -> dict:
    """The table with one run of one car changed in one column, as when the judges enter it.

    Only `raw` is changed: the result line of the brief's configuration
    reads nothing from `display` (no penalties).
    """
    row = next(row for row in table["rows"] if row["team"]["number"] == car_number)
    row["cells"][CELL_OF_COLUMN[column]]["raw"][passagem - 1] = value
    return table


def add_the_su_event_with_tracao(harness) -> None:
    """The fake results API knows event "26SU", with the prova Tração."""
    event = copy.deepcopy(EXAMPLE_EVENT_26BR)
    event["event"]["id"] = EVENT_ID
    event["event"]["type"] = "Sul"
    event["resultados"] = []
    event["provas"] = [copy.deepcopy(TRACAO_PROVA)]
    event["teams_url"] = f"/resultados/equipes.php?evt={EVENT_ID}"
    harness.results_api.events[EVENT_ID] = {
        "event": event,
        "teams": {"event_id": EVENT_ID, "teams": []},
    }


def set_up_tracao(harness, *, config_text: str = TRACAO_CONFIG_TEXT) -> None:
    """Event 26SU synced (with TRA), the table served, the configuration saved."""
    add_the_su_event_with_tracao(harness)
    harness.results_api.tables[RESULTADO_ID] = tracao_table()
    response = harness.client.patch(
        "/admin/settings", json={"event_id": EVENT_ID}, auth=harness.admin_auth
    )
    assert response.status_code == 200, response.text
    saved = harness.client.put(
        "/admin/pass-results/config",
        json={"config_text": config_text},
        auth=harness.admin_auth,
    )
    assert saved.status_code == 200, saved.text


def tracao_job_in_review(harness, car: int, passagem: int, *, worker=None) -> str:
    """A "Tração" job with car and passagem saved, in the review queue, its table fetched.

    A worker (a new master by default) holds the raw and makes the proxy,
    as in real life; that is what brings a job to the review queue.
    """
    worker = worker or harness.enroll(WorkerRole.MASTER, "master")
    job_id = receive_job(harness)
    hold_raw(harness, worker, job_id)
    make_proxy(harness, worker, job_id)
    save_review_fields(harness, job_id, prova="Tração", car_number=car, passagem=passagem)
    poll_due_tables(harness.context)
    return job_id


def judges_enter(harness, car: int, column: str, passagem: int, value) -> None:
    """The judges enter (or correct) one run in one column; the next fetch, 30 s later, sees it."""
    set_run(harness.results_api.tables[RESULTADO_ID], car, column, passagem, value)
    harness.clock.advance(30)
    poll_due_tables(harness.context)
