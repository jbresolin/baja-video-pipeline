"""The review rules of a general video (LIVESTACK-74, "Vídeo geral").

What this module is for: some videos are about no one car (an interview
with a staff member, several cars on the track). The job page's "Vídeo
geral" box turns a job into one of these; this is what the orchestrator
does with the fields the page sends (PATCH /jobs/{id}/review).

What these tests prove:
* ticking the box stores car number and passagem as empty (null), also
  ones typed before the box was ticked, and the team with them;
* "Pronto" then needs the title and the cuts, and no car, passagem or
  prova; with "Sem tarja" not even the title;
* a prova is optional, but one that is chosen must be in the provas list;
* blank texts are stored as nothing, and a title longer than 60
  characters is refused;
* unticking the box makes it a car's video again, with the usual required
  fields;
* the job and the review queue say it is a general video, with its title.

What they deliberately do not cover: the render (test_general_video_render.py),
the clip's name (test_general_video_clip_path.py) and the "out of date"
flags (test_general_video_render_inputs.py).
"""

import pytest

from orchestrator.testing.scenarios import ensure_prova, receive_job
from tests.orchestrator.general_video_data import (
    INTERVIEW_SECOND_LINE,
    INTERVIEW_TITLE,
    edit_review,
    edit_review_ok,
    enroll_master,
    job_in_review,
    make_general_ready,
)


def test_ticking_video_geral_clears_the_car_and_passagem_typed_before(harness):
    # Arrange: a reviewer first took the interview for car 42's video and saved that.
    harness.add_team(42, "Equipe Baja Exemplo", short_name="Baja Exemplo")
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)
    edit_review_ok(harness, job_id, car_number=42, passagem=2)

    # Act: they tick "Vídeo geral" and type a title; the car fields still
    # have 42 and 2 in them, so the page sends those too.
    saved = edit_review_ok(
        harness,
        job_id,
        general_video=True,
        general_title=INTERVIEW_TITLE,
        car_number=42,
        passagem=2,
    )

    # Assert: no car, no passagem, no team: a general video is about no one car.
    assert saved["general_video"] is True, "the box must be stored ticked"
    assert saved["general_title"] == INTERVIEW_TITLE, "the title must be stored"
    assert saved["car_number"] is None, "the car typed before must be cleared"
    assert saved["passagem"] is None, "the passagem typed before must be cleared"
    assert saved["team_name"] is None, "a general video has no team"
    assert saved["clip_team_name"] is None, "the overlay preview must show no team"


@pytest.mark.parametrize(
    ("fields", "expected_missing"),
    [
        # Only the box: the title is the one thing "Pronto" asks for.
        ({}, ["general_title"]),
        # A blank title is no title (the page sends "" for an empty field).
        ({"general_title": "   "}, ["general_title"]),
        # "Sem tarja": no lower third at all, so no title is needed.
        ({"no_lower_third": True}, []),
        # The title is enough; car, passagem and prova are not asked for.
        ({"general_title": INTERVIEW_TITLE}, []),
    ],
    ids=["nothing-typed", "blank-title", "sem-tarja", "title"],
)
def test_pronto_on_a_general_video_needs_only_the_title(harness, fields, expected_missing):
    # Arrange: a video waiting for review; no prova, car or passagem anywhere.
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)

    # Act: "Pronto" with the box ticked and `fields`.
    response = edit_review(harness, job_id, "ready", general_video=True, **fields)

    # Assert: either ready, or refused naming exactly what is missing.
    if expected_missing:
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["code"] == "missing_review_fields", "a missing title is a missing field"
        assert error["details"]["missing"] == expected_missing, "only the title is missing"
    else:
        assert response.status_code == 200, response.text
        job = response.json()
        assert job["state"] == "ready", "the general video must become ready"
        # The cuts default to the whole video, as for any video (design §26).
        assert (job["cut_in_s"], job["cut_out_s"]) == (0.0, 12.0), "whole video by default"


def test_a_general_video_may_have_a_prova_but_it_must_be_one_from_the_list(harness):
    # Arrange: two videos of on-track action during the Enduro.
    master = enroll_master(harness)
    known = job_in_review(harness, master)
    unknown = job_in_review(harness, master)
    ensure_prova(harness, "Enduro")

    # Act: one gets the listed "Enduro", the other a prova nobody added.
    with_enduro = edit_review(
        harness, known, "ready", general_video=True, general_title="Largada", prova="Enduro"
    )
    with_typo = edit_review(
        harness, unknown, "ready", general_video=True, general_title="Largada", prova="Endurro"
    )

    # Assert: the listed prova is kept; the unknown one is refused as for any video.
    assert with_enduro.status_code == 200, with_enduro.text
    assert with_enduro.json()["prova"] == "Enduro", "the chosen prova must be kept"
    assert with_typo.status_code == 422, with_typo.text
    assert with_typo.json()["error"]["code"] == "unknown_prova", "a prova must be from the list"


