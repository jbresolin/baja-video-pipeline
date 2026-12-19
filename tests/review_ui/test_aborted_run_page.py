"""The job page's "Não concluiu" block and the review UI's other words for it (LIVESTACK-91).

What this module is for: for a prova in the pass-results configuration,
the job page has a "Não concluiu" block (_pass_abort.html): the box "A
passagem não foi concluída (abandono)" and, while it is ticked, the
"Abandono" mark (set like the largada), a line saying where the text
goes on the clip, and hidden warnings the scripts show. The parts that
need an official time are marked [data-official-only], so the page's
stylesheet hides them while the box is ticked. Elsewhere in the review
UI: the live blocks bring it as the prova is typed, a clip whose abort
text changed says so in words, a job waiting for an updated PC says
which, and Frota names the render feature.

What these tests prove, against the fake orchestrator: the block's
contents (ticked or not, the mark, the prova's text, where it goes), its
absence for a prova that does not offer it, the shortcut, the cut bar's
line, the official-only markers and the stylesheet rules, the live
blocks' answer, and every sentence in pt-BR.

What they do not cover: the scripts (test_aborted_run_js.py) and a real
browser.
"""

import pytest

from orchestrator.domain.render_features import NO_HOLDER_CAN_RENDER_ABORTED_RUN
from review_ui.catalog import text
from review_ui.clip_inputs_view import difference_sentence
from review_ui.job_view import NO_HOLDER_CAN_RENDER_ABORTED_RUN_REASON, describe_waiting_reason
from review_ui.templating import STATIC_DIR
from shared.models import AbortPlace, PassPreview, RenderAbort, RenderInputField, RenderInputs
from tests.review_ui.sample_data import (
    aborted_run_job,
    pass_abort,
    pass_clock,
    pass_clock_job,
    pass_result,
)

BLOCKS_URL = "/review/api/jobs/job-awaiting-1/pass-blocks"


def job_page(ui, fake_orchestrator, job) -> str:
    """The job page of `job`, as the reviewer's browser gets it."""
    fake_orchestrator.add_job(job)
    response = ui.get(f"/review/jobs/{job.id}")
    assert response.status_code == 200, response.text
    return response.text


# --- The block ---


def test_a_ticked_and_marked_run_shows_the_box_ticked_and_the_mark(ui, fake_orchestrator):
    # Arrange: car 26's run marked "Não concluiu" at 41.25 s.
    job = aborted_run_job()

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: the block, the box ticked, the mark, the shortcut's button.
    assert 'id="pass-abort"' in html, "the 'Não concluiu' block is on the page"
    assert 'name="run_aborted" checked' in html, "the box as saved"
    assert 'name="abort_mark_s"' in html and 'value="41.250"' in html, "the mark as saved"
    assert 'data-set-mark="abort"' in html, "'Marcar' sets the abort mark"
    assert "<kbd>a</kbd>" in html, "with its key"
    assert "data-clear-abort-mark" in html, "and 'Limpar'"


def test_the_block_says_where_the_text_goes(ui, fake_orchestrator):
    # Arrange: the same run, once with a clock and once without one.
    with_clock = aborted_run_job("job-aborted-clock")
    without_clock = aborted_run_job(
        "job-aborted-no-clock", pass_abort=pass_abort(place=AbortPlace.RESULT_LINE)
    )

    # Act: open both pages.
    clock_html = job_page(ui, fake_orchestrator, with_clock)
    line_html = job_page(ui, fake_orchestrator, without_clock)

    # Assert: each says where, naming the prova's text.
    assert "dá lugar a <strong>NÃO CONCLUIU</strong>" in clock_html, "in the clock's place"
    assert "<strong>NÃO CONCLUIU</strong> aparece no lugar do resultado" in line_html, (
        "in the result line's place"
    )


def test_the_warnings_are_on_the_page_hidden(ui, fake_orchestrator):
    # Arrange + act: the page of an abandoned run marked at 41.25 s.
    html = job_page(ui, fake_orchestrator, aborted_run_job())

    # Assert: the warnings the scripts show, hidden; the "mark it" hint hidden (marked).
    assert 'id="pass-abort-after-cut" hidden' in html, "the after-the-cut warning"
    assert 'id="pass-abort-before-cut" hidden' in html, "the before-the-cut warning"
    assert 'id="pass-abort-no-mark" hidden' in html, "no 'mark it' hint: it is marked"
    assert text("pass_abort.mark_after_cut") in html, "in Portuguese"


def test_an_unmarked_run_shows_the_mark_it_hint(ui, fake_orchestrator):
    # Arrange: ticked but not marked.
    job = aborted_run_job(abort_mark_s=None, pass_abort=pass_abort(abort_mark_s=None, render=None))

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: the hint is shown from the start (the script keeps it current).
    assert f'id="pass-abort-no-mark">{text("pass_abort.no_mark")}' in html, "shown, not hidden"


def test_the_details_and_the_official_only_parts_are_marked_for_the_stylesheet(
    ui, fake_orchestrator
):
    # Arrange + act: the page of an abandoned run (it has a result block and a clock).
    html = job_page(ui, fake_orchestrator, aborted_run_job())
    stylesheet = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")

    # Assert: the block's details only while ticked, the official parts hidden then.
    assert 'class="abort-details" data-abort-only' in html, "the details are abort-only"
    assert 'class="pass-result" data-official-only id="pass-result"' in html, (
        "the result block is hidden for an abandoned run"
    )
    assert 'data-official-only id="pass-clock-status"' in html, "and the clock's stop"
    assert ".review-form:not(.run-aborted) [data-abort-only] { display: none; }" in stylesheet
    assert ".review-form.run-aborted [data-official-only] { display: none; }" in stylesheet


