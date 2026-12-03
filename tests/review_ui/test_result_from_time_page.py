"""The review UI's side of LIVESTACK-75: the result line from a mark or the clip's end.

What this module is for: for a prova without a clock (Suspensão, for one)
the configuration may now say when the result appears in the clip. The
job page's "Resultado da passagem" block then shows:

* the mark mode (`from_mark`): a "Resultado" mark like the largada's
  (field, "Marcar" with the r key, "Limpar"), the r key in the shortcuts
  box, and "Sem marca de resultado: o resultado aparece no clipe todo."
  while nothing is marked;
* the end mode (`seconds_before_end`): one line, "Resultado: aparece 3 s
  antes do fim do clipe.", and N on the block for the page scripts;
* neither: the block as before.

The cut bar has a place for the result's line in every mode (the scripts
show it). A clip whose result now starts elsewhere says so in words, a job
waiting for a 0.10.0 PC says so, "Testar" names the mode, and the Settings
page explains a refused combination in pt-BR.

What these tests prove: those pages and sentences, with a fake
orchestrator (`ui`) and, at the end, against the REAL orchestrator
(`reviewer`, `admin`, `harness`): the live block of a new video and
"Testar".

What they do not cover: the page scripts (test_result_from_time_js.py)
and the orchestrator's rules (tests/orchestrator/test_result_from_time_*.py).

Sample data: car 14's first Suspensão 1 attempt, "Passou · 1 cone".
"""

import pytest

from orchestrator.domain.render_features import NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME
from orchestrator.testing.scenarios import hold_raw, make_proxy, receive_job
from review_ui.clip_inputs_view import difference_sentence
from review_ui.job_view import (
    NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME_REASON,
    describe_waiting_reason,
)
from review_ui.orchestrator_client import OrchestratorError
from review_ui.pass_results_settings_view import config_refusal
from review_ui.pass_results_trial_view import trial_result_timing
from shared.models import PassResultTestResponse, RenderInputField, RenderInputs, WorkerRole
from tests.orchestrator.result_from_time_data import FROM_MARK_CONFIG_TEXT, LAST_3_S_CONFIG_TEXT
from tests.orchestrator.suspensao_data import set_up_suspensao
from tests.review_ui.admin_browser import post_form
from tests.review_ui.english_guard import english_words_in, visible_text
from tests.review_ui.sample_data import make_job, pass_result

SUSPENSAO_LINE = "Passou · 1 cone"
NO_MARK_LINE = "Sem marca de resultado: o resultado aparece no clipe todo."
END_LINE = "Resultado: aparece 3 s antes do fim do clipe."


def suspensao_job(job_id: str, **result_changes):
    """Car 14's first Suspensão 1 attempt, cut 0.5–9.5 s, its result with these changes."""
    result = pass_result(text=SUSPENSAO_LINE, **result_changes)
    return make_job(
        job_id,
        prova="Suspensão 1",
        car_number=14,
        passagem=1,
        cut_in_s=0.5,
        cut_out_s=9.5,
        pass_result=result,
    )


def result_block(html: str) -> str:
    """The "Resultado da passagem" block of a page, from its opening tag to its end."""
    start = html.index('<div class="pass-result"')
    return html[start : html.index('id="pass-result-status"', start)]


# --- The job page, mark mode ---


def test_the_mark_mode_offers_the_resultado_mark(ui, fake_orchestrator):
    # Arrange: car 14's job, the prova in the mark mode, nothing marked.
    fake_orchestrator.add_job(suspensao_job("job-mark", from_mark=True))

    # Act: open the job page.
    block = result_block(ui.get("/review/jobs/job-mark").text)

    # Assert: the field, "Marcar" with r, "Limpar", and the "no mark" line.
    assert 'name="result_mark_s"' in block, "the mark field"
    assert ">Resultado <span" in block, "labelled 'Resultado'"
    assert 'data-set-mark="result"' in block and "<kbd>r</kbd>" in block, "Marcar, key r"
    assert "data-clear-result-mark" in block, "Limpar"
    assert NO_MARK_LINE in block, "the page says the result is on the whole clip"
    assert 'id="pass-result-no-mark">' in block, "and shows that line while nothing is marked"


def test_a_saved_mark_fills_the_field_and_hides_the_no_mark_line(ui, fake_orchestrator):
    # Arrange: car 14's job marked at 6.2 s.
    fake_orchestrator.add_job(
        suspensao_job("job-marked", from_mark=True, result_mark_s=6.2, result_start_s=6.2)
    )

    # Act: open the job page.
    block = result_block(ui.get("/review/jobs/job-marked").text)

    # Assert: the field holds the mark with 3 decimals; the hint is hidden.
    assert 'value="6.200"' in block, "the mark as the field writes it"
    assert 'id="pass-result-no-mark" hidden>' in block, "the 'no mark' line is hidden"


