"""Tração's time-or-distance line through the API: job, Testar, hold, outdated (LIVESTACK-89).

What this module is for: with `or` in a prova's configuration the result
line comes from whichever column has a value for the run. It is built by
the same function as every other result line, so everything that shows
or compares the line must work for Tração without changes of its own.
These tests go through the orchestrator's API, with the fake results API
serving the Tração table (tests/orchestrator/tracao_data.py: car 2
stopped at 15,81 m on its first run and finished its second in 23,03 s;
car 9 stopped twice; car 11 has not run).

What these tests prove:
* "Testar" on the Settings page answers the line for a finished run and
  for an unfinished one, and names the column the value came from; for a
  prova without `or` it names none.
* The job page shows the line and the render task carries it, to a worker
  that already draws result lines (no new render feature, no worker change).
* "Esperar o resultado oficial" holds the render while neither column has
  a value, and releases it when either one arrives.
* A delivered clip is flagged as out of date when the run's value appears
  later, in either column, and when it moves from one column to the other.
* A configuration with `or` is saved, and one with a bad `or` is refused
  with 422 and the place of the problem.

What they do not cover: the text for every kind of value
(test_result_alternatives_text.py), the configuration checks one by one
(test_result_alternatives_config.py), and the worker, which draws the
line as text and is unchanged.
"""

from orchestrator.testing.scenarios import claim_ok
from shared.models import TaskKind, WorkerRole
from tests.orchestrator.result_hold_helpers import click_pronto, event_kinds, events_of_kind
from tests.orchestrator.test_pass_results_render import FEATURES_0_7_0, deliver, enroll_master
from tests.orchestrator.test_render_inputs import edit_review
from tests.orchestrator.tracao_data import (
    RESULTADO_ID,
    as_text,
    judges_enter,
    set_run,
    set_up_tracao,
    tracao_config_with,
    tracao_job_in_review,
)


def click_testar(harness, car_number: int, passagem: int, config_text: str | None = None) -> dict:
    """POST /admin/pass-results/test for Tração as the admin; the answer.

    Without `config_text` the saved configuration is tested.
    """
    body = {"prova_id": "TRA", "car_number": car_number, "passagem": passagem}
    if config_text is not None:
        body["config_text"] = config_text
    response = harness.client.post("/admin/pass-results/test", json=body, auth=harness.admin_auth)
    assert response.status_code == 200, response.text
    return response.json()


def ready_tracao_job(harness, master, car: int, passagem: int) -> str:
    """A "Tração" job reviewed and made ready (its table fetched first)."""
    job_id = tracao_job_in_review(harness, car, passagem, worker=master)
    edit_review(harness, job_id, action="ready", cut_in_s=1.0, cut_out_s=5.0)
    return job_id


# --- "Testar" on the Settings page ---


def test_testar_for_a_finished_run_answers_the_time_and_names_its_column(harness):
    # Arrange: event 26SU with Tração configured (Tempo, or else Distância).
    set_up_tracao(harness)

    # Act: the admin tests car 2's second run, which the car finished.
    answer = click_testar(harness, 2, 2)

    # Assert: the time, and that it came from "Tempo".
    assert answer["resultado_id"] == RESULTADO_ID, "Tração reads the 26SU_TRA table"
    assert answer["text"] == "23,03 s", "the line a render would burn in"
    assert answer["result_column"] == "Tempo", "the column the value came from"
    assert answer["problem"] is None, "a line, so no problem"


def test_testar_for_an_unfinished_run_answers_the_distance_and_names_its_column(harness):
    # Arrange: event 26SU with Tração configured.
    set_up_tracao(harness)

    # Act: the admin tests car 2's first run, where the car stopped on the way.
    answer = click_testar(harness, 2, 1)

    # Assert: the distance, and that it came from the alternative "Distância".
    assert answer["text"] == "15,81 m", "the distance, with the alternative's unit"
    assert answer["result_column"] == "Distância", "the alternative is named"


def test_testar_for_a_run_with_neither_value_says_no_result_yet(harness):
    # Arrange: event 26SU with Tração configured; car 11 has not run.
    set_up_tracao(harness)

    # Act: the admin tests car 11's first run.
    answer = click_testar(harness, 11, 1)

    # Assert: no line, "no result yet", and no column to name.
    assert answer["text"] is None, "nothing to burn in"
    assert answer["problem"] == "no_result_yet", "neither column has a value"
    assert answer["result_column"] is None, "no column gave a value"


def test_testar_names_no_column_for_a_prova_without_alternatives(harness):
    # Arrange: Tração saved, and the form's unsaved text has "Tempo" alone.
    set_up_tracao(harness)
    one_column = as_text(tracao_config_with(**{"or": None}))

    # Act: the admin tests car 2's second run with that text.
    answer = click_testar(harness, 2, 2, config_text=one_column)

    # Assert: the line as always; with one column there is nothing to tell apart.
    assert answer["text"] == "23,03 s", "the time is read as before"
    assert answer["result_column"] is None, "one column: no need to name it"


