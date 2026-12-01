"""Rendering a general video: the task, the render feature, results never apply (LIVESTACK-74).

What this module is for: once a general video is ready, a worker renders
it like any video, but the process task carries the title, the second
line and "Sem tarja" instead of a car, a team and a passagem. A worker
older than 0.9.0 reads car and passagem as required, so the task needs the
new render feature "general_video", and such a render waits for a 0.9.0 PC.

What these tests prove:
* the process task carries the general fields, no car and no passagem,
  and lists "general_video" among the features it needs;
* a worker that did not declare that feature is not offered the render
  (nor may it claim it), and the job says which version it waits for;
* the official results and the clock never apply to a general video, even
  for a prova configured with both: nothing is looked up, nothing burned
  in, "Pronto" never holds the render waiting for a result, and the prova's
  table is not fetched because of it;
* the WhatsApp bot's messages to the sender read the same as for any
  video (none of them names a car).

What they deliberately do not cover: the clip's name
(test_general_video_clip_path.py) and how the worker draws the lower third
(tests/worker/test_overlay_general_video.py).
"""

from orchestrator.background.sweepers import expire_leases_once
from orchestrator.domain import bot_messages
from orchestrator.domain.render_features import NO_HOLDER_CAN_RENDER_GENERAL_VIDEO
from orchestrator.repositories import pass_results as pass_results_repo
from orchestrator.testing.scenarios import (
    ask_next,
    claim,
    hold_raw,
    job_id_for_message,
    make_proxy,
    review_to_ready,
    send_video,
)
from shared.models import TaskKind
from tests.orchestrator.general_video_data import (
    FEATURES_0_8_0,
    FEATURES_0_9_0,
    INTERVIEW_SECOND_LINE,
    INTERVIEW_TITLE,
    edit_review_ok,
    enroll_master,
    enroll_studio,
    job_in_review,
    make_general_ready,
    render_and_push,
)
from tests.orchestrator.pass_results_data import set_up_manobrabilidade

# The volunteer's number in orchestrator.testing.scenarios.send_video.
VOLUNTEER_PHONE = "5511999999999"


def test_the_process_task_carries_the_title_and_no_car(harness):
    # Arrange: a 0.9.0 master holds an interview made ready with a title,
    # a second line and the Enduro prova.
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = job_in_review(harness, master)
    make_general_ready(
        harness, job_id, title=INTERVIEW_TITLE, second_line=INTERVIEW_SECOND_LINE, prova="Enduro"
    )

    # Act: the master asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: the general fields travel, the car's do not.
    assert task is not None and task["job_id"] == job_id, "the render must be offered"
    assert task["general_video"] is True, "the task must say it is a general video"
    assert task["general_title"] == INTERVIEW_TITLE, "the title goes in the big pill"
    assert task["general_second_line"] == INTERVIEW_SECOND_LINE, "the second line, small pill"
    assert task["no_lower_third"] is False, "a lower third is drawn"
    assert task["prova"] == "Enduro", "the prova travels for the small pill's fallback"
    assert (task["car_number"], task["passagem"], task["team_name"]) == (None, None, None), (
        "a general video has no car, passagem or team"
    )
    assert task["required_render_features"] == ["general_video"], "only 0.9.0 may render it"


def test_sem_tarja_travels_with_the_task(harness):
    # Arrange: a clip that goes out with no lower third and no title.
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title=None, no_lower_third=True)

    # Act: the master asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: "Sem tarja" is on, and there is no title to draw anyway.
    assert task["no_lower_third"] is True, "the task must say: no lower third"
    assert task["general_title"] is None, "no title was typed"
    assert task["prova"] is None, "no prova was chosen"


def test_a_worker_before_0_9_0_is_not_offered_a_general_video(harness):
    # Arrange: the master still runs 0.8.0 and holds a general video that is ready.
    master = enroll_master(harness, FEATURES_0_8_0)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id)

    # Act: it asks for work, then tries to claim the render anyway.
    offered = ask_next(harness, master, [TaskKind.PROCESS])
    refused = claim(harness, master, job_id, TaskKind.PROCESS)

    # Assert: no offer, no claim, and the job says what it waits for.
    assert offered is None, "a 0.8.0 worker must not be offered a general video"
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "not_claimable", "the claim must be refused"
    expire_leases_once(harness.context)  # the sweeper writes the waiting reason
    assert harness.job(job_id)["waiting_reason"] == NO_HOLDER_CAN_RENDER_GENERAL_VIDEO, (
        "the job must say it waits for a 0.9.0 PC"
    )