def test_the_cut_bar_has_the_abort_line_and_the_shortcuts_list_a(ui, fake_orchestrator):
    # Arrange + act: the page of an abandoned run.
    html = job_page(ui, fake_orchestrator, aborted_run_job())

    # Assert: the line the player moves, and the shortcut in the box.
    assert 'id="abort-mark" hidden' in html, "the cut bar's line, hidden until drawn"
    assert text("shortcuts.abort_mark") in html, "the a key is listed"


def test_a_prova_that_does_not_offer_it_has_no_block(ui, fake_orchestrator):
    # Arrange: car 26's run from an orchestrator before 2.23.0 (no pass_abort).
    job = pass_clock_job("job-no-abort")

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: no block, no shortcut, but the slot the script fills is there.
    assert 'id="pass-abort"' not in html, "nothing to offer"
    assert text("shortcuts.abort_mark") not in html, "and no a key"
    assert 'id="pass-abort-slot"' in html, "the slot stays for the live blocks"


# --- The live blocks (typing the prova) ---


def test_the_live_blocks_bring_the_block_and_the_preview_text(ui, fake_orchestrator):
    # Arrange: what the orchestrator answers for car 26's Manobrabilidade run.
    fake_orchestrator.pass_previews["Manobrabilidade"] = PassPreview(
        pass_result=pass_result(),
        pass_clock=pass_clock(largada_s=None, render=None),
        pass_abort=pass_abort(aborted=False, abort_mark_s=None, render=None),
    )

    # Act: the page asks for the blocks while the reviewer types the prova.
    answer = ui.get(BLOCKS_URL, params={"prova": "Manobrabilidade"}).json()

    # Assert: the block unticked, and the preview's text and clock format.
    assert 'id="pass-abort"' in answer["abort_html"], "the block comes with the prova"
    assert 'name="run_aborted" >' in answer["abort_html"], "unticked"
    assert answer["preview"]["abort_text"] == "NÃO CONCLUIU", "the preview's text"
    assert answer["preview"]["clock_format"] == {"decimals": 1, "unit": "s"}, "and the clock's"


def test_the_live_blocks_bring_none_for_a_prova_without_it(ui):
    # Arrange: nothing configured for "Enduro" in the fake.

    # Act: the page asks for the blocks.
    answer = ui.get(BLOCKS_URL, params={"prova": "Enduro"}).json()

    # Assert: no block, no preview text.
    assert answer["abort_html"] is None, "the block goes away"
    assert answer["preview"]["abort_text"] is None, "and the preview draws none"


# --- A clip whose abort text changed ---

NOW = RenderAbort(mark_s=41.25, text="NÃO CONCLUIU")


# Each row: the abort on air, the abort now, the sentence, and why the row exists.
OUTDATED_CASES = [
    # Ticked and marked after the clip was made.
    pytest.param(
        None, NOW,
        "A passagem agora está como não concluída: o clipe mostraria “NÃO CONCLUIU” a "
        "partir de 0:41,250.",
        id="added",
    ),
    # Unticked since.
    pytest.param(
        NOW, None,
        "O clipe no ar mostra “NÃO CONCLUIU” a partir de 0:41,250; agora a passagem não "
        "está mais como não concluída.",
        id="removed",
    ),
    # The mark moved.
    pytest.param(
        NOW, RenderAbort(mark_s=43.0, text="NÃO CONCLUIU"),
        "O texto de abandono mudou: o clipe no ar tem “NÃO CONCLUIU” a partir de 0:41,250; "
        "agora seria “NÃO CONCLUIU” a partir de 0:43,000.",
        id="mark-moved",
    ),
    # The prova's text changed in Settings.
    pytest.param(
        NOW, RenderAbort(mark_s=41.25, text="Abandonou"),
        "O texto de abandono mudou: o clipe no ar tem “NÃO CONCLUIU” a partir de 0:41,250; "
        "agora seria “Abandonou” a partir de 0:41,250.",
        id="text-changed",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("on_air", "now", "expected"), OUTDATED_CASES)
def test_a_changed_abort_text_is_said_in_words(on_air, now, expected):
    # Arrange: the clip's inputs and the review's, differing only in the abort.
    clip, review = RenderInputs(pass_abort=on_air), RenderInputs(pass_abort=now)

    # Act: the sentence for the "abort" difference.
    sentence = difference_sentence(RenderInputField.ABORT, clip, review)

    # Assert: what is on air and what would be, in pt-BR.
    assert sentence == expected, "the banner must say what changed"


# --- Waiting for an updated PC, and Frota ---


def test_a_job_waiting_for_an_updated_pc_says_so():
    # Arrange: the orchestrator's waiting reason for this feature.

    # Act: put it in pt-BR.
    waiting = describe_waiting_reason(NO_HOLDER_CAN_RENDER_ABORTED_RUN_REASON)

    # Assert: the version to install, in pt-BR, with no English left over.
    assert "Baja Worker 0.14.0" in waiting.text, "the version to install"
    assert waiting.detail is None, "a known reason needs no English"


def test_the_waiting_reason_is_the_orchestrators_own():
    # Arrange: the sentence the orchestrator sends (orchestrator/domain/render_features.py).

    # Act: nothing to do; the two must be the same text.

    # Assert: a change on one side alone would leave the reason in English.
    assert NO_HOLDER_CAN_RENDER_ABORTED_RUN_REASON == NO_HOLDER_CAN_RENDER_ABORTED_RUN


def test_frota_names_the_render_feature_in_portuguese():
    # Arrange + act: the feature's name on the Frota page.
    name = text("render_feature.aborted_run")

    # Assert: words a volunteer understands.
    assert name == "passagem não concluída", "the feature's pt-BR name"
