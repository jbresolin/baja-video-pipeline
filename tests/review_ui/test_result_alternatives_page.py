"""The review UI's side of the result from whichever column has a value (LIVESTACK-89).

What this module is for: with `or` in a prova's configuration the
orchestrator builds the result line from the first column that has a
value for the run (Tração: "23,03 s" from "Tempo", or "15,81 m" from
"Distância"). The review UI shows the line exactly like any other; what
is new for it is words:
* "Testar" on Settings says which column the value came from, "Tempo:
  23,03 s", because the admin is checking a configuration and the line
  alone does not say whether the alternative was used;
* the form's live preview says the same under its stage, while the pills
  on the stage show the line as the clip will, without the column;
* the Settings page's sentences for a refused `or` list.

What these tests prove: those sentences are pt-BR and say what is wrong;
"Testar", the preview, the form's check and the job page show the right
thing from the real orchestrator (with the fake results API serving the
Tração table of tests/orchestrator/tracao_data.py).

What they do not cover: how the orchestrator builds the line and checks
the configuration (tests/orchestrator/test_result_alternatives_*.py), and
the form's rows (test_result_alternatives_js.py).
"""

import pytest

from review_ui.orchestrator_client import OrchestratorError
from review_ui.pass_result_view import pass_result_box
from review_ui.pass_results_settings_view import config_refusal
from review_ui.pass_results_trial_view import trial_outcome
from shared.models import PassResultProblem, PassResultTestRequest, PassResultTestResponse
from tests.orchestrator.tracao_data import (
    TRACAO_CONFIG_TEXT,
    as_text,
    set_up_tracao,
    tracao_config_with,
    tracao_job_in_review,
)
from tests.review_ui.admin_browser import post_form
from tests.review_ui.english_guard import english_words_in, visible_text
from tests.review_ui.sample_data import T0, pass_result

FORM = "/review/admin/pass-results"
API = "/review/api/admin/pass-results"


def outcome_of_testar(**answer_fields):
    """What the "Testar" block shows for an orchestrator answer about Tração, car 2."""
    request = PassResultTestRequest(prova_id="TRA", car_number=2, passagem=2)
    return trial_outcome(request, PassResultTestResponse(**answer_fields), T0, unsaved=False)


# --- "Testar" in words (no server) ---


def test_testar_puts_the_column_in_front_of_the_line():
    # Arrange: the orchestrator answers the time and says it came from "Tempo".
    answer = {"text": "23,03 s", "result_column": "Tempo"}

    # Act: what the "Testar" block shows.
    outcome = outcome_of_testar(**answer)

    # Assert: the column, then the line.
    assert outcome.text == "Tempo: 23,03 s", "Testar names the column the value came from"
    assert outcome.problem is None, "a line, so no reason for its absence"


def test_testar_names_the_alternative_column_when_it_gave_the_value():
    # Arrange: the run has only a distance: the alternative column gave the value.
    answer = {"text": "15,81 m", "result_column": "Distância"}

    # Act: what the "Testar" block shows.
    outcome = outcome_of_testar(**answer)

    # Assert: the alternative is named, so the admin sees it was used.
    assert outcome.text == "Distância: 15,81 m", "the alternative column is named"


def test_testar_shows_the_line_alone_for_a_result_with_one_column():
    # Arrange: a prova without alternatives: the orchestrator names no column.
    answer = {"text": "66 s · 4 cones → 86 s", "result_column": None}

    # Act: what the "Testar" block shows.
    outcome = outcome_of_testar(**answer)

    # Assert: the line as it always was.
    assert outcome.text == "66 s · 4 cones → 86 s", "nothing is added for a one-column result"


def test_testar_without_a_line_says_why_and_names_no_column():
    # Arrange: neither column has a value for the run.
    answer = {"text": None, "problem": PassResultProblem.NO_RESULT_YET, "result_column": None}

    # Act: what the "Testar" block shows.
    outcome = outcome_of_testar(**answer)

    # Assert: no line, and the usual pt-BR reason.
    assert outcome.text is None, "there is no line to show"
    assert "Ainda sem resultado oficial" in outcome.problem, "the reason in pt-BR"


def test_the_job_page_shows_the_line_without_the_column():
    # Arrange: the orchestrator's line for a run that has only a distance.
    result = pass_result(text="15,81 m")

    # Act: the job page's result block.
    box = pass_result_box(result, T0)

    # Assert: what goes on the overlay, word for word: the reviewer is not configuring anything.
    assert box.status == "Na tarja: 15,81 m", "the line exactly as the clip will show it"


# --- A refused `or` list (no server) ---