def test_testar_reports_a_time_that_is_not_a_number_instead_of_the_distance(harness):
    # Arrange: car 2's first run has a distance, and a word typed in "Tempo".
    set_up_tracao(harness)
    set_run(harness.results_api.tables[RESULTADO_ID], 2, "Tempo", 1, "DNF")

    # Act: the admin tests that run.
    answer = click_testar(harness, 2, 1)

    # Assert: the problem is reported; the distance does not cover for it.
    assert answer["text"] is None, "a value that cannot be read is never papered over"
    assert answer["problem"] == "not_a_number", "the time is there but is not a number"
    assert "'DNF'" in answer["problem_detail"], "the detail quotes what was found"


def test_testar_shows_both_columns_of_the_cars_row(harness):
    # Arrange: event 26SU with Tração configured.
    set_up_tracao(harness)

    # Act: the admin tests car 2's first run.
    answer = click_testar(harness, 2, 1)

    # Assert: the car's row lists both columns as the API sent them, so the
    # admin sees why the distance was used.
    [row] = answer["cells"]
    raw_by_column = {cell["column"]: cell["raw"] for cell in row}
    assert raw_by_column["Tempo"] == [None, 23.03], "the empty time of the first run is visible"
    assert raw_by_column["Distância"] == [15.81, None], "and so is its distance"


# --- Saving the configuration ---


def test_a_bad_or_block_is_refused_on_save_with_its_place(harness):
    # Arrange: Tração saved; a new text whose alternative repeats the main column.
    set_up_tracao(harness)
    repeated = as_text(tracao_config_with(**{"or": [{"column": "Tempo"}]}))

    # Act: the admin saves it.
    response = harness.client.put(
        "/admin/pass-results/config", json={"config_text": repeated}, auth=harness.admin_auth
    )

    # Assert: refused with the place and the code, and the saved one stays in force.
    assert response.status_code == 422, "a bad configuration is never stored"
    details = response.json()["error"]["details"]
    assert details["path"] == "provas.TRA.result.or[0].column", "the place of the problem"
    assert details["problem"] == "same_column", "the code the page writes in pt-BR"
    assert click_testar(harness, 2, 1)["text"] == "15,81 m", "the old configuration still works"


# --- The job page and the render task ---


def test_the_job_page_and_the_render_task_carry_the_distance(harness):
    # Arrange: Tração configured; a master on an installer that draws result lines.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)

    # Act: a job of car 9's second run (stopped at 22,6 m) is made ready and claimed.
    job_id = ready_tracao_job(harness, master, car=9, passagem=2)
    _lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the job page and the task say the same line; nothing new is needed to draw it.
    result = harness.job(job_id)["pass_result"]
    assert (result["configured"], result["show"]) == (True, True), "shown by default"
    assert result["text"] == "22,60 m", "the distance, from the alternative column"
    assert task["pass_result_text"] == "22,60 m", "the worker gets the same text"
    expected_features = ["pass_result", "clock_top_right"]
    assert task["required_render_features"] == expected_features, "no new render feature"


def test_the_job_page_and_the_render_task_carry_the_time(harness):
    # Arrange: Tração configured; a master on an installer that draws result lines.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)

    # Act: a job of car 2's second run (finished in 23,03 s) is made ready and claimed.
    job_id = ready_tracao_job(harness, master, car=2, passagem=2)
    _lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: the time, from the main column.
    assert harness.job(job_id)["pass_result"]["text"] == "23,03 s", "the time on the job page"
    assert task["pass_result_text"] == "23,03 s", "and in the render task"


def test_the_job_page_says_no_result_yet_when_neither_column_has_a_value(harness):
    # Arrange: Tração configured; car 11 has not run.
    set_up_tracao(harness)

    # Act: a job of car 11's first run waits in review.
    job_id = tracao_job_in_review(harness, car=11, passagem=1)

    # Assert: configured, shown, and waiting for a result.
    result = harness.job(job_id)["pass_result"]
    assert result["text"] is None, "no line yet"
    assert result["problem"] == "no_result_yet", "the reason the page writes in pt-BR"


# --- "Esperar o resultado oficial" (design §38) ---


def test_the_render_waits_while_neither_column_has_a_value(harness):
    # Arrange: car 11's first run is empty in both columns.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = tracao_job_in_review(harness, car=11, passagem=1, worker=master)

    # Act: "Pronto" with "Esperar o resultado oficial" ticked.
    click_pronto(harness, job_id)

    # Assert: held, waiting for the result line.
    job = harness.job(job_id)
    assert job["result_hold_until"] is not None, "the render must wait for the run's result"
    [started] = events_of_kind(harness, job_id, "result_hold_started")
    assert started["details"]["waits_for"] == ["result"], "it waits for the result line only"


