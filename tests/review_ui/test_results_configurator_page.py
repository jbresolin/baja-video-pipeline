"""The pass-results form on Settings, against the REAL orchestrator (LIVESTACK-77).

What this module is for: "Resultados das passagens" is now a form per prova
with a live preview, the JSON box staying as "Avançado (JSON)". The page's
scripts draw the form; the review UI gives them what only the server
knows, through four JSON endpoints that relay the orchestrator's admin
routes, and still saves the configuration as one JSON text through the
block's plain form. These tests run the review UI on top of the real
orchestrator (conftest `harness` and `admin`), whose fake results API
serves the fixture tables of Manobrabilidade, Aceleração, Velocidade and
Suspensão (tests/orchestrator/configurator_data.py).

What these tests prove:
* the page carries the form's root, its two views, the synced provas and
  teams, its script and the overlay theme, and still the JSON box;
* the event's tables come with their labels (and a warning when the API
  is down), a table's columns with their kind in pt-BR (and why not when
  it cannot be fetched);
* the check answers each problem with the sentence a refused save uses;
* the live preview answers, for an unsaved form, the line, the pills and
  the sentences for a number result, a verdict with its timing, a clock
  with the speed, and a car with no result yet; a form the check refuses
  gets "Teste não feito" instead;
* saving what the form wrote stores that very text, the same as saving
  it from the JSON view, with one admin history entry;
* a reviewer gets none of it.

What they do not cover: the form's own decisions (the Node tests,
test_results_configurator_js.py and _problems_js.py) and a real browser.
"""

import json
import re
from html import unescape

from tests.orchestrator.configurator_data import (
    EXAMPLE_32_NATIONAL,
    EXAMPLE_40_AVF,
    EXAMPLE_45_RESULT_TIMING,
    as_text,
    set_up_event_with_four_tables,
)
from tests.review_ui.admin_browser import post_form
from tests.review_ui.configurator_node import run_node
from tests.review_ui.english_guard import english_words_in, visible_text

SETTINGS = "/review/admin/settings"
API = "/review/api/admin/pass-results"

# The configuration most tests start from: Manobrabilidade (§32), AVF (§40)
# and Suspensão 1 from the "Resultado" mark (§45).
STARTING_CONFIG = {
    "provas": {
        "MAN": EXAMPLE_32_NATIONAL["provas"]["MAN"],
        "AVF": EXAMPLE_40_AVF["provas"]["AVF"],
        "ST1": EXAMPLE_45_RESULT_TIMING["provas"]["ST1"],
    },
    "penalties": EXAMPLE_32_NATIONAL["penalties"],
}


def set_up(harness) -> None:
    """Event 26BR with its four tables, and the starting configuration saved."""
    set_up_event_with_four_tables(harness, config_text=as_text(STARTING_CONFIG))


def page_data(html: str) -> dict:
    """The JSON the Settings page embeds for the form's script."""
    match = re.search(
        r'<script type="application/json" id="pass-results-configurator-data">(.*?)</script>',
        html,
        re.S,
    )
    return json.loads(unescape(match.group(1)))


