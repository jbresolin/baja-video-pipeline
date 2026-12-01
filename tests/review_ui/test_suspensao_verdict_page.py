"""The review UI's side of Suspensão's passed / not passed line (LIVESTACK-73).

What this module is for: the orchestrator now builds lines such as
"Passou · 1 cone" for the Suspensão obstacle provas (ST1, ST2, ST3) from a
`verdict` in the pass-results configuration. The review UI shows those
lines exactly like a time line; what is new for it is words:
* a reason for no line, `not_a_verdict` (the value's word is not
  configured), on the job page and in "Testar", with the orchestrator's
  English detail naming the word found;
* the Settings page's sentences for a refused `verdict` block.

What these tests prove: those sentences are pt-BR and say what is wrong;
"Testar" and the job page show the verdict line from the real
orchestrator (with the fake results API serving the 2026 SU table).

What they do not cover: how the orchestrator builds the line
(tests/orchestrator/test_suspensao_verdict_*.py).
"""

import pytest

from orchestrator.domain.pass_results_fetch import poll_due_tables
from review_ui.orchestrator_client import OrchestratorError
from review_ui.pass_result_view import pass_result_box
from review_ui.pass_results_settings_view import config_refusal
from shared.models import PassResultProblem
from tests.orchestrator.suspensao_data import (
    SUSPENSAO_CONFIG_TEXT,
    set_up_suspensao,
    suspensao_job_in_review,
)
from tests.review_ui.admin_browser import post_form
from tests.review_ui.english_guard import english_words_in, visible_text
from tests.review_ui.sample_data import T0, pass_result

FORM = "/review/admin/pass-results"
UNKNOWN_WORD_DETAIL = "the word 'TALVEZ' is not in the verdict map (value 'TALVEZ (1 )')"


# --- The job page's line (no server) ---


def test_an_unknown_word_reads_in_portuguese_with_the_word_found_beside_it():
    # Arrange: the orchestrator says car 14's attempt has a word nobody configured.
    result = pass_result(
        text=None, problem=PassResultProblem.NOT_A_VERDICT, problem_detail=UNKNOWN_WORD_DETAIL
    )

    # Act: the job page's result block.
    box = pass_result_box(result, T0)

    # Assert: a pt-BR reason, and the English detail (with the word) kept apart.
    assert "não é uma das palavras configuradas" in box.status, "the reason in pt-BR"
    assert english_words_in(box.status) == set(), "the sentence itself has no English"
    assert box.detail == UNKNOWN_WORD_DETAIL, "the detail naming 'TALVEZ' is shown beside it"


def test_a_verdict_line_is_shown_like_any_other_line():
    # Arrange: the orchestrator's line for car 14's first attempt at obstacle 1.
    result = pass_result(text="Passou · 1 cone")

    # Act: the job page's result block.
    box = pass_result_box(result, T0)

    # Assert: what goes on the overlay, word for word.
    assert box.status == "Na tarja: Passou · 1 cone", "the line exactly as the orchestrator built"


# --- A refused verdict block (no server) ---


def refusal_sentence(path: str, problem: str, **params) -> str:
    """The Settings page's sentence for a 422 with these details."""
    error = OrchestratorError(
        422, "validation_error", f"{path}: refused", {"path": path, "problem": problem, **params}
    )
    return str(config_refusal(error, for_test=False))


