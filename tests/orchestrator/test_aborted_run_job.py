"""Marking a run as not completed on the job page, and what the job then says (LIVESTACK-91).

What this module is for: a run that was abandoned (the car broke down,
got stuck, left the track) never gets an official time. On the job page
the reviewer ticks "Não concluiu" and marks the moment of the abandonment
("Abandono"). The orchestrator stores both with the review
(`Job.run_aborted`, `Job.abort_mark_s`) and says on the job
(`Job.pass_abort`) whether the prova offers it, the text the clip will
show ("NÃO CONCLUIU" unless Settings say otherwise) and where: in the
clock's place for a prova with a clock, else in the result line's place.

What these tests prove, through the HTTP API of a real orchestrator with
the real Manobrabilidade (a clock) and Suspensão (no clock) tables:

* the box and the mark are saved, reloaded, kept when left out, cleared
  with "Limpar", snapped to the end a hair past it and refused clearly
  past it, like every other mark;
* "Pronto" asks for the mark while the box is ticked;
* the job says where the text goes, and that no result line is drawn;
* the clock of an abandoned run stops at the abort mark, without an
  official time;
* a prova not in the configuration, and a general video, never offer it;
* discarding and restoring keep the two fields (a reprocess: test_aborted_run_render.py);
* the live blocks (typing the prova before a save) bring it too.

What they do not cover: the render task and the render feature
(test_aborted_run_render.py), the configuration's `abort_text`
(test_aborted_run_config.py), the job page itself (tests/review_ui/).
"""

import pytest

from tests.orchestrator.aborted_run_data import (
    ABORT_MARK_S,
    DEFAULT_TEXT,
    LARGADA_S,
    UNITS_AT_THE_ABORT,
    man_job,
    save_review,
    st1_job,
)
from tests.orchestrator.test_avf_speed import new_video
from tests.orchestrator.test_render_inputs import edit_review

VIDEO_DURATION_S = 12.0


# --- Saving and reloading ---


def test_the_box_and_the_mark_are_saved_and_come_back(harness):
    # Arrange: car 26's Manobrabilidade run in review (a prova with a clock).
    job_id = man_job(harness)

    # Act: the reviewer ticks "Não concluiu", marks the breakdown at 4.25 s and saves.
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Assert: reloading the job gives both back, on the job and in its block.
    job = harness.job(job_id)
    assert job["run_aborted"] is True, "the box is stored"
    assert job["abort_mark_s"] == ABORT_MARK_S, "and the mark, in raw-video seconds"
    abort = job["pass_abort"]
    assert abort["aborted"] is True, "the block repeats the box for the page"
    assert abort["abort_mark_s"] == ABORT_MARK_S, "and the mark"


def test_a_job_starts_as_a_run_like_any_other(harness):
    # Arrange + Act: car 26's run in review, nothing ticked.
    job_id = man_job(harness)

    # Assert: offered, but not ticked, not marked, nothing to draw.
    job = harness.job(job_id)
    assert job["run_aborted"] is False, "a new job is not an abandoned run"
    assert job["abort_mark_s"] is None, "and has no abort mark"
    abort = job["pass_abort"]
    assert abort["configured"] is True, "Manobrabilidade is configured, so it is offered"
    assert abort["text"] == DEFAULT_TEXT, "with the default text"
    assert abort["render"] is None, "but nothing is drawn"


def test_leaving_the_fields_out_keeps_them(harness):
    # Arrange: an abandoned run, marked at 4.25 s.
    job_id = man_job(harness)
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Act: a later save that only moves the cut-out ("left out = keep").
    edit_review(harness, job_id, cut_out_s=10.0)

    # Assert: still ticked and still marked.
    job = harness.job(job_id)
    assert job["run_aborted"] is True, "a save without the box must keep it"
    assert job["abort_mark_s"] == ABORT_MARK_S, "and the mark"


def test_limpar_removes_the_mark(harness):
    # Arrange: an abandoned run, marked at 4.25 s.
    job_id = man_job(harness)
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Act: the reviewer presses "Limpar" (the page sends clear_abort_mark).
    edit_review(harness, job_id, clear_abort_mark=True)

    # Assert: no mark, so nothing to draw, but the box stays ticked.
    job = harness.job(job_id)
    assert job["abort_mark_s"] is None, "the mark is gone"
    assert job["run_aborted"] is True, "the box is the reviewer's to untick"
    assert job["pass_abort"]["render"] is None, "without a mark there is nothing to draw"