def preview(admin, prova_id: str, car: int, passagem: int, config: dict = STARTING_CONFIG):
    """The form's live preview for an unsaved configuration, as the script asks it."""
    body = {
        "config_text": as_text(config),
        "prova_id": prova_id,
        "car_number": car,
        "passagem": passagem,
    }
    response = admin.post(f"{API}/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


# --- The page ---


def test_the_settings_page_carries_the_form_and_still_the_json_box(admin, harness):
    # Arrange: event 26BR synced and the starting configuration saved.
    set_up(harness)

    # Act: open Settings.
    html = admin.get(SETTINGS).text

    # Assert: the form's root and views (shown by the script), the JSON view
    # with the box as before, the script, and the overlay theme for the preview.
    assert 'id="pass-results-configurator"' in html, "the form's place"
    assert "Formulário" in html and "Avançado (JSON)" in html, "the two views"
    assert 'id="pass-results-json"' in html and 'id="config_text"' in html, "the JSON box stays"
    assert "js/results_configurator.js" in html, "the form's script"
    assert "/review/overlay-theme/tokens.css" in html, "the preview draws with the overlay theme"
    assert not english_words_in(visible_text(html)), "the page stays pt-BR"


def test_the_page_embeds_the_synced_provas_and_the_teams(admin, harness):
    # Arrange: the event's provas and four teams synced.
    set_up(harness)

    # Act: read the data the page gives the script.
    data = page_data(admin.get(SETTINGS).text)

    # Assert: the provas the results API knows (by their API id), and the
    # teams to preview, by car number.
    assert {"id": "AVF", "name": "Aceleração e Velocidade"} in data["provas"], "a synced prova"
    assert {prova["id"] for prova in data["provas"]} >= {"MAN", "AVF", "ST1", "ST2", "ST3"}
    assert {"car_number": 14, "label": "14 · Equipe Pampa Baja"} in data["teams"], "a team to pick"


# --- Tables and columns ---


def test_the_events_tables_come_with_their_labels(admin, harness):
    # Arrange: event 26BR, which lists four tables.
    set_up(harness)

    # Act: the form asks for them.
    answer = admin.get(f"{API}/tables").json()

    # Assert: each with what the configuration holds and a label to show.
    assert [table["short_id"] for table in answer["tables"]] == ["MAN", "ACE", "VEL", "SUS"]
    assert answer["tables"][3]["label"] == "Suspensão · SUS (provas ST1, ST2, ST3, PRS)"
    assert answer["error_html"] is None, "the API answered"


def test_without_the_results_api_the_form_says_to_type_the_table(admin, harness):
    # Arrange: event 26BR, and the results API down before the list was read.
    set_up(harness)
    harness.results_api.unreachable = True

    # Act: the form asks for the tables.
    answer = admin.get(f"{API}/tables").json()

    # Assert: no list, and the pt-BR warning with the API's English reason.
    assert answer["tables"] == [], "nothing to pick: the form shows a text field"
    assert "digite o id da tabela" in answer["error_html"], "what to do instead"
    assert 'lang="en"' in answer["error_html"], "the orchestrator's reason, marked English"


def test_a_tables_columns_come_with_their_kind_in_portuguese(admin, harness):
    # Arrange: event 26BR.
    set_up(harness)

    # Act: the form loads table "MAN".
    answer = admin.get(f"{API}/tables/MAN").json()

    # Assert: every column, its label saying its kind, and a status line.
    labels = [column["label"] for column in answer["columns"]]
    assert labels[3] == "Tempo (lista, um valor por passagem)", "a list column"
    assert labels[-1] == "Pontos (fórmula)", "a formula column"
    assert "6 colunas" in answer["loaded_html"], "how many columns were loaded"


def test_a_table_that_cannot_be_fetched_says_so(admin, harness):
    # Arrange: event 26BR, which has no table "XYZ".
    set_up(harness)

    # Act: "Carregar" with "XYZ".
    answer = admin.get(f"{API}/tables/XYZ").json()

    # Assert: no columns, the pt-BR sentence, the API's own reason apart.
    assert answer["columns"] == [], "nothing to offer"
    assert "Não foi possível baixar a tabela <code>26BR_XYZ</code>" in answer["problem_html"]
    assert "not found" in answer["detail"], "the results API's reason, shown as English"


# --- The check ---


def test_the_check_answers_each_problem_with_the_saves_own_sentence(admin, harness):
    # Arrange: the starting configuration with Manobrabilidade's decimals at 7.
    set_up(harness)
    broken = json.loads(as_text(STARTING_CONFIG))
    broken["provas"]["MAN"]["result"]["decimals"] = 7

    # Act: the form asks for the check.
    answer = admin.post(f"{API}/check", json={"config_text": as_text(broken)}).json()

    # Assert: the place, and the words a refused save uses for that rule.
    assert answer["valid"] is False, "a save would refuse it"
    assert answer["problems"] == [
        {"path": "provas.MAN.result.decimals", "message_html": "o valor deve estar entre 0 e 3"}
    ], "one problem, at its field, in pt-BR"


def test_the_check_refuses_a_body_without_text(admin, harness):
    # Arrange: a request with no configuration text.

    # Act: send it.
    response = admin.post(f"{API}/check", json={"config_text": 5})

    # Assert: a bad request, said in pt-BR.
    assert response.status_code == 400, "the text is required"


# --- The live preview ---


def test_the_preview_of_a_number_result(admin, harness):
    # Arrange: event 26BR; Manobrabilidade's real table.
    set_up(harness)

    # Act: car 26, passagem 2.
    answer = preview(admin, "MAN", 26, 2)

    # Assert: the line, the clock's stop, the car's names, the row as sent.
    assert answer["line"] == "66 s · 4 cones → 86 s", "the line a render would burn in"
    assert answer["pills"]["clock"] == {"text": "66,0", "unit": "s"}, "the clock stopped"
    assert answer["pills"]["team_name"] == "Serra Azul", "the team as the clip names it"
    assert "Cronômetro para em <strong>66,0 s</strong>." in answer["clock_html"]
    assert answer["rows"][0][3][0] == "Tempo", "the car's row, column by column"


def test_the_preview_of_a_verdict_from_the_mark(admin, harness):
    # Arrange: event 26BR; Suspensão 1 shows its word from the "Resultado" mark.
    set_up(harness)

    # Act: car 14, passagem 1 ("SIM (1 )" in the table).
    answer = preview(admin, "ST1", 14, 1)

    # Assert: the word and its count, and when it appears.
    assert answer["line"] == "Passou · 1 cone", "the verdict's line"
    assert answer["result_timing_html"] == "(aparece na marca de resultado)", "its timing"
    assert answer["pills"]["clock"] is None, "no clock with a verdict"


def test_the_preview_of_a_clock_with_the_speed(admin, harness):
    # Arrange: event 26BR; AVF with its ACE clock and VEL speed.
    set_up(harness)

    # Act: car 1, passagem 1 (4.354 s, 37.18 km/h).
    answer = preview(admin, "AVF", 1, 1)

    # Assert: no line, the clock and the speed in the pills and in words.
    assert answer["line"] is None and answer["problem"] is None, "AVF has only a clock"
    assert answer["pills"]["clock"] == {"text": "4,35", "unit": "s"}, "rounded down like a clock"
    assert answer["pills"]["speed"] == {"text": "37,2", "unit": "km/h"}, "rounded half up"
    assert "Velocidade: <strong>37,2 km/h</strong>." in answer["speed_html"]


def test_the_preview_of_a_car_with_no_result_yet(admin, harness):
    # Arrange: event 26BR; car 2 did not run its second AVF run ("-").
    set_up(harness)

    # Act: car 2, passagem 2.
    answer = preview(admin, "AVF", 2, 2)

    # Assert: no clock (nothing to stop on) and why, in pt-BR.
    assert answer["pills"]["clock"] is None and answer["pills"]["speed"] is None
    assert "Ainda sem resultado oficial" in answer["clock_html"], "the reason under the stage"


def test_the_preview_uses_the_unsaved_form_not_the_saved_configuration(admin, harness):
    # Arrange: saved as STARTING_CONFIG; the form now says 1 decimal, unit "seg".
    set_up(harness)
    edited = json.loads(as_text(STARTING_CONFIG))
    edited["provas"]["MAN"]["result"].update({"decimals": 1, "unit": "seg"})

    # Act: preview car 26, passagem 2 with the edited form.
    answer = preview(admin, "MAN", 26, 2, config=edited)

    # Assert: the edited form's line ("Testar", live).
    assert answer["line"] == "66,0 seg · 4 cones → 86,0 seg", "what the unsaved form would show"


def test_a_form_the_check_refuses_gets_no_preview_and_says_why(admin, harness):
    # Arrange: the form with an empty result column (a new prova's first state).
    set_up(harness)
    broken = json.loads(as_text(STARTING_CONFIG))
    broken["provas"]["MAN"]["result"]["column"] = ""

    # Act: ask for the preview.
    answer = preview(admin, "MAN", 26, 2, config=broken)

    # Assert: "Teste não feito", with the place and the rule.
    assert answer["refused_html"].startswith("Teste não feito"), "no preview of a refused form"
    assert "<code>provas.MAN.result.column</code>" in answer["refused_html"], "where"


# --- Saving ---

FORM_EDIT_SCRIPT = """
const model = await import(`${scripts}/results_config_model.js`);
const changes = await import(`${scripts}/results_config_changes.js`);
// What the form writes into the JSON box after two edits: Suspensão 1
// shown for the last 3 s instead of from its mark, and the AVF speed's unit.
let document = model.readConfigText(input.text).document;
document = changes.withAction(document, { name: "result_start", provaId: "ST1" }, "end");
const unit = ["provas", "AVF", "speed", "unit"];
document = model.withFieldInput(document, unit, "km/h ", { type: "text", fallback: "" });
console.log(JSON.stringify({ text: model.configText(document) }));
"""


def test_saving_what_the_form_wrote_stores_it_like_the_json_view(admin, harness):
    # Arrange: the starting configuration saved; the text the form writes
    # after two edits (computed by the form's own script in Node).
    set_up(harness)
    form_text = run_node(FORM_EDIT_SCRIPT, {"text": as_text(STARTING_CONFIG)})["text"]

    # Act: "Salvar" sends the JSON box, as from either view.
    response = post_form(admin, "/review/admin/pass-results", config_text=form_text, action="save")

    # Assert: stored exactly as written, with one admin history entry.
    assert response.status_code == 303, response.text
    saved = harness.client.get("/admin/pass-results", auth=harness.admin_auth).json()
    assert saved["config_text"] == form_text, "the form's JSON is stored as it is"
    stored = json.loads(saved["config_text"])
    assert stored["provas"]["ST1"]["result"]["seconds_before_end"] == 3, "the first edit"
    assert "from_mark" not in stored["provas"]["ST1"]["result"], "one timing only"
    history = admin.get(SETTINGS).text
    assert history.count("configuração dos resultados das passagens alterada") == 2, (
        "one entry for the starting save, one for this one"
    )


def test_the_same_text_from_the_json_view_changes_nothing_more(admin, harness):
    # Arrange: the form's text saved once (as above).
    set_up(harness)
    form_text = run_node(FORM_EDIT_SCRIPT, {"text": as_text(STARTING_CONFIG)})["text"]
    post_form(admin, "/review/admin/pass-results", config_text=form_text, action="save")

    # Act: the very same text saved again, this time typed in the JSON view
    # (browsers send its line ends as CRLF).
    post_form(
        admin,
        "/review/admin/pass-results",
        config_text=form_text.replace("\n", "\r\n"),
        action="save",
    )

    # Assert: the same stored text, and no new history entry (nothing changed).
    saved = harness.client.get("/admin/pass-results", auth=harness.admin_auth).json()
    assert saved["config_text"] == form_text, "both views store the same thing"
    history = admin.get(SETTINGS).text
    assert history.count("configuração dos resultados das passagens alterada") == 2, (
        "saving the same configuration again is not a change"
    )


# --- Who may ---


def test_a_reviewer_gets_none_of_the_forms_endpoints(reviewer, harness):
    # Arrange: event 26BR set up by the admin.
    set_up(harness)

    # Act: the reviewer asks each endpoint.
    statuses = [
        reviewer.get(f"{API}/tables").status_code,
        reviewer.get(f"{API}/tables/MAN").status_code,
        reviewer.post(f"{API}/check", json={"config_text": "{}"}).status_code,
        reviewer.post(
            f"{API}/preview",
            json={"config_text": "", "prova_id": "MAN", "car_number": 26, "passagem": 1},
        ).status_code,
    ]

    # Assert: forbidden every time (the orchestrator says so).
    assert statuses == [403, 403, 403, 403], "the configuration is the admins' business"