def test_the_r_key_is_in_the_shortcuts_box_and_the_cut_bar_has_the_line(ui, fake_orchestrator):
    # Arrange: car 14's job in the mark mode.
    fake_orchestrator.add_job(suspensao_job("job-keys", from_mark=True))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-keys").text

    # Assert: the shortcut listed, and the line's place on the cut bar.
    assert "Marcar o resultado (o carro cruza a linha ou fica preso)" in html, "r is listed"
    assert 'id="result-mark"' in html, "the cut bar has the result's line"


# --- The job page, end mode and no mode ---


def test_the_end_mode_has_one_line_and_carries_n(ui, fake_orchestrator):
    # Arrange: car 14's job, the prova showing the result for the last 3 s.
    fake_orchestrator.add_job(suspensao_job("job-end", seconds_before_end=3, result_start_s=6.5))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-end").text
    block = result_block(html)

    # Assert: the line, N for the scripts, and none of the mark's controls.
    assert END_LINE in block, "the line must say the mode"
    assert 'data-result-seconds-before-end="3.0"' in block, "the scripts must find N"
    assert 'name="result_mark_s"' not in block, "no mark field"
    assert NO_MARK_LINE not in block, "never asks for a mark"
    assert "Marcar o resultado" not in html, "r is not in the shortcuts box"


def test_a_decimal_n_is_written_with_a_comma(ui, fake_orchestrator):
    # Arrange: the prova shows the result for the last 2.5 s.
    fake_orchestrator.add_job(suspensao_job("job-end-decimal", seconds_before_end=2.5))

    # Act: open the job page.
    block = result_block(ui.get("/review/jobs/job-end-decimal").text)

    # Assert: "2,5 s", the Brazilian way.
    assert "Resultado: aparece 2,5 s antes do fim do clipe." in block, "a decimal comma"


def test_without_a_mode_the_block_is_as_before(ui, fake_orchestrator):
    # Arrange: car 14's job, the prova with neither key.
    fake_orchestrator.add_job(suspensao_job("job-plain"))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-plain").text
    block = result_block(html)

    # Assert: no mark, no line, no N, no shortcut.
    assert 'name="result_mark_s"' not in block, "no mark field"
    assert "data-result-seconds-before-end" not in block, "no N"
    assert END_LINE not in block and NO_MARK_LINE not in block, "no mode line"
    assert "Marcar o resultado" not in html, "no r shortcut"


@pytest.mark.parametrize(
    "result_changes",
    [
        # The mark mode's block.
        pytest.param({"from_mark": True}, id="mark-mode"),
        # The end mode's block.
        pytest.param({"seconds_before_end": 3}, id="end-mode"),
    ],
)
def test_the_block_is_all_in_portuguese(ui, fake_orchestrator, result_changes):
    # Arrange: car 14's job in this mode.
    fake_orchestrator.add_job(suspensao_job("job-pt", **result_changes))

    # Act: open the page and keep the block's visible text.
    block = result_block(ui.get("/review/jobs/job-pt").text)

    # Assert: no English words a reviewer would read.
    assert english_words_in(visible_text(block)) == set(), "the block must be pt-BR"


# --- A clip whose result now starts elsewhere ---