def test_a_distance_arriving_releases_the_render(harness):
    # Arrange: a render held for car 11's first run.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = tracao_job_in_review(harness, car=11, passagem=1, worker=master)
    click_pronto(harness, job_id)

    # Act: the car stopped on the way: the judges enter a distance (the alternative column).
    judges_enter(harness, car=11, column="Distância", passagem=1, value=12.4)

    # Assert: the hold is over, though the main column is still empty.
    job = harness.job(job_id)
    assert job["result_hold_until"] is None, "a value in the alternative column is the result"
    assert "result_hold_released_result_arrived" in event_kinds(harness, job_id), "and say why"
    assert job["pass_result"]["text"] == "12,40 m", "the clip gets the distance"


def test_a_time_arriving_releases_the_render(harness):
    # Arrange: a render held for car 11's first run.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = tracao_job_in_review(harness, car=11, passagem=1, worker=master)
    click_pronto(harness, job_id)

    # Act: the car finished: the judges enter a time (the main column).
    judges_enter(harness, car=11, column="Tempo", passagem=1, value=25.7)

    # Assert: the hold is over and the line is the time.
    job = harness.job(job_id)
    assert job["result_hold_until"] is None, "the result arriving must release the render"
    assert job["pass_result"]["text"] == "25,70 s", "the clip gets the time"


def test_a_run_that_already_has_its_distance_is_not_waited_for(harness):
    # Arrange: car 2's first run already has its distance; its time is empty.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    job_id = tracao_job_in_review(harness, car=2, passagem=1, worker=master)

    # Act: "Pronto" with the box ticked.
    click_pronto(harness, job_id)

    # Assert: no hold: the empty "Tempo" is not something still to come.
    assert harness.job(job_id)["result_hold_until"] is None, "the result is in: no hold"


# --- The clip on air no longer matches (design §25) ---


def test_a_distance_entered_after_delivery_flags_the_clip(harness):
    # Arrange: car 11's first run is empty; its clip goes out without a line.
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_tracao_job(harness, master, car=11, passagem=1)
    deliver(harness, master, studio, job_id)
    assert harness.job(job_id)["clip_inputs"]["changed"] == [], "a fresh clip matches"

    # Act: the judges enter a distance for that run.
    judges_enter(harness, car=11, column="Distância", passagem=1, value=12.4)

    # Assert: flagged because of the result line only, with the line it would show now.
    clip_inputs = harness.job(job_id)["clip_inputs"]
    assert clip_inputs["changed"] == ["pass_result"], "a published result must flag the clip"
    assert clip_inputs["clip"]["pass_result_text"] is None, "the clip had no line"
    assert clip_inputs["now"]["pass_result_text"] == "12,40 m", "what it would show now"


def test_a_value_appearing_in_the_other_column_flags_the_clip(harness):
    # Arrange: car 2's first run delivered as "15,81 m" (a distance, no time).
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_tracao_job(harness, master, car=2, passagem=1)
    deliver(harness, master, studio, job_id)
    clip_text = harness.job(job_id)["clip_inputs"]["clip"]["pass_result_text"]
    assert clip_text == "15,81 m", "the clip shows the distance"

    # Act: the judges correct the run: the car did finish, in 24,5 s. The
    # time goes into "Tempo"; the distance is still in its column.
    judges_enter(harness, car=2, column="Tempo", passagem=1, value=24.5)

    # Assert: the main column now has a value, so the line is the time and the clip is out of date.
    clip_inputs = harness.job(job_id)["clip_inputs"]
    assert clip_inputs["changed"] == ["pass_result"], "the result moved to the other column"
    assert clip_inputs["now"]["pass_result_text"] == "24,50 s", "the line it would show now"


def test_a_time_removed_leaves_the_distance_and_flags_the_clip(harness):
    # Arrange: car 2's second run delivered as "23,03 s"; a distance is also in the table.
    set_up_tracao(harness)
    set_run(harness.results_api.tables[RESULTADO_ID], 2, "Distância", 2, 30.0)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_tracao_job(harness, master, car=2, passagem=2)
    deliver(harness, master, studio, job_id)

    # Act: the judges take the time back (the run did not count as finished).
    judges_enter(harness, car=2, column="Tempo", passagem=2, value=None)

    # Assert: the line is now the distance, so the clip is out of date.
    clip_inputs = harness.job(job_id)["clip_inputs"]
    assert clip_inputs["changed"] == ["pass_result"], "the result moved to the other column"
    assert clip_inputs["now"]["pass_result_text"] == "30,00 m", "the line it would show now"


def test_an_unchanged_result_does_not_flag_the_clip_on_the_next_fetch(harness):
    # Arrange: car 2's first run delivered as "15,81 m".
    set_up_tracao(harness)
    master = enroll_master(harness, FEATURES_0_7_0)
    studio = harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")
    job_id = ready_tracao_job(harness, master, car=2, passagem=1)
    deliver(harness, master, studio, job_id)

    # Act: another car's run is entered; car 2's row is as it was.
    judges_enter(harness, car=11, column="Distância", passagem=1, value=12.4)

    # Assert: the same line, so the clip still matches.
    assert harness.job(job_id)["clip_inputs"]["changed"] == [], "the same line is no change"
