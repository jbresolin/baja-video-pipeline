"""General videos in the review UI: the job page, the queue, the clips page (LIVESTACK-74).

What this module is for: a "vídeo geral" (an interview, several cars on
the track) has no car and no passagem. The job page has a "Vídeo geral
(entrevista, vários carros…)" box; ticked, the car's fields are hidden and
"Título", "Segunda linha" and "Sem tarja" are shown. Lists name such a
video by its title.

What these tests prove (pages rendered by the real review UI against the
fake orchestrator):
* a car's video: the box unticked, the general fields hidden, the car's
  parts shown, as before;
* a general video: the box ticked with its title, second line and "Sem
  tarja" filled in, the car's parts hidden (car, passagem, team, result,
  clock, "Outros vídeos deste carro", the wait for the result), a badge;
* the queue and the clips page name it by its title, with no car;
* the "no longer matches" sentences for the four new inputs, and the
  waiting sentence and Frota label for the new render feature, in pt-BR.

What they deliberately do not cover: the page scripts (run in Node in
test_general_video_js.py) and the orchestrator's rules
(tests/orchestrator/test_general_video_*.py).
"""

import re

import pytest

from orchestrator.domain.render_features import NO_HOLDER_CAN_RENDER_GENERAL_VIDEO
from review_ui.catalog import text
from review_ui.clip_inputs_view import difference_sentence
from review_ui.job_view import NO_HOLDER_CAN_RENDER_GENERAL_VIDEO_REASON, describe_waiting_reason
from shared.models import JobState, ManifestEntry, RenderInputField, RenderInputs
from tests.review_ui.sample_data import T0, make_job

INTERVIEW_TITLE = "Entrevista · Diretor de prova"


def general_job(job_id="job-general-1", state=JobState.AWAITING_REVIEW, **changes):
    """An interview reviewed as a general video: title, second line, no car."""
    fields = dict(
        general_video=True,
        general_title=INTERVIEW_TITLE,
        general_second_line="Organização Baja SAE Brasil",
    )
    fields.update(changes)
    return make_job(job_id, state, **fields)


def car_only_blocks(html: str) -> list[str]:
    """The opening tags of the job page's car-only parts ([data-car-only])."""
    return re.findall(r"<div class=\"car-only\" data-car-only[^>]*>", html)


def test_a_cars_video_has_the_box_unticked_and_its_fields_hidden(ui):
    # Arrange: "job-awaiting-1" is an ordinary video waiting for review.

    # Act: open its page.
    html = ui.get("/review/jobs/job-awaiting-1").text

    # Assert: the box is there, unticked; the general fields hidden; the car's shown.
    assert "Vídeo geral (entrevista, vários carros…)" in html, "the box's label in pt-BR"
    assert re.search(r'<input type="checkbox" id="general_video" name="general_video">', html), (
        "the box must be unticked"
    )
    assert re.search(r'<div class="general-fields" id="general-fields" hidden>', html), (
        "the title fields are hidden for a car's video"
    )
    blocks = car_only_blocks(html)
    assert len(blocks) == 2, "two car-only parts: the car's fields, the passagem help"
    assert all("hidden" not in block for block in blocks), "the car's parts are shown"


def test_a_general_video_shows_its_fields_and_hides_the_cars(ui, fake_orchestrator):
    # Arrange: an interview saved as a general video, "Sem tarja" ticked.
    fake_orchestrator.add_job(general_job(no_lower_third=True))

    # Act: open its page.
    html = ui.get("/review/jobs/job-general-1").text

    # Assert: the box ticked, the fields filled in, the car's parts hidden.
    assert re.search(
        r'<input type="checkbox" id="general_video" name="general_video" checked>', html
    )
    assert f'value="{INTERVIEW_TITLE}"' in html, "the title is filled in"
    assert 'value="Organização Baja SAE Brasil"' in html, "the second line is filled in"
    assert re.search(r'name="no_lower_third" checked', html), "Sem tarja is ticked"
    assert 'maxlength="60"' in html, "the page stops a title at 60 characters"
    assert re.search(r'<div class="general-fields" id="general-fields">', html), "fields shown"
    assert all("hidden" in block for block in car_only_blocks(html)), "the car's parts hidden"
    assert "Opcional num vídeo geral." in html, "the prova is said to be optional"
    assert '<span class="badge" title=' in html and ">vídeo geral</span>" in html, "a badge"


@pytest.mark.parametrize(
    ("prova", "expected_title"),
    [
        # An interview of no prova: "Vídeo geral" and its title.
        (None, "Vídeo geral · Entrevista · Diretor de prova"),
        # On-track action of the Enduro: the prova first, like a car's row.
        ("Enduro", "Enduro · vídeo geral · Entrevista · Diretor de prova"),
    ],
    ids=["no-prova", "with-prova"],
)
def test_the_queue_names_a_general_video_by_its_title(ui, fake_orchestrator, prova, expected_title):
    # Arrange: a general video waiting for review.
    fake_orchestrator.add_job(general_job(prova=prova))

    # Act: open the queue.
    html = ui.get("/review/").text

    # Assert: its row is titled by the title, not "carro ? · passagem ?".
    row = html[html.index('data-job-id="job-general-1"') :]
    row_title = re.search(r'<span class="row-title">\s*(.*?)\s*</span>', row, re.DOTALL)
    assert row_title.group(1) == expected_title, "the row must be named by the title"


