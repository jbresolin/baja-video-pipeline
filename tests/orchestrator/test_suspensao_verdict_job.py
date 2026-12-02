"""Suspensão's verdict line through the API: job, "Testar", hold, outdated flag (LIVESTACK-73).

What this module is for: the verdict line ("Passou · 1 cone") is built by
the same function as a time line, so everything that shows or compares
the result line must work for Suspensão without changes of its own. These
tests go through the orchestrator's API, with the fake results API
serving the real 2026 SU table (tests/orchestrator/suspensao_data.py).

What these tests prove:
* "Testar" on the Settings page answers ST1's line for a car and passagem,
  and says which word it did not know.
* The job page shows the line, and the render task carries it, to a
  worker that already draws result lines (no new render feature).
* "Esperar o resultado oficial" holds the render while the attempt's slot
  is still null, and the judges entering it releases the render.
* A delivered clip is flagged as out of date when the attempt is entered
  after delivery or corrected.

What they do not cover: the text for every kind of value
(test_suspensao_verdict_text.py), the configuration checks
(test_suspensao_verdict_config.py), and the worker, which draws the line
as text and is unchanged.
"""

from orchestrator.domain.pass_results_fetch import poll_due_tables
from orchestrator.testing.scenarios import claim_ok
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.result_hold_helpers import click_pronto, event_kinds, events_of_kind
from tests.orchestrator.suspensao_data import (
    RESULTADO_ID,
    set_attempt,
    set_up_suspensao,
    suspensao_job_in_review,
)
from tests.orchestrator.test_pass_results_render import FEATURES_0_7_0, deliver, enroll_master
from tests.orchestrator.test_render_inputs import edit_review


def click_testar(harness, prova_id: str, car_number: int, passagem: int) -> dict:
    """POST /admin/pass-results/test as the admin (the saved configuration); the answer."""
    response = harness.client.post(
        "/admin/pass-results/test",
        json={"prova_id": prova_id, "car_number": car_number, "passagem": passagem},
        auth=harness.admin_auth,
    )
    assert response.status_code == 200, response.text
    return response.json()


def judges_enter(harness, car: int, obstacle: int, attempt: int, value) -> None:
    """The judges enter (or correct) one attempt; the next fetch, 30 s later, sees it."""
    set_attempt(harness.results_api.tables[RESULTADO_ID], car, obstacle, attempt, value)
    harness.clock.advance(30)
    poll_due_tables(harness.context)


def ready_st1_job(harness, master, car: int, passagem: int) -> str:
    """A "Suspensão 1" job reviewed and made ready, its table fetched first."""
    job_id = suspensao_job_in_review(harness, obstacle=1, car=car, passagem=passagem, worker=master)
    poll_due_tables(harness.context)
    edit_review(harness, job_id, action="ready", cut_in_s=1.0, cut_out_s=5.0)
    return job_id


# --- "Testar" on the Settings page ---


def test_testar_answers_the_st1_line_from_the_real_table(harness):
    # Arrange: event 26SU with ST1–ST3 configured, the real table served.
    set_up_suspensao(harness)

    # Act: the admin tests ST1 for car 14's first attempt ("SIM (1 )").
    answer = click_testar(harness, "ST1", 14, 1)

    # Assert: the shared table was fetched and the line built from it.
    assert answer["resultado_id"] == RESULTADO_ID, "ST1 reads the shared 26SU_SUS table"
    assert answer["text"] == "Passou · 1 cone", "the line a render would burn in"
    assert answer["problem"] is None, "a line, so no problem"
    assert answer["clock_configured"] is False, "a verdict prova has no clock"


def test_testar_names_a_word_the_configuration_does_not_know(harness):
    # Arrange: event 26SU configured; car 11's first attempt written with a new word.
    set_up_suspensao(harness)
    set_attempt(harness.results_api.tables[RESULTADO_ID], 11, 1, 1, "TALVEZ (2 )")

    # Act: the admin tests ST1 for car 11's first attempt.
    answer = click_testar(harness, "ST1", 11, 1)

    # Assert: no line, the problem the page writes in pt-BR, and the word found.
    assert answer["text"] is None, "an unknown word is never burned in"
    assert answer["problem"] == "not_a_verdict", "the problem says it is not a configured word"
    assert "'TALVEZ'" in answer["problem_detail"], "the detail names the word that was found"


def test_testar_for_an_attempt_not_run_yet_says_no_result_yet(harness):
    # Arrange: event 26SU configured.
    set_up_suspensao(harness)

    # Act: the admin tests car 14's third attempt at obstacle 1 (a null slot).
    answer = click_testar(harness, "ST1", 14, 3)

    # Assert: "no result yet", as for a time not entered.
    assert answer["text"] is None, "nothing to burn in"
    assert answer["problem"] == "no_result_yet", "a null slot is no result yet"


# --- The job page and the render task ---


