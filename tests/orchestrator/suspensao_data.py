"""The Suspensão data and configuration the verdict tests use (LIVESTACK-73).

What this module is for: Suspensão is three obstacle provas, ST1, ST2 and
ST3 ("Suspensão 1/2/3" on the job page), sharing one results table,
"26SU_SUS" (tests/fixtures/results_api/26SU_SUS.json, real attempt values,
invented team names). Each obstacle has a list column, "Passou Obstáculo
1/2/3", with one value per attempt: "SIM (1 )" means the car passed the
obstacle touching 1 cone, "NÃO (2 )" means it did not pass and touched 2
cones, and null is an attempt not run yet. Attempt n is passagem n.

The configuration below turns those values into the result line:
"SIM (1 )" → "Passou · 1 cone", "NÃO (2 )" → "Não passou · 2 cones",
"SIM (0 )" → "Passou". This module also sets up a test orchestrator whose
fake results API serves the table for an event "26SU".

The cars in the fixture, attempt by attempt:

    car 14  obstacle 1: SIM (1), SIM (0), then empty
            obstacle 2: SIM (1), NÃO (0), NÃO (0), SIM (0), then empty
            obstacle 3: NÃO (1), SIM (0), then empty
    car 11  obstacle 1: NÃO (2), then empty; obstacles 2 and 3 empty
    car 1   every attempt empty
"""

import copy
import json
from pathlib import Path

from orchestrator.testing.fake_results_api import EXAMPLE_EVENT_26BR
from orchestrator.testing.scenarios import hold_raw, make_proxy, receive_job, save_review_fields
from shared.models import WorkerRole

FIXTURES = Path(__file__).parent.parent / "fixtures" / "results_api"
EVENT_ID = "26SU"
RESULTADO_ID = "26SU_SUS"
# The cells of a row, in column order: Pos, #, Equipe, then the obstacles.
OBSTACLE_CELL = {1: 3, 2: 4, 3: 5}

# What the shown words are for the two words the judges write.
VERDICT = {"SIM": "Passou", "NÃO": "Não passou"}
# Names of the number in brackets, by count.
CONE_NAMES = {"one": "cone", "other": "cones"}


def obstacle_prova(obstacle: int) -> dict:
    """The brief's configuration of one obstacle prova (ST1, ST2 or ST3)."""
    return {
        "resultado": "SUS",
        "show_by_default": True,
        "result": {
            "column": f"Passou Obstáculo {obstacle}",
            "verdict": dict(VERDICT),
            "count": dict(CONE_NAMES),
        },
    }


# The configuration João pastes into Settings: the three obstacles.
SUSPENSAO_CONFIG = {
    "provas": {
        "ST1": obstacle_prova(1),
        "ST2": obstacle_prova(2),
        "ST3": obstacle_prova(3),
    }
}
SUSPENSAO_CONFIG_TEXT = json.dumps(SUSPENSAO_CONFIG, ensure_ascii=False, indent=2)

# How the results API lists the four provas of the table in evento.php.
SUSPENSAO_PROVAS = [
    {"id": "ST1", "name": "Suspensão 1", "type": "normal", "status": "final",
     "tournament": False, "lap_counted": False, "live_url": None},
    {"id": "ST2", "name": "Suspensão 2", "type": "normal", "status": "final",
     "tournament": False, "lap_counted": False, "live_url": None},
    {"id": "ST3", "name": "Suspensão 3", "type": "normal", "status": "final",
     "tournament": False, "lap_counted": False, "live_url": None},
    # The tie-break criterion: listed by the API, never configured here.
    {"id": "PRS", "name": "Prova de Desempate Suspensão", "type": "normal", "status": "final",
     "tournament": False, "lap_counted": False, "live_url": None},
]  # fmt: skip


def suspensao_table() -> dict:
    """A fresh copy of the fixture table "26SU_SUS"."""
    return json.loads((FIXTURES / f"{RESULTADO_ID}.json").read_text(encoding="utf-8"))


def set_attempt(table: dict, car_number: int, obstacle: int, attempt: int, value) -> dict:
    """The table with one attempt of one car changed, as when the judges enter or correct it."""
    row = next(row for row in table["rows"] if row["team"]["number"] == car_number)
    row["cells"][OBSTACLE_CELL[obstacle]]["raw"][attempt - 1] = value
    return table


def add_the_su_event(harness) -> None:
    """The fake results API knows event "26SU", with the four Suspensão provas."""
    event = copy.deepcopy(EXAMPLE_EVENT_26BR)
    event["event"]["id"] = EVENT_ID
    event["event"]["type"] = "Sul"
    event["resultados"] = []
    event["provas"] = copy.deepcopy(SUSPENSAO_PROVAS)
    event["teams_url"] = f"/resultados/equipes.php?evt={EVENT_ID}"
    harness.results_api.events[EVENT_ID] = {
        "event": event,
        "teams": {"event_id": EVENT_ID, "teams": []},
    }


def set_up_suspensao(harness, *, config_text: str = SUSPENSAO_CONFIG_TEXT) -> None:
    """Event 26SU synced (with ST1–ST3 and PRS), the table served, the configuration saved."""
    add_the_su_event(harness)
    harness.results_api.tables[RESULTADO_ID] = suspensao_table()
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


def suspensao_job_in_review(
    harness, obstacle: int = 1, car: int = 14, passagem: int = 1, *, worker=None
) -> str:
    """A "Suspensão <obstacle>" job with car and passagem saved, waiting in the review queue.

    A worker (a new master by default) holds the raw and makes the proxy,
    as in real life; that is what brings a job to the review queue.
    """
    worker = worker or harness.enroll(WorkerRole.MASTER, "master")
    job_id = receive_job(harness)
    hold_raw(harness, worker, job_id)
    make_proxy(harness, worker, job_id)
    save_review_fields(
        harness, job_id, prova=f"Suspensão {obstacle}", car_number=car, passagem=passagem
    )
    return job_id