def test_a_general_video_without_a_title_is_called_sem_titulo(ui, fake_orchestrator):
    # Arrange: a "Sem tarja" video with no title.
    fake_orchestrator.add_job(general_job(general_title=None, no_lower_third=True))

    # Act: open the queue.
    html = ui.get("/review/").text

    # Assert: a readable row all the same.
    assert "Vídeo geral · sem título" in html, "a general video without a title reads well"


def test_the_clips_page_lists_a_general_clip_by_its_title(ui, fake_orchestrator):
    # Arrange: a delivered interview of no prova, first in the manifest.
    interview = ManifestEntry(
        job_id="job-general-done",
        prova=None,
        car_number=None,
        team_name=None,
        passagem=None,
        relative_path="geral/20261201-1405-entrevista-diretor-de-prova.mp4",
        sha256="d" * 64,
        size_bytes=50_000_000,
        delivered_at=T0,
        general_video=True,
        general_title=INTERVIEW_TITLE,
    )
    fake_orchestrator.manifest.clips.insert(0, interview)

    # Act: open the clips page, and the clips of the Enduro only.
    html = ui.get("/review/clips").text
    enduro = ui.get("/review/clips", params={"prova": "Enduro"}).text

    # Assert: listed by title with its studio path; the Enduro filter leaves it out.
    assert f"Vídeo geral: {INTERVIEW_TITLE}" in html, "the title where the team goes"
    assert "geral/20261201-1405-entrevista-diretor-de-prova.mp4" in html, "its studio path"
    assert "job-general-done" not in enduro, "an interview of no prova is of no prova"


@pytest.mark.parametrize(
    ("field", "clip", "now", "expected"),
    [
        # The box ticked after delivery: a car's lower third on air.
        (
            RenderInputField.GENERAL_VIDEO,
            RenderInputs(general_video=None),
            RenderInputs(general_video=True),
            "O clipe no ar tem a tarja de um carro; a revisão agora diz que é um vídeo geral.",
        ),
        # The box unticked after delivery: the title's lower third on air.
        (
            RenderInputField.GENERAL_VIDEO,
            RenderInputs(general_video=True),
            RenderInputs(general_video=False),
            "O clipe no ar é um vídeo geral; a revisão agora diz que é o vídeo de um carro.",
        ),
        # A typo fixed in the title.
        (
            RenderInputField.GENERAL_TITLE,
            RenderInputs(general_title="Entrevista · Diretor de porva"),
            RenderInputs(general_title=INTERVIEW_TITLE),
            "O clipe no ar mostra o título “Entrevista · Diretor de porva”; "
            "a revisão agora diz “Entrevista · Diretor de prova”.",
        ),
        # A second line typed after delivery: "nenhum" on air.
        (
            RenderInputField.GENERAL_SECOND_LINE,
            RenderInputs(general_second_line=None),
            RenderInputs(general_second_line="Organização"),
            "O clipe no ar mostra a segunda linha nenhum; a revisão agora diz “Organização”.",
        ),
        # "Sem tarja" ticked, then unticked.
        (
            RenderInputField.NO_LOWER_THIRD,
            RenderInputs(no_lower_third=False),
            RenderInputs(no_lower_third=True),
            "O clipe no ar tem tarja; a revisão agora diz “Sem tarja”.",
        ),
        (
            RenderInputField.NO_LOWER_THIRD,
            RenderInputs(no_lower_third=True),
            RenderInputs(no_lower_third=False),
            "O clipe no ar está sem tarja; a revisão agora pede a tarja com o título.",
        ),
    ],
    ids=["ticked", "unticked", "title", "second-line", "sem-tarja-on", "sem-tarja-off"],
)
def test_each_general_difference_has_a_pt_br_sentence(field, clip, now, expected):
    # Act: the sentence the warning banner shows.
    sentence = difference_sentence(field, clip, now)

    # Assert: the expected pt-BR sentence.
    assert sentence == expected, f"the sentence for {field} must read {expected!r}"


def test_the_waiting_sentence_and_the_frota_label_are_in_pt_br(ui):
    # Act: what the job page says while the render waits for a 0.9.0 PC.
    waiting = describe_waiting_reason(NO_HOLDER_CAN_RENDER_GENERAL_VIDEO_REASON)

    # Assert: a pt-BR sentence naming the version, nothing left in English.
    assert waiting.text == (
        "Esperando um PC com o original que saiba renderizar um vídeo geral "
        "(Baja Worker 0.9.0 ou mais novo)."
    ), "the waiting sentence in pt-BR"
    assert waiting.detail is None, "no English part left"
    assert text("render_feature.general_video") == "vídeo geral", "the Frota label"


def test_the_ui_waiting_sentence_matches_the_orchestrators():
    # Arrange: the orchestrator's own sentence (it writes Job.waiting_reason),
    # imported at the top as NO_HOLDER_CAN_RENDER_GENERAL_VIDEO.

    # Assert: the same text, so the UI recognises it and puts it in pt-BR.
    assert NO_HOLDER_CAN_RENDER_GENERAL_VIDEO_REASON == NO_HOLDER_CAN_RENDER_GENERAL_VIDEO, (
        "the UI must know the orchestrator's sentence word for word"
    )