# Each row: the start on air, the start now, the sentence, and why the row exists.
OUTDATED_CASES = [
    # The mark moved.
    pytest.param(
        6.2, 7.0,
        "O resultado (Passou · 1 cone) aparece em outro momento: no clipe no ar, a partir de "
        "0:06,200; agora seria a partir de 0:07,000.",
        id="mark-moved",
    ),
    # The mark removed: the whole clip now.
    pytest.param(
        6.2, None,
        "O resultado (Passou · 1 cone) aparece em outro momento: no clipe no ar, a partir de "
        "0:06,200; agora seria no clipe todo.",
        id="mark-removed",
    ),
    # The mode switched on for a clip that had it on the whole clip.
    pytest.param(
        None, 6.5,
        "O resultado (Passou · 1 cone) aparece em outro momento: no clipe no ar, no clipe "
        "todo; agora seria a partir de 0:06,500.",
        id="mode-switched-on",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("clip_start", "now_start", "expected"), OUTDATED_CASES)
def test_a_moved_result_start_is_said_in_words(clip_start, now_start, expected):
    # Arrange: the same line on air and now, cut in at 0.5 s, from these starts.
    clip = RenderInputs(
        cut_in_s=0.5, pass_result_text=SUSPENSAO_LINE, pass_result_start_s=clip_start
    )
    now = RenderInputs(cut_in_s=0.5, pass_result_text=SUSPENSAO_LINE, pass_result_start_s=now_start)

    # Act: the sentence for the "result_start" difference.
    sentence = difference_sentence(RenderInputField.RESULT_START, clip, now)

    # Assert: where it comes in, on air and now.
    assert sentence == expected, "the banner must say where the result comes in"


# --- Waiting for a 0.10.0 PC ---


def test_a_job_waiting_for_a_0_10_0_pc_says_so():
    # Arrange: the orchestrator's waiting reason for this feature.

    # Act: put it in pt-BR.
    waiting = describe_waiting_reason(NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME_REASON)

    # Assert: the version to install, in pt-BR, with no English left over.
    assert "Baja Worker 0.10.0" in waiting.text, "the version to install"
    assert waiting.detail is None, "a known reason needs no English"


def test_the_waiting_reason_is_the_orchestrators_own():
    # Arrange: the sentence the orchestrator sends (orchestrator/domain/render_features.py).

    # Act: nothing to do; the two must be the same text.

    # Assert: a change on one side alone would leave the reason in English.
    assert NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME_REASON == NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME


# --- "Testar" and the Settings page ---


# Each row: the answer's mode, the words "Testar" adds, and why the row exists.
TESTAR_CASES = [
    # The end mode.
    pytest.param(
        {"result_seconds_before_end": 3}, "(aparece 3 s antes do fim do clipe)", id="end-mode"
    ),
    # The mark mode.
    pytest.param({"result_from_mark": True}, "(aparece na marca de resultado)", id="mark-mode"),
    # The whole clip: nothing to add.
    pytest.param({}, None, id="whole-clip"),
]


@pytest.mark.parametrize(("mode", "expected"), TESTAR_CASES)
def test_testar_says_the_mode(mode, expected):
    # Arrange: the orchestrator's "Testar" answer for car 14, in this mode.
    answer = PassResultTestResponse(text=SUSPENSAO_LINE, **mode)

    # Act: the words the outcome adds under the line.
    words = trial_result_timing(answer)

    # Assert: the mode, as the brief writes it.
    assert words == expected, "Testar must say when the result appears"


def refusal_sentence(path: str, problem: str, **params) -> str:
    """The Settings page's sentence for a 422 with these details."""
    error = OrchestratorError(
        422, "validation_error", f"{path}: refused", {"path": path, "problem": problem, **params}
    )
    return str(config_refusal(error, for_test=False))


# Each row: the 422's details, words the sentence must contain, and why the row exists.
REFUSALS = [
    # Both keys in one result block.
    pytest.param(
        {
            "path": "provas.ST1.result.from_mark", "problem": "not_both",
            "refused_key": "from_mark", "other_key": "seconds_before_end",
        },
        "use <code>from_mark</code> ou <code>seconds_before_end</code>, não os dois",
        id="both-keys",
    ),
    # A start key in a prova with a clock.
    pytest.param(
        {
            "path": "provas.MAN.result.seconds_before_end", "problem": "not_with_clock",
            "refused_key": "seconds_before_end",
        },
        "<code>seconds_before_end</code> não vale numa prova com bloco <code>clock</code>",
        id="with-a-clock",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("details", "expected"), REFUSALS)
def test_a_refused_combination_is_explained_in_portuguese(details, expected):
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


def test_choosing_the_prova_brings_the_mark_without_a_save(reviewer, harness):
    # Arrange: ST1 in the mark mode; a new video, nothing saved.
    set_up_suspensao(harness, config_text=FROM_MARK_CONFIG_TEXT)
    worker = harness.enroll(WorkerRole.MASTER, "new-master")
    job_id = receive_job(harness)
    hold_raw(harness, worker, job_id)
    make_proxy(harness, worker, job_id)

    # Act: what the page asks while the reviewer picks Suspensão 1, car 14, passagem 1.
    answer = reviewer.get(
        f"/review/api/jobs/{job_id}/pass-blocks",
        params={"prova": "Suspensão 1", "car_number": 14, "passagem": 1},
    ).json()

    # Assert: the result block with the mark and its "no mark" line.
    result_html = answer["result_html"]
    assert 'name="result_mark_s"' in result_html, "the mark comes with the live block"
    assert NO_MARK_LINE in result_html, "with the whole-clip line while nothing is marked"
    assert answer["preview"]["result_text"] == SUSPENSAO_LINE, "the preview's line"


def test_testar_shows_the_mode_from_the_real_orchestrator(admin, harness):
    # Arrange: event 26SU with ST1 showing the result for the last 3 s.
    set_up_suspensao(harness, config_text=LAST_3_S_CONFIG_TEXT)

    # Act: the admin clicks "Testar" for ST1, car 14, passagem 1.
    response = post_form(
        admin,
        "/review/admin/pass-results",
        action="test",
        config_text=LAST_3_S_CONFIG_TEXT,
        test_prova="ST1",
        test_car="14",
        test_passagem="1",
    )

    # Assert: the line, then when it appears, all in pt-BR.
    assert response.status_code == 200, response.text
    html = response.text
    assert f'<p class="pass-pill">{SUSPENSAO_LINE}</p>' in html, "the line"
    assert "(aparece 3 s antes do fim do clipe)" in html, "and the mode"
    assert not english_words_in(visible_text(html)), "the page stays in pt-BR"