def test_unticking_the_box_makes_it_a_run_like_any_other_again(harness):
    # Arrange: an abandoned run, marked at 4.25 s, the largada marked too.
    job_id = man_job(harness)
    edit_review(harness, job_id, largada_s=LARGADA_S, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Act: the reviewer unticks "Não concluiu" (a mistake) and saves.
    edit_review(harness, job_id, run_aborted=False)

    # Assert: the mark is kept but unused; the clock stops on the official 66,0 again.
    job = harness.job(job_id)
    assert job["abort_mark_s"] == ABORT_MARK_S, "the mark stays, ready if ticked again"
    assert job["pass_abort"]["render"] is None, "unticked, no abort text"
    assert job["pass_clock"]["render"]["official_units"] == 660, "the official time is back"
    assert job["pass_result"]["run_aborted"] is False, "and the result line can be drawn"


@pytest.mark.parametrize(
    "typed_mark_s",
    [
        # The end rounded up to the next millisecond by the page.
        pytest.param(12.0004, id="rounded-up-to-the-millisecond"),
        # The proxy one frame (at 30 fps) longer than the raw.
        pytest.param(12.033, id="one-frame-past-the-end"),
    ],
)
def test_a_mark_a_hair_past_the_end_is_saved_as_the_end(harness, typed_mark_s):
    # Arrange: car 26's run in a 12 s video.
    job_id = man_job(harness)

    # Act: the reviewer marks the very last frame and the page rounds it past the end.
    response = save_review(harness, job_id, run_aborted=True, abort_mark_s=typed_mark_s)

    # Assert: saved, as the video's last moment (like every other mark).
    assert response.status_code == 200, response.text
    assert harness.job(job_id)["abort_mark_s"] == VIDEO_DURATION_S, (
        "an abort mark a hair past the end must be stored as the video's duration"
    )


def test_a_mark_clearly_past_the_end_is_refused(harness):
    # Arrange: car 26's run in a 12 s video.
    job_id = man_job(harness)

    # Act: a mark half a second past the end (a typing mistake).
    response = save_review(harness, job_id, run_aborted=True, abort_mark_s=12.5)

    # Assert: refused with the reason, and nothing stored.
    assert response.status_code == 422, "half a second past the end is a mistake"
    assert "abort_mark_s is past the end of the video" in response.text, "the error names it"
    assert harness.job(job_id)["abort_mark_s"] is None, "a refused save stores nothing"


# --- "Pronto" ---


def test_pronto_asks_for_the_mark_while_the_box_is_ticked(harness):
    # Arrange: car 26's run, ticked "Não concluiu" but not marked.
    job_id = man_job(harness)

    # Act: the reviewer presses "Pronto".
    response = save_review(
        harness, job_id, action="ready", cut_in_s=1.0, cut_out_s=9.0, run_aborted=True
    )

    # Assert: refused, naming the mark, so the page can highlight its field.
    assert response.status_code == 422, "the clip would have neither a time nor the text"
    error = response.json()["error"]
    assert error["code"] == "missing_review_fields", "the usual 'fields missing' refusal"
    assert error["details"]["missing"] == ["abort_mark_s"], "naming exactly the mark"


def test_pronto_works_once_the_mark_is_set(harness):
    # Arrange: car 26's run, ticked and marked.
    job_id = man_job(harness)

    # Act: "Pronto" with the cuts.
    response = save_review(
        harness, job_id, action="ready", cut_in_s=1.0, cut_out_s=9.0,
        run_aborted=True, abort_mark_s=ABORT_MARK_S,
    )  # fmt: skip

    # Assert: the job is ready to render.
    assert response.status_code == 200, response.text
    assert harness.job(job_id)["state"] == "ready", "an abandoned run renders like any other"


# --- Where the text goes, and what is not drawn ---


def test_with_a_clock_the_text_goes_in_the_clocks_place_and_the_clock_stops_at_the_mark(harness):
    # Arrange: car 26's run, largada marked at 1.5 s ("Mostrar cronômetro" is on by default).
    job_id = man_job(harness)

    # Act: the reviewer marks the abandonment at 4.25 s.
    edit_review(harness, job_id, largada_s=LARGADA_S, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Assert: the text in the clock's place; the clock stops on 2,7 s, not on 66,0.
    job = harness.job(job_id)
    abort = job["pass_abort"]
    assert abort["place"] == "clock", "a clip with a clock shows the text in its place"
    assert abort["render"] == {"mark_s": ABORT_MARK_S, "text": DEFAULT_TEXT}, (
        "a render draws the default text from the mark"
    )
    clock = job["pass_clock"]
    assert clock["run_aborted"] is True, "the clock knows the run was abandoned"
    assert clock["render"] == {
        "largada_s": LARGADA_S,
        "official_units": UNITS_AT_THE_ABORT,
        "decimals": 1,
        "unit": "s",
    }, "it stops on what it shows at the mark (2,7 s), not on the official 66,0"
    assert clock["official_units"] == 660, "the official time is still known, for reference"


def test_with_a_clock_no_result_line_is_drawn(harness):
    # Arrange: car 26's run (its result line would be "66 s · 4 cones → 86 s").
    job_id = man_job(harness)

    # Act: the reviewer marks it as abandoned.
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Assert: the line is still read, but marked as not drawn.
    result = harness.job(job_id)["pass_result"]
    assert result["text"] == "66 s · 4 cones → 86 s", "the table's line, for reference"
    assert result["run_aborted"] is True, "but an abandoned run draws no result line"


def test_with_the_clock_turned_off_the_text_goes_in_the_result_lines_place(harness):
    # Arrange: car 26's run with "Mostrar cronômetro" off.
    job_id = man_job(harness)

    # Act: the reviewer marks it as abandoned.
    edit_review(
        harness, job_id, largada_s=LARGADA_S, show_clock=False,
        run_aborted=True, abort_mark_s=ABORT_MARK_S,
    )  # fmt: skip

    # Assert: no clock in the clip, so the text goes where the result line would be.
    job = harness.job(job_id)
    assert job["pass_abort"]["place"] == "result_line", "no clock to take the place of"
    assert job["pass_clock"]["render"] is None, "and no clock is drawn"


def test_without_a_largada_the_text_goes_in_the_result_lines_place(harness):
    # Arrange: car 26's run, no largada marked.
    job_id = man_job(harness)

    # Act: the reviewer marks it as abandoned.
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Assert: a clock needs its largada; without it, the result line's place.
    assert harness.job(job_id)["pass_abort"]["place"] == "result_line", "no clock in this clip"


def test_without_a_clock_the_text_goes_in_the_result_lines_place(harness):
    # Arrange: car 14's Suspensão 1 attempt (a prova without a clock).
    job_id = st1_job(harness)

    # Act: the reviewer marks it as abandoned at 4.25 s.
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Assert: the result line's place, from the mark; the line itself not drawn.
    job = harness.job(job_id)
    abort = job["pass_abort"]
    assert abort["configured"] is True, "Suspensão 1 is configured, so it is offered"
    assert abort["place"] == "result_line", "the brief's default for a prova without a clock"
    assert abort["render"] == {"mark_s": ABORT_MARK_S, "text": DEFAULT_TEXT}, "from the mark"
    assert job["pass_result"]["run_aborted"] is True, "and no 'Passou · 1 cone' is drawn"


# --- Where it is never offered ---


def test_a_prova_not_in_the_configuration_does_not_offer_it(harness):
    # Arrange: Manobrabilidade configured; a new video.
    man_job(harness)
    job_id = new_video(harness)

    # Act: the reviewer saves it as an Enduro video (no results configured for Enduro).
    edit_review(harness, job_id, prova="Enduro", car_number=26, passagem=1)

    # Assert: nothing offered.
    abort = harness.job(job_id)["pass_abort"]
    assert abort["configured"] is False, "only a configured prova offers 'Não concluiu'"
    assert abort["text"] is None, "so it has no text"


def test_a_general_video_never_offers_it(harness):
    # Arrange: car 26's run, ticked and marked as abandoned.
    job_id = man_job(harness)
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Act: the reviewer ticks "Vídeo geral" and gives it a title.
    edit_review(harness, job_id, general_video=True, general_title="Entrevista")

    # Assert: a general video has no run, so no abort text either.
    abort = harness.job(job_id)["pass_abort"]
    assert abort["configured"] is False, "a general video never offers it"
    assert abort["render"] is None, "and never draws it"


def test_choosing_the_prova_on_a_new_video_offers_it_before_a_save(harness):
    # Arrange: Manobrabilidade configured; a new video with nothing typed.
    man_job(harness)
    job_id = new_video(harness)

    # Act: the form says Manobrabilidade, car 26, passagem 2 (nothing saved).
    response = harness.client.get(
        f"/jobs/{job_id}/pass-preview",
        params={"prova": "Manobrabilidade", "car_number": 26, "passagem": 2},
        auth=harness.reviewer_auth,
    )

    # Assert: the live blocks bring "Não concluiu" with its text.
    assert response.status_code == 200, response.text
    abort = response.json()["pass_abort"]
    assert abort["configured"] is True, "the page can offer the box at once"
    assert abort["text"] == DEFAULT_TEXT, "with the prova's text"


# --- Discard and restore keep it ---


def test_discard_and_restore_keep_the_fields(harness):
    # Arrange: an abandoned run made ready.
    job_id = man_job(harness)
    edit_review(
        harness, job_id, action="ready", cut_in_s=1.0, cut_out_s=9.0,
        run_aborted=True, abort_mark_s=ABORT_MARK_S,
    )  # fmt: skip

    # Act: the reviewer discards it by mistake, then restores it.
    discarded = save_review(harness, job_id, action="discard")
    restored = save_review(harness, job_id, action="restore")

    # Assert: both worked, and the box and the mark came back with the job.
    assert discarded.status_code == 200, discarded.text
    assert restored.status_code == 200, restored.text
    job = harness.job(job_id)
    assert (job["run_aborted"], job["abort_mark_s"]) == (True, ABORT_MARK_S), (
        "discard and restore must not lose 'Não concluiu'"
    )