# Each row: the 422's details, words the sentence must contain, and why the row exists.
REFUSALS = [
    # A unit next to a verdict: the sentence names the key that does not fit.
    pytest.param(
        {"path": "provas.ST1.result.unit", "problem": "not_with_verdict", "refused_key": "unit"},
        "<code>unit</code> não combina com <code>verdict</code>",
        id="unit-with-verdict",
    ),
    # A clock next to a verdict: the same sentence, naming the clock.
    pytest.param(
        {"path": "provas.ST1.clock", "problem": "not_with_verdict", "refused_key": "clock"},
        "<code>clock</code> não combina com <code>verdict</code>",
        id="clock-with-verdict",
    ),
    # Count names without a verdict to count for.
    pytest.param(
        {"path": "provas.ST1.result.count", "problem": "count_needs_verdict"},
        "só vale junto com <code>verdict</code>",
        id="count-alone",
    ),
    # An empty verdict map.
    pytest.param(
        {"path": "provas.ST1.result.verdict", "problem": "empty_verdict"},
        "precisa de pelo menos uma palavra",
        id="empty-verdict",
    ),
    # The same word twice once case and accents are ignored: the word is named.
    pytest.param(
        {"path": "provas.ST1.result.verdict.Nao", "problem": "same_verdict_word", "word": "Nao"},
        "“Nao” é a mesma palavra que outra",
        id="same-word",
    ),
]


@pytest.mark.parametrize(("details", "expected"), REFUSALS)
def test_a_refused_verdict_block_is_explained_in_portuguese(details, expected):
    # Arrange: the orchestrator's 422 details for this mistake.
    path = details.pop("path")
    problem = details.pop("problem")

    # Act: the sentence the Settings page shows.
    sentence = refusal_sentence(path, problem, **details)

    # Assert: the place, the reason in pt-BR, and no English message needed.
    assert f"<code>{path}</code>" in sentence, "the page must point at the bad key"
    assert expected in sentence, "and say what is wrong"
    assert 'lang="en"' not in sentence, "a known problem needs no English"


# --- Against the real orchestrator ---


def test_testar_shows_the_st1_line(admin, harness):
    # Arrange: event 26SU with ST1–ST3 configured, the real table served.
    set_up_suspensao(harness)

    # Act: the admin clicks "Testar" for ST1, car 14, passagem 1 ("SIM (1 )").
    response = post_form(
        admin,
        FORM,
        action="test",
        config_text=SUSPENSAO_CONFIG_TEXT,
        test_prova="ST1",
        test_car="14",
        test_passagem="1",
    )

    # Assert: the line in the pill, from the shared table, all in pt-BR.
    assert response.status_code == 200, response.text
    html = response.text
    assert '<p class="pass-pill">Passou · 1 cone</p>' in html, "Testar shows the line"
    assert "Tabela <code>26SU_SUS</code> baixada" in html, "read from the shared SUS table"
    assert not english_words_in(visible_text(html)), "the page stays in pt-BR"


def test_testar_names_an_unknown_word(admin, harness):
    # Arrange: event 26SU configured; car 11's first attempt written with a new word.
    set_up_suspensao(harness)
    table = harness.results_api.tables["26SU_SUS"]
    car_11 = next(row for row in table["rows"] if row["team"]["number"] == 11)
    car_11["cells"][3]["raw"][0] = "TALVEZ (2 )"

    # Act: "Testar" for ST1, car 11, passagem 1.
    html = post_form(
        admin,
        FORM,
        action="test",
        config_text=SUSPENSAO_CONFIG_TEXT,
        test_prova="ST1",
        test_car="11",
        test_passagem="1",
    ).text

    # Assert: the pt-BR reason, and the word found in the English detail.
    assert "não é uma das palavras configuradas" in html, "the reason in pt-BR"
    assert "TALVEZ" in html, "the word found is shown"


def test_the_job_page_shows_the_verdict_line(reviewer, harness):
    # Arrange: car 14's second attempt at obstacle 2 ("NÃO (0 )") in review, table fetched.
    set_up_suspensao(harness)
    job_id = suspensao_job_in_review(harness, obstacle=2, car=14, passagem=2)
    poll_due_tables(harness.context)

    # Act: the reviewer opens the job page.
    page = reviewer.get(f"/review/jobs/{job_id}").text

    # Assert: the box is ticked by default and says what goes on air.
    assert 'name="show_pass_result" checked' in page, "shown by default"
    assert "Na tarja: Não passou" in page, "the line built from the verdict"
