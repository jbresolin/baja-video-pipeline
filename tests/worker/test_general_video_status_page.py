"""What the worker's status page says while it renders a general video (LIVESTACK-74).

Background for a beginner: the status page on 127.0.0.1:8700 says what the
PC is doing now, e.g. "Renderizando o clipe — Enduro, carro 42". A general
video (an interview, several cars on the track) has no car, so the page
names it by its title instead.

What these tests prove: the running task carries the title from the
process task to the page, and the sentence names it.
What they do not cover: the rest of the page (test_status_page_details.py).
"""

from shared.models import DeliveryPlan, DeliveryRoute, ProcessTask
from worker.stages import task_status_details
from worker.status_page import describe_task


def interview_task() -> ProcessTask:
    """The process task of an interview of no prova (what the orchestrator sends)."""
    return ProcessTask(
        job_id="job-interview",
        raw_sha256="c" * 64,
        has_audio=True,
        low_res=False,
        cut_in_s=1.0,
        cut_out_s=20.0,
        prova=None,
        car_number=None,
        team_name=None,
        passagem=None,
        show_pass=True,
        clip_relative_path="geral/20261201-1405-entrevista.mp4",
        outbox_upload_url="http://100.70.0.10:8080/jobs/job-interview/clip",
        delivery=DeliveryPlan(mode=DeliveryRoute.OUTBOX),
        general_video=True,
        general_title="Entrevista · Diretor de prova",
    )


def test_the_running_task_carries_the_title():
    # Arrange: the interview's process task.
    task = interview_task()

    # Act: what the stage writes on the status board.
    details = task_status_details(task)

    # Assert: no prova and no car, but the title.
    assert details == {
        "job_id": "job-interview",
        "prova": None,
        "car_number": None,
        "general_title": "Entrevista · Diretor de prova",
    }, "the board must get the title of a general video"


def test_the_page_names_a_general_video_by_its_title():
    # Arrange: the task as the local API lists it.
    task = {"kind": "process", "job_id": "job-interview", **task_status_details(interview_task())}

    # Act: the page's sentence.
    sentence = describe_task(task)

    # Assert: the title, in quotes, instead of a car.
    assert sentence.endswith("— “Entrevista · Diretor de prova”"), (
        f"the page must name the video by its title, got {sentence!r}"
    )
    assert "carro" not in sentence, "a general video has no car"