def test_the_second_line_is_kept_and_a_blank_one_is_stored_as_nothing(harness):
    # Arrange: a general video with a title.
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)

    # Act: the reviewer types a second line, then empties it again.
    typed = edit_review_ok(
        harness,
        job_id,
        general_video=True,
        general_title=f"  {INTERVIEW_TITLE}  ",
        general_second_line=INTERVIEW_SECOND_LINE,
    )
    emptied = edit_review_ok(harness, job_id, general_second_line="")

    # Assert: blanks around the title go; an emptied second line is null, not "".
    assert typed["general_title"] == INTERVIEW_TITLE, "blanks around the title must go"
    assert typed["general_second_line"] == INTERVIEW_SECOND_LINE, "the second line must be kept"
    assert emptied["general_second_line"] is None, "an empty second line must be stored as null"
    assert emptied["general_title"] == INTERVIEW_TITLE, "a field left out keeps its value"


def test_a_title_longer_than_60_characters_is_refused(harness):
    # Arrange: a title of 61 characters (the page stops at 60; a script might not).
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)
    too_long = "Entrevista com a coordenação geral da competição nacional XXX"
    assert len(too_long) == 61, "the test title must be one character too long"

    # Act: save it.
    response = edit_review(harness, job_id, general_video=True, general_title=too_long)

    # Assert: refused before anything is stored.
    assert response.status_code == 400, response.text
    assert harness.job(job_id)["general_title"] is None, "nothing must be stored"


def test_unticking_makes_it_a_cars_video_again_with_the_usual_required_fields(harness):
    # Arrange: a general video saved with its title.
    harness.add_team(42, "Equipe Baja Exemplo", short_name="Baja Exemplo")
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)
    ensure_prova(harness, "Enduro")
    edit_review_ok(harness, job_id, general_video=True, general_title=INTERVIEW_TITLE)

    # Act: the box is unticked and "Pronto" clicked with only the prova.
    missing = edit_review(harness, job_id, "ready", general_video=False, prova="Enduro")
    # Then car and passagem are typed too.
    ready = edit_review_ok(
        harness, job_id, "ready", general_video=False, prova="Enduro", car_number=42, passagem=1
    )

    # Assert: car and passagem are required again, and once typed it is a
    # car's video with its team; the title stays stored, unused.
    assert missing.status_code == 422, missing.text
    assert missing.json()["error"]["details"]["missing"] == ["car_number", "passagem"], (
        "a car's video needs its car and passagem again"
    )
    assert ready["general_video"] is False, "the box must be stored unticked"
    assert (ready["car_number"], ready["team_name"]) == (42, "Equipe Baja Exemplo"), (
        "the car and its team must be back"
    )
    assert ready["general_title"] == INTERVIEW_TITLE, "the title is kept for a later tick"


def test_the_review_queue_lists_a_general_video_by_its_title(harness):
    # Arrange: a general video made ready.
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title=INTERVIEW_TITLE)

    # Act: the queue's "ready" view.
    queue = harness.client.get(
        "/review/queue", params={"state": "ready"}, auth=harness.reviewer_auth
    ).json()["items"]

    # Assert: the row says it is a general video and carries its title.
    row = next(item for item in queue if item["id"] == job_id)
    assert row["general_video"] is True, "the row must say it is a general video"
    assert row["general_title"] == INTERVIEW_TITLE, "the row must carry the title"
    assert (row["car_number"], row["passagem"]) == (None, None), "no car and no passagem"


def test_a_general_video_is_never_among_a_cars_other_videos(harness):
    # Arrange: car 42's Enduro video and a general Enduro video.
    master = enroll_master(harness)
    ensure_prova(harness, "Enduro")
    car_video = job_in_review(harness, master)
    edit_review_ok(harness, car_video, prova="Enduro", car_number=42, passagem=1)
    general = job_in_review(harness, master)
    edit_review_ok(harness, general, prova="Enduro", general_video=True, general_title="Largada")

    # Act: the "Outros vídeos de Enduro, carro 42" list.
    listed = harness.client.get(
        "/review/car-videos",
        params={"prova": "Enduro", "car_number": 42},
        auth=harness.reviewer_auth,
    ).json()["items"]

    # Assert: only the car's own video.
    assert [item["id"] for item in listed] == [car_video], "a general video belongs to no car"


# An impossible phone number (the subscriber starts with 0): a filmmaker.
FILMMAKER_PHONE = "5511012345678"


def test_a_contacts_default_prova_is_never_applied_to_a_general_video(harness):
    # Arrange: the filmmaker sent two videos without a prova; a reviewer
    # ticked "Vídeo geral" on one and left its prova empty on purpose.
    enduro = ensure_prova(harness, "Enduro")
    car_video = receive_job(harness, sender_phone=FILMMAKER_PHONE)
    interview = receive_job(harness, sender_phone=FILMMAKER_PHONE)
    edit_review_ok(harness, interview, general_video=True, general_title=INTERVIEW_TITLE)

    # Act: the admin gives the filmmaker Enduro as default and applies it
    # to their videos still waiting without a prova.
    response = harness.client.patch(
        f"/admin/contacts/{FILMMAKER_PHONE}",
        json={"default_prova_id": enduro["id"], "apply_default_prova_to_waiting": True},
        auth=harness.admin_auth,
    )

    # Assert: only the car's video got the prova; the interview kept none.
    assert response.status_code == 200, response.text
    assert harness.job(car_video)["prova"] == "Enduro", "the car's video gets the default"
    assert harness.job(interview)["prova"] is None, "a general video's empty prova was a choice"