def refusal_sentence(path: str, problem: str, **params) -> str:
    """The Settings page's sentence for a 422 with these details."""
    error = OrchestratorError(
        422, "validation_error", f"{path}: refused", {"path": path, "problem": problem, **params}
    )
    return str(config_refusal(error, for_test=False))


# Each row: the 422's details, words the sentence must contain; the comment says why it exists.
REFUSALS = [
    # An empty list: the sentence says to add a column or delete the key.
    pytest.param(
        {"path": "provas.TRA.result.or", "problem": "no_alternatives"},
        "a lista <code>or</code> está vazia",
        id="empty-or",
    ),
    # More than three: the shared "too many" sentence, with the limit.
    pytest.param(
        {"path": "provas.TRA.result.or", "problem": "too_many", "maximum": 3},
        "a lista pode ter no máximo 3 itens",
        id="four-alternatives",
    ),
    # A column read twice: the column is named, and why it makes no sense.
    pytest.param(
        {"path": "provas.TRA.result.or[0].column", "problem": "same_column", "column": "Tempo"},
        "a coluna “Tempo” já é lida antes desta alternativa",
        id="same-column",
    ),
    # `or` next to a verdict: the verdict's own sentence, naming `or`.
    pytest.param(
        {"path": "provas.TRA.result.or", "problem": "not_with_verdict", "refused_key": "or"},
        "<code>or</code> não combina com <code>verdict</code>",
        id="or-with-verdict",
    ),
    # A verdict inside an alternative.
    pytest.param(
        {"path": "provas.TRA.result.or[0].verdict", "problem": "alternative_with_verdict"},
        "uma alternativa é sempre um número",
        id="verdict-in-alternative",
    ),
    # `or` in a prova with a clock: the sentence says what the clock needs.
    pytest.param(
        {
            "path": "provas.TRA.result.or",
            "problem": "alternatives_not_with_clock",
            "refused_key": "or",
        },
        "<code>or</code> não vale em prova com cronômetro",
        id="or-with-clock",
    ),
]


@pytest.mark.parametrize(("details", "expected"), REFUSALS)
def test_a_refused_or_list_is_explained_in_portuguese(details, expected):
    # Arrange: the orchestrator's 422 details for this mistake.
    params = dict(details)
    path = params.pop("path")
    problem = params.pop("problem")

    # Act: the sentence the Settings page shows.
    sentence = refusal_sentence(path, problem, **params)

    # Assert: the place, the reason in pt-BR, and no English message needed.
    assert f"<code>{path}</code>" in sentence, "the page must point at the bad key"
    assert expected in sentence, "and say what is wrong"
    assert 'lang="en"' not in sentence, "a known problem needs no English"


# --- Against the real orchestrator ---


def click_testar(admin, car: int, passagem: int) -> str:
    """ "Testar" on Settings for Tração with the brief's configuration; the page's HTML."""
    response = post_form(
        admin,
        FORM,
        action="test",
        config_text=TRACAO_CONFIG_TEXT,
        test_prova="TRA",
        test_car=str(car),
        test_passagem=str(passagem),
    )
    assert response.status_code == 200, response.text
    return response.text


