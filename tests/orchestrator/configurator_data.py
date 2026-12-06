"""The example configurations and the event the pass-results form tests use (LIVESTACK-77).

What this module is for: the Settings form edits the pass-results
configuration (docs/design.md §32). Its tests need

* every example configuration the design gives, §32 to §50, written out
  here as Python dicts (the design's are JSONC with comments), so a test
  can check that the form keeps each one exactly as it is;
* an event whose results API lists several results tables: one fake
  event "26BR" with four tables, each served from the real fixtures of
  tests/fixtures/results_api/:

      26BR_MAN  Manobrabilidade          for prova MAN      (Tempo, Tempo Corrigido)
      26BR_ACE  Aceleração               for prova AVF      (Aceleração)
      26BR_VEL  Velocidade               for prova AVF      (Velocidade)
      26BR_SUS  Suspensão                for ST1, ST2, ST3  (Passou Obstáculo 1/2/3)

  The Suspensão table is the 26SU fixture served under "26BR_SUS", so one
  event holds every kind of result the form must show; nothing reads the
  event id written inside the fixture.

The teams the preview tests pick are added with invented names (the
repository is public): car 26 (Manobrabilidade), cars 1 and 2 (AVF),
car 14 (Suspensão).
"""

import copy
import json

from tests.orchestrator.avf_data import AVF_PROVA, avf_table
from tests.orchestrator.pass_results_data import MAN_PROVA, man_table, save_config
from tests.orchestrator.suspensao_data import SUSPENSAO_PROVAS, suspensao_table

# --- The design's example configurations, §32 to §50 ---

# §32, the commented example, with §33's extra unit by count added to SUS
# (the design's own text says an extra's unit may be names by count).
EXAMPLE_32_NATIONAL = {
    "_comment": "Nacional 2026",
    "penalties": {
        "cone": {"one": "cone", "other": "cones"},
        "gate": {"one": "saída de pista", "other": "saídas de pista"},
    },
    "provas": {
        "MAN": {
            "resultado": "MAN",
            "runs": "list_columns",
            "show_by_default": True,
            "result": {
                "column": "Tempo",
                "unit": "s",
                "decimals": 0,
                "penalties": True,
                "corrected_column": "Tempo Corrigido",
            },
            "clock": {"column": "Tempo", "decimals": 1},
        },
        "SUS": {
            "result": {
                "column": "Tempo[s]",
                "unit": "s",
                "decimals": 2,
                "extra": [
                    {"column": "Obstáculos", "unit": {"one": "obstáculo", "other": "obstáculos"}}
                ],
                "seconds_before_end": 3,
            }
        },
    },
}

# §36: the clock's own unit; §32's "rows" way of reading runs.
EXAMPLE_36_CLOCK_UNIT = {
    "provas": {
        "MAN": {
            "runs": "rows",
            "show_by_default": False,
            "result": {"column": "Tempo", "unit": "s"},
            "clock": {"column": "Tempo", "decimals": 1, "unit": "seg"},
        }
    }
}

# §40: Aceleração e Velocidade, the speed from the mark.
EXAMPLE_40_AVF = {
    "provas": {
        "AVF": {
            "resultado": "ACE",
            "clock": {"column": "Aceleração", "decimals": 2, "unit": "s"},
            "speed": {"resultado": "VEL", "column": "Velocidade", "unit": "km/h", "decimals": 1},
        }
    }
}

# §42: the speed for the last 3 s of the clip instead of from the mark.
EXAMPLE_42_AVF_BEFORE_END = copy.deepcopy(EXAMPLE_40_AVF)
EXAMPLE_42_AVF_BEFORE_END["provas"]["AVF"]["speed"]["seconds_before_end"] = 3

# §43: Suspensão's passed / not passed, with the count of cones.
EXAMPLE_43_VERDICT = {
    "provas": {
        "ST1": {
            "resultado": "SUS",
            "show_by_default": True,
            "result": {
                "column": "Passou Obstáculo 1",
                "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
                "count": {"one": "cone", "other": "cones"},
            },
        }
    }
}