def test_the_same_pc_updated_to_0_9_0_gets_the_render(harness):
    # Arrange: the general video waits for a 0.9.0 PC, as above.
    master = enroll_master(harness, FEATURES_0_8_0)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id)
    expire_leases_once(harness.context)

    # Act: the PC is updated; its next beat declares the new feature.
    harness.heartbeat(master, render_features=FEATURES_0_9_0, held_job_ids=[job_id])
    task = ask_next(harness, master, [TaskKind.PROCESS])
    expire_leases_once(harness.context)

    # Assert: offered now, and the waiting sentence is gone.
    assert task is not None and task["job_id"] == job_id, "a 0.9.0 PC must get the render"
    assert harness.job(job_id)["waiting_reason"] is None, "nothing to wait for any more"


def test_a_cars_video_still_goes_to_any_worker(harness):
    # Arrange: a 0.8.0 master and an ordinary car video, ready.
    master = enroll_master(harness, FEATURES_0_8_0)
    job_id = job_in_review(harness, master)
    review_to_ready(harness, job_id, car_number=42, passagem=1)

    # Act: it asks for work.
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: offered as before; nothing general about it.
    assert task["job_id"] == job_id, "a car's video needs nothing new"
    assert task["general_video"] is False, "a car's video is not general"
    assert "general_video" not in task["required_render_features"], "no new feature needed"


def test_results_and_the_clock_never_apply_to_a_general_video(harness):
    # Arrange: Manobrabilidade has a result line and a clock configured, and
    # its table is served. A general video of the prova, with a largada
    # marked by mistake and both toggles on.
    set_up_manobrabilidade(harness)
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = job_in_review(harness, master)
    edit_review_ok(
        harness,
        job_id,
        prova="Manobrabilidade",
        largada_s=2.0,
        show_pass_result=True,
        show_clock=True,
    )

    # Act: "Pronto" as a general video, with "Esperar o resultado oficial" ticked.
    ready = edit_review_ok(
        harness,
        job_id,
        "ready",
        general_video=True,
        general_title="Manobrabilidade vista da torre",
        cut_in_s=1.0,
        cut_out_s=5.0,
        wait_for_result=True,
    )
    task = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: no result, no clock, no hold, nothing in the task.
    assert ready["pass_result"]["configured"] is False, "no result line for a general video"
    assert ready["pass_clock"]["configured"] is False, "no clock for a general video"
    assert ready["pass_speed"]["configured"] is False, "no speed for a general video"
    assert ready["result_hold_until"] is None, "the render must never wait for a result"
    assert task is not None, "the render must be offered at once"
    assert (task["pass_result_text"], task["pass_clock"], task["pass_speed"]) == (
        None,
        None,
        None,
    ), "nothing from the results goes into the clip"


def test_a_general_video_does_not_make_its_provas_table_fetched(harness):
    # Arrange: the only Manobrabilidade job is a general video, ready.
    set_up_manobrabilidade(harness)
    master = enroll_master(harness, FEATURES_0_9_0)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, prova="Manobrabilidade")

    # Act: which provas the background fetcher would fetch for.
    with harness.context.database.transaction() as connection:
        provas = pass_results_repo.prova_names_with_jobs_needing_results(connection)

    # Assert: none: no lookups for a general video.
    assert "Manobrabilidade" not in provas, "a general video must not cause any fetch"


def test_the_bot_says_nothing_about_a_car_for_a_general_video(harness):
    # Arrange: a filmmaker sends an interview; the master and studio are online.
    master = enroll_master(harness, FEATURES_0_9_0)
    studio = enroll_studio(harness)
    response, payload = send_video(harness, b"entrevista-diretor-de-prova" * 50)
    assert response.status_code == 202, response.text
    job_id = job_id_for_message(harness, payload["data"]["key"]["id"])
    hold_raw(harness, master, job_id)
    make_proxy(harness, master, job_id)

    # Act: it is reviewed as a general video, rendered and delivered.
    make_general_ready(harness, job_id, title=INTERVIEW_TITLE)
    render_and_push(harness, master, studio, job_id)

    # Assert: the sender got the usual ✅ and no text at all, as for any good
    # video (none of the bot's texts names a car, a team or a passagem).
    assert harness.job(job_id)["state"] == "done", "the clip must be delivered"
    assert harness.evolution.reactions_on(payload["data"]["key"]["id"]) == ["✅"], "a ✅"
    assert harness.evolution.texts_to(VOLUNTEER_PHONE) == [], "no text for a good video"
    for text in bot_messages.ALL_REPLIES:
        assert "carro" not in text and "passagem" not in text, f"{text!r} must not name a car"