def test_the_job_page_and_the_render_task_carry_the_verdict_line(harness):
    # Arrange: event 26SU configured; a master on an installer that draws result lines.
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)

    # Act: a "Suspensão 2" job of car 14's second attempt ("NÃO (0 )") is
    # reviewed and made ready, and the master claims its render.
    job_id = suspensao_job_in_review(harness, obstacle=2, car=14, passagem=2, worker=master)
    poll_due_tables(harness.context)
    edit_review(harness, job_id, action="ready", cut_in_s=1.0, cut_out_s=5.0)
    _lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the job page and the task say the same line; nothing new is needed to draw it.
    result = harness.job(job_id)["pass_result"]
    assert (result["configured"], result["show"]) == (True, True), "shown by default"
    assert result["text"] == "Não passou", "not passed, no cone: the word alone"
    assert task["pass_result_text"] == "Não passou", "the worker gets the same text"
    expected_features = ["pass_result", "clock_top_right"]
    assert task["required_render_features"] == expected_features, "no new render feature"


# --- "Esperar o resultado oficial" (design §38) ---


def test_the_render_waits_while_the_attempt_is_still_empty(harness):
    # Arrange: car 14's third attempt at obstacle 1 is still null.
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = suspensao_job_in_review(harness, obstacle=1, car=14, passagem=3, worker=master)
    poll_due_tables(harness.context)

    # Act: "Pronto" with "Esperar o resultado oficial" ticked.
    click_pronto(harness, job_id)

    # Assert: held, waiting for the result line.
    job = harness.job(job_id)
    assert job["result_hold_until"] is not None, "the render must wait for the attempt"
    [started] = events_of_kind(harness, job_id, "result_hold_started")
    assert started["details"]["waits_for"] == ["result"], "it waits for the result line only"


def test_the_judges_entering_the_attempt_releases_the_render(harness):
    # Arrange: a render held for car 14's third attempt at obstacle 1.
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = suspensao_job_in_review(harness, obstacle=1, car=14, passagem=3, worker=master)
    poll_due_tables(harness.context)
    click_pronto(harness, job_id)

    # Act: the judges enter "SIM (2 )"; the next fetch sees it.
    judges_enter(harness, car=14, obstacle=1, attempt=3, value="SIM (2 )")

    # Assert: the hold is over and the line is the one entered.
    job = harness.job(job_id)
    assert job["result_hold_until"] is None, "the result arriving must release the render"
    assert "result_hold_released_result_arrived" in event_kinds(harness, job_id), "and say why"
    assert job["pass_result"]["text"] == "Passou · 2 cones", "the clip gets the new line"


def test_an_attempt_already_entered_is_not_waited_for(harness):
    # Arrange: car 14's first attempt at obstacle 1 is already "SIM (1 )".
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = suspensao_job_in_review(harness, obstacle=1, car=14, passagem=1, worker=master)
    poll_due_tables(harness.context)

    # Act: "Pronto" with the box ticked.
    click_pronto(harness, job_id)

    # Assert: no hold: waiting could not change the clip.
    assert harness.job(job_id)["result_hold_until"] is None, "the result is in: no hold"


# --- The clip on air no longer matches (design §25) ---


def test_an_attempt_entered_after_delivery_flags_the_clip(harness):
    # Arrange: car 14's third attempt at obstacle 1 is null; its clip goes out without a line.
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_st1_job(harness, master, car=14, passagem=3)
    deliver(harness, master, studio, job_id)
    assert harness.job(job_id)["clip_inputs"]["changed"] == [], "a fresh clip matches"

    # Act: the judges enter "NÃO (1 )" for that attempt.
    judges_enter(harness, car=14, obstacle=1, attempt=3, value="NÃO (1 )")

    # Assert: the clip is flagged because of the result line only, with the new line.
    clip_inputs = harness.job(job_id)["clip_inputs"]
    assert clip_inputs["changed"] == ["pass_result"], "a published attempt must flag the clip"
    assert clip_inputs["clip"]["pass_result_text"] is None, "the clip had no line"
    assert clip_inputs["now"]["pass_result_text"] == "Não passou · 1 cone", "what it would show"


def test_a_corrected_attempt_flags_the_clip(harness):
    # Arrange: car 14's first attempt at obstacle 1 delivered as "Passou · 1 cone".
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_st1_job(harness, master, car=14, passagem=1)
    deliver(harness, master, studio, job_id)
    clip_text = harness.job(job_id)["clip_inputs"]["clip"]["pass_result_text"]
    assert clip_text == "Passou · 1 cone", "the clip shows the first value"

    # Act: the judges correct it to "NÃO (1 )".
    judges_enter(harness, car=14, obstacle=1, attempt=1, value="NÃO (1 )")

    # Assert: flagged, with the corrected line.
    clip_inputs = harness.job(job_id)["clip_inputs"]
    assert clip_inputs["changed"] == ["pass_result"], "a corrected attempt must flag the clip"
    assert clip_inputs["now"]["pass_result_text"] == "Não passou · 1 cone", "the corrected line"


def test_the_same_word_written_differently_does_not_flag_the_clip(harness):
    # Arrange: car 14's first attempt at obstacle 1 delivered as "Passou · 1 cone".
    set_up_suspensao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_st1_job(harness, master, car=14, passagem=1)
    deliver(harness, master, studio, job_id)

    # Act: the value is rewritten "sim (1)": the same result, written differently.
    judges_enter(harness, car=14, obstacle=1, attempt=1, value="sim (1)")

    # Assert: the line would look the same, so the clip is not out of date.
    assert harness.job(job_id)["clip_inputs"]["changed"] == [], "the same line is no change"