# §45: a verdict from the "Resultado" mark, and a time 3 s before the end.
EXAMPLE_45_RESULT_TIMING = {
    "provas": {
        "ST1": {
            "resultado": "SUS",
            "result": {
                "column": "Passou Obstáculo 1",
                "verdict": {"SIM": "Passou", "NÃO": "Não passou"},
                "count": {"one": "cone", "other": "cones"},
                "from_mark": True,
            },
        },
        "MAN": {"result": {"column": "Tempo", "unit": "s", "seconds_before_end": 3}},
    }
}

# §50: Tração's time or, when the car stopped on the way, its distance
# (LIVESTACK-89): the `or` list, each alternative with its own unit.
EXAMPLE_50_TRACAO = {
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

# Every example by name, for table-driven tests (the names say the section).
DESIGN_EXAMPLES = {
    "§32 national example": EXAMPLE_32_NATIONAL,
    "§36 clock unit and rows": EXAMPLE_36_CLOCK_UNIT,
    "§40 AVF speed from the mark": EXAMPLE_40_AVF,
    "§42 AVF speed before the end": EXAMPLE_42_AVF_BEFORE_END,
    "§43 Suspensão verdict": EXAMPLE_43_VERDICT,
    "§45 result from the mark or the end": EXAMPLE_45_RESULT_TIMING,
    "§50 Tração time or distance": EXAMPLE_50_TRACAO,
}


def as_text(config: dict) -> str:
    """A configuration as the Settings box would hold it (2-space JSON, accents kept)."""
    return json.dumps(config, ensure_ascii=False, indent=2)


# --- The event with four results tables ---

# How evento.php lists the four tables (its "resultados").
RESULTS_TABLES = [
    {"id": "26BR_MAN", "name": "Manobrabilidade", "group": "Dinâmicas", "type": "table",
     "provas": ["MAN"], "url": "/resultados/resultado.php?evt=26BR&id=26BR_MAN"},
    {"id": "26BR_ACE", "name": "Aceleração", "group": "Dinâmicas", "type": "table",
     "provas": ["AVF"], "url": "/resultados/resultado.php?evt=26BR&id=26BR_ACE"},
    {"id": "26BR_VEL", "name": "Velocidade", "group": "Dinâmicas", "type": "table",
     "provas": ["AVF"], "url": "/resultados/resultado.php?evt=26BR&id=26BR_VEL"},
    {"id": "26BR_SUS", "name": "Suspensão", "group": "Dinâmicas", "type": "table",
     "provas": ["ST1", "ST2", "ST3", "PRS"],
     "url": "/resultados/resultado.php?evt=26BR&id=26BR_SUS"},
]  # fmt: skip

# Invented teams for the cars the preview tests pick.
PREVIEW_TEAMS = [
    (26, "Equipe Serra Azul Baja", "Serra Azul"),
    (1, "Equipe Vale do Sol Baja", "Vale do Sol"),
    (2, "Equipe Vento Sul Baja", "Vento Sul"),
    (14, "Equipe Pampa Baja", "Pampa"),
]


def set_up_event_with_four_tables(harness, *, config_text: str | None = None) -> None:
    """Event 26BR synced with MAN, AVF and ST1–ST3, four tables served and listed.

    `config_text`, when given, is saved as the configuration.
    """
    api = harness.results_api
    api.provas_of().extend(copy.deepcopy([MAN_PROVA, AVF_PROVA, *SUSPENSAO_PROVAS]))
    api.events["26BR"]["event"]["resultados"] = copy.deepcopy(RESULTS_TABLES)
    api.tables["26BR_MAN"] = man_table()
    api.tables["26BR_ACE"] = avf_table("26BR_ACE")
    api.tables["26BR_VEL"] = avf_table("26BR_VEL")
    api.tables["26BR_SUS"] = suspensao_table()
    for car_number, name, short_name in PREVIEW_TEAMS:
        api.add_team(car_number, name, short_name)
    # Setting the event syncs its provas and teams (results_sync.py).
    response = harness.client.patch(
        "/admin/settings", json={"event_id": "26BR"}, auth=harness.admin_auth
    )
    assert response.status_code == 200, response.text
    if config_text is not None:
        saved = save_config(harness, config_text)
        assert saved.status_code == 200, saved.text