def preview(admin, car: int, passagem: int, config_text: str = TRACAO_CONFIG_TEXT) -> dict:
    """The form's live preview of an unsaved configuration, as the form's script asks it."""
    body = {"config_text": config_text, "prova_id": "TRA", "car_number": car, "passagem": passagem}
    response = admin.post(f"{API}/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_testar_for_a_finished_run_shows_the_time_and_its_column(admin, harness):
    # Arrange: event 26SU with Tração configured, its table served.
    set_up_tracao(harness)

    # Act: the admin clicks "Testar" for car 2's second run, which it finished.
    html = click_testar(admin, car=2, passagem=2)

    # Assert: the time with the column it came from, all in pt-BR.
    assert '<p class="pass-pill">Tempo: 23,03 s</p>' in html, "Testar names the column"
    assert "Tabela <code>26SU_TRA</code> baixada" in html, "read from the Tração table"
    assert not english_words_in(visible_text(html)), "the page stays in pt-BR"


def test_testar_for_an_unfinished_run_shows_the_distance_and_its_column(admin, harness):
    # Arrange: event 26SU with Tração configured.
    set_up_tracao(harness)

    # Act: "Testar" for car 2's first run, where it stopped on the way.
    html = click_testar(admin, car=2, passagem=1)

    # Assert: the distance, from the alternative column.
    assert '<p class="pass-pill">Distância: 15,81 m</p>' in html, "the alternative is named"


def test_testar_for_a_run_with_neither_value_says_no_result_yet(admin, harness):
    # Arrange: event 26SU with Tração configured; car 11 has not run.
    set_up_tracao(harness)

    # Act: "Testar" for car 11's first run.
    html = click_testar(admin, car=11, passagem=1)

    # Assert: no pill, and the usual reason.
    assert 'class="pass-pill"' not in html, "no line to show"
    assert "Ainda sem resultado oficial" in html, "the reason in pt-BR"


def test_the_preview_names_the_column_and_the_pill_shows_the_line_as_the_clip_will(admin, harness):
    # Arrange: event 26SU; the form holds the brief's configuration (saved or not).
    set_up_tracao(harness)

    # Act: the form's preview for car 2's two runs.
    finished = preview(admin, car=2, passagem=2)
    stopped = preview(admin, car=2, passagem=1)

    # Assert: under the stage, the line with its column; on the stage, the line alone.
    assert finished["line"] == "Tempo: 23,03 s", "the sentence names the column"
    assert finished["pills"]["result_text"] == "23,03 s", "the pill is what the clip shows"
    assert stopped["line"] == "Distância: 15,81 m", "the alternative is named"
    assert stopped["pills"]["result_text"] == "15,81 m", "and drawn without its name"


def test_the_preview_follows_the_unsaved_rows(admin, harness):
    # Arrange: Tração saved with metres; the form's row now says "cm" and no decimals.
    set_up_tracao(harness)
    edited = tracao_config_with(**{"or": [{"column": "Distância", "unit": "cm"}]})

    # Act: the preview of car 2's first run with the edited form.
    answer = preview(admin, car=2, passagem=1, config_text=as_text(edited))

    # Assert: the edited row's unit and decimals, though nothing was saved.
    assert answer["pills"]["result_text"] == "16 cm", "the live preview uses the form's rows"


def test_the_forms_check_puts_a_bad_row_in_words_at_its_field(admin, harness):
    # Arrange: the form's row picks "Tempo" again, the main column.
    set_up_tracao(harness)
    repeated = tracao_config_with(**{"or": [{"column": "Tempo", "unit": "s"}]})

    # Act: the form asks for the check, as it does after each change.
    answer = admin.post(f"{API}/check", json={"config_text": as_text(repeated)}).json()

    # Assert: one problem, at the row's column field, in the save's own pt-BR words.
    assert answer["valid"] is False, "a save would refuse it"
    assert answer["problems"] == [
        {
            "path": "provas.TRA.result.or[0].column",
            "message_html": (
                "a coluna “Tempo” já é lida antes desta alternativa, então esta nunca seria usada"
            ),
        }
    ], "the problem shows beside the row's column"


def test_a_preview_of_a_refused_form_says_why(admin, harness):
    # Arrange: the form has an empty `or` list (typed in the JSON view).
    set_up_tracao(harness)
    empty = as_text(tracao_config_with(**{"or": []}))

    # Act: ask for the preview.
    answer = preview(admin, car=2, passagem=1, config_text=empty)

    # Assert: "Teste não feito", with the place and the rule.
    assert answer["refused_html"].startswith("Teste não feito"), "no preview of a refused form"
    assert "<code>provas.TRA.result.or</code>" in answer["refused_html"], "where"
    assert "está vazia" in answer["refused_html"], "and why"


def test_saving_a_bad_or_list_is_refused_in_portuguese_and_keeps_the_old_one(admin, harness):
    # Arrange: Tração saved; the box now holds an alternative repeating the main column.
    set_up_tracao(harness)
    repeated = as_text(tracao_config_with(**{"or": [{"column": "Tempo"}]}))

    # Act: "Salvar".
    html = post_form(admin, FORM, action="save", config_text=repeated).text

    # Assert: refused with the place and the reason; the saved configuration still works.
    assert "Configuração não salva" in html, "the save is refused"
    assert "provas.TRA.result.or[0].column" in html, "the place of the problem"
    assert "já é lida antes desta alternativa" in html, "the reason in pt-BR"
    assert preview(admin, car=2, passagem=1)["pills"]["result_text"] == "15,81 m", (
        "the configuration in force is the old one"
    )


def test_the_job_page_shows_the_distance_line(reviewer, harness):
    # Arrange: car 9's second run (stopped at 22,6 m) in review, its table fetched.
    set_up_tracao(harness)
    job_id = tracao_job_in_review(harness, car=9, passagem=2)

    # Act: the reviewer opens the job page.
    page = reviewer.get(f"/review/jobs/{job_id}").text

    # Assert: the box is ticked by default and says what goes on air.
    assert 'name="show_pass_result" checked' in page, "shown by default"
    assert "Na tarja: 22,60 m" in page, "the distance, from the alternative column"
