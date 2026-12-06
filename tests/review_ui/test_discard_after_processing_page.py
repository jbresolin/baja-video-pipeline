"""The job page and the discard of a processed video (LIVESTACK-90, design §51).

What this is for: a reviewer found that a video already delivered to the
studio should have been discarded. The job page now offers "Descartar"
there too. Because the clip is then pulled out of the studio, the page
asks first, with a notice, and afterwards says how far the studio got.

What these tests prove:

* "Descartar" is offered on a video that was processed;
* the page marks a video whose clip was delivered, which is what makes
  the button ask with the notice (the asking itself is a script, tested
  in test_discard_after_processing_js.py), and the notice says the three
  things it must;
* the acknowledgement the script sends reaches the orchestrator, and a
  discard without it is refused with a pt-BR message;
* a discarded video's page says "retirado do estúdio" or "aguardando o
  estúdio", plus a note when the studio PC is too old to do it;
* "Restaurar" is explained as "back to pronto, rendered and delivered
  again", and the lines of the job's history are in pt-BR.

What they do not cover: a real browser clicking the button (there is no
browser test setup), and the orchestrator's rules
(tests/orchestrator/test_discard_after_processing.py). The orchestrator
here is the in-memory fake of fake_orchestrator.py.
"""

from datetime import timedelta

from review_ui.catalog import text
from review_ui.event_log_view import kind_text
from review_ui.job_view import discard_note, explain_status
from shared.models import JobState, StudioWithdrawal, StudioWithdrawalState, utc_now
from tests.review_ui.sample_data import T0, delivered_job, make_job

REVIEW_URL = "/review/api/jobs/{}/review"


def delivered_job_of_car_7(job_id="job-done-1"):
    """Car 7's Suspensão clip, in the studio (the sample "done" job, marked as delivered)."""
    return delivered_job(job_id).model_copy(update={"clip_may_be_in_studio": True})


def discarded_after_delivery(job_id="job-withdrawn-1", **withdrawal_fields):
    """Car 7's video, discarded after its clip was delivered.

    `withdrawal_fields` say how far the studio got; by default it has not
    confirmed yet ("pending").
    """
    withdrawal = {
        "state": StudioWithdrawalState.PENDING,
        "requested_at": T0 + timedelta(minutes=30),
        **withdrawal_fields,
    }
    return delivered_job_of_car_7(job_id).model_copy(
        update={
            "state": JobState.DISCARDED,
            "discarded_from": JobState.DONE,
            "discard_grace_ends_at": utc_now() + timedelta(hours=20),
            "studio_withdrawal": StudioWithdrawal(**withdrawal),
        }
    )


def note_texts(job) -> list[str]:
    """The sentences of the job page's status strip, in order."""
    return [note.text for note in explain_status(job, {})]


# --- The button and the notice ---


def test_descartar_is_offered_on_a_delivered_video(ui, fake_orchestrator):
    # Arrange: car 7's clip is in the studio.
    fake_orchestrator.add_job(delivered_job_of_car_7())

    # Act: open its page.
    html = ui.get("/review/jobs/job-done-1").text

    # Assert: the Descartar button is there, next to the usual ones.
    assert 'data-action="discard">Descartar</button>' in html, (
        "a delivered video must offer Descartar"
    )
    assert 'data-action="reprocess"' in html, "the other buttons must still be there"


def test_the_page_marks_a_video_whose_clip_was_delivered(ui, fake_orchestrator):
    # Arrange: one video with its clip in the studio, one still to be reviewed.
    fake_orchestrator.add_job(delivered_job_of_car_7())

    # Act: open both pages.
    delivered_page = ui.get("/review/jobs/job-done-1").text
    awaiting_page = ui.get("/review/jobs/job-awaiting-1").text

    # Assert: only the delivered one carries the mark that makes
    # "Descartar" ask with the notice about the studio.
    assert 'data-clip-may-be-in-studio="true"' in delivered_page, (
        "a delivered clip must make the page ask with the notice"
    )
    assert 'data-clip-may-be-in-studio="false"' in awaiting_page, (
        "a video with nothing delivered keeps the usual question"
    )


def test_the_notice_says_the_three_things_it_must():
    # Act: the notice the script shows before discarding a delivered clip.
    notice = text("script.confirm_discard_delivered")

    # Assert: (1) the clip was already delivered; (2) it leaves the
    # studio's list and folder; (3) what playout loaded or aired cannot be
    # undone. And it still asks a question.
    assert "já foi entregue ao estúdio" in notice, "it must say the clip was delivered"
    assert "sai da lista" in notice and "da pasta do estúdio" in notice, (
        "it must say the clip is removed from the studio's list and folder"
    )
    assert "já carregou ou já exibiu" in notice and "não tem como desfazer" in notice, (
        "it must say that what already aired cannot be undone"
    )
    assert "Descartar mesmo assim?" in notice, "it must end by asking"


def test_the_acknowledgement_reaches_the_orchestrator(ui, fake_orchestrator):
    # Arrange: car 7's delivered video; the reviewer confirmed the notice.
    fake_orchestrator.add_job(delivered_job_of_car_7())
    body = {"expected_version": 3, "action": "discard", "acknowledge_delivered_clip": True}

    # Act: the page script sends the discard.
    response = ui.patch(REVIEW_URL.format("job-done-1"), json=body)

    # Assert: accepted, and the orchestrator received the acknowledgement.
    assert response.status_code == 200, response.text
    assert response.json()["job"]["state"] == "discarded"
    [request] = fake_orchestrator.requests_to("PATCH", "/jobs/job-done-1/review")
    assert request.json_body["acknowledge_delivered_clip"] is True, (
        "the review UI must pass the acknowledgement on"
    )


def test_a_discard_without_the_acknowledgement_is_refused_in_words(ui, fake_orchestrator):
    # Arrange: car 7's delivered video; a request without the
    # acknowledgement (an old page left open, or a script).
    fake_orchestrator.add_job(delivered_job_of_car_7())
    body = {"expected_version": 3, "action": "discard"}

    # Act: send it.
    response = ui.patch(REVIEW_URL.format("job-done-1"), json=body)

    # Assert: refused; what the page shows starts in pt-BR and carries the
    # orchestrator's own words, which name the missing field; and the
    # video is still where it was.
    assert response.status_code == 422, "a delivered clip must not be discarded by accident"
    shown = response.json()["text"]
    assert shown.startswith("Algum campo está inválido"), "the reviewer must get pt-BR words"
    assert "acknowledge_delivered_clip" in shown, "the missing field must be named"
    assert fake_orchestrator.jobs["job-done-1"].state == JobState.DONE


def test_the_message_after_the_discard_says_the_clip_leaves_the_studio(ui, fake_orchestrator):
    # Arrange: the orchestrator will answer the discard with a job whose
    # clip is waiting to be withdrawn.
    fake_orchestrator.add_job(
        discarded_after_delivery("job-done-1").model_copy(
            update={"state": JobState.DONE, "discarded_from": None}
        )
    )
    body = {"expected_version": 3, "action": "discard", "acknowledge_delivered_clip": True}

    # Act: discard it.
    message = ui.patch(REVIEW_URL.format("job-done-1"), json=body).json()["message"]

    # Assert: the confirmation mentions the studio, not only the raw.
    assert "retirado do estúdio" in message, "the reviewer must be told the clip leaves the studio"


# --- What a discarded video's page says about the studio ---


def test_the_page_says_the_clip_is_waiting_for_the_studio(ui, fake_orchestrator):
    # Arrange: discarded after delivery; the studio has not confirmed yet.
    fake_orchestrator.add_job(discarded_after_delivery())

    # Act: open the page.
    html = ui.get("/review/jobs/job-withdrawn-1").text

    # Assert: it says the studio still has to take the clip out, and it
    # does not claim the clip is delivered any more.
    assert "Aguardando o estúdio retirar o clipe" in html, "the page must say it waits"
    assert "Entregue ao estúdio" not in html, "a discarded clip must not read as delivered"
    assert "precisa ser atualizado" not in html, "no update note for an up-to-date studio"


def test_the_page_says_when_the_clip_was_withdrawn(ui, fake_orchestrator):
    # Arrange: the studio confirmed 35 minutes after T0.
    fake_orchestrator.add_job(
        discarded_after_delivery(
            state=StudioWithdrawalState.WITHDRAWN, withdrawn_at=T0 + timedelta(minutes=35)
        )
    )

    # Act: open the page.
    html = ui.get("/review/jobs/job-withdrawn-1").text

    # Assert: "retirado do estúdio", in the green of things that went well.
    assert "Clipe retirado do estúdio" in html, "the page must say the clip left the studio"
    assert "Aguardando o estúdio" not in html, "and no longer that it waits"


def test_the_page_says_when_the_studio_pc_is_too_old(ui, fake_orchestrator):
    # Arrange: the studio PC runs a worker from before this feature.
    fake_orchestrator.add_job(discarded_after_delivery(studio_needs_update=True))

    # Act: open the page.
    html = ui.get("/review/jobs/job-withdrawn-1").text

    # Assert: it waits, and says why nothing will happen until the update.
    assert "Aguardando o estúdio" in html
    assert "O PC do estúdio precisa ser atualizado" in html, "the page must name the cause"
    assert "0.12.0" in html, "and the version to install"


def test_a_video_discarded_before_any_delivery_says_nothing_about_the_studio():
    # Arrange: discarded while awaiting review: no clip ever existed.
    job = make_job(
        "job-discarded-early",
        JobState.DISCARDED,
        discarded_from=JobState.AWAITING_REVIEW,
        discard_grace_ends_at=utc_now() + timedelta(hours=20),
    )

    # Act: the sentences of its status strip.
    sentences = " ".join(note_texts(job))

    # Assert: nothing about the studio.
    assert "estúdio" not in sentences, "no clip was delivered, so the studio is not mentioned"


def test_the_withdrawn_sentence_is_a_success_and_the_waiting_one_a_warning():
    # Arrange: the same video, before and after the studio confirmed.
    waiting = discarded_after_delivery()
    withdrawn = discarded_after_delivery(
        state=StudioWithdrawalState.WITHDRAWN, withdrawn_at=T0 + timedelta(minutes=35)
    )

    # Act: the status strip of each, as (colour, sentence) pairs.
    waiting_notes = {note.text: note.level for note in explain_status(waiting, {})}
    withdrawn_notes = {note.text: note.level for note in explain_status(withdrawn, {})}

    # Assert: waiting is a warning (something is still pending); done is green.
    assert waiting_notes[text("withdrawal.pending")] == "warning"
    assert withdrawn_notes[text("withdrawal.withdrawn_at")] == "success"


# --- Restaurar, and the history ---


def test_restaurar_is_explained_as_rendered_and_delivered_again():
    # Arrange: discarded after delivery, within the grace period.
    job = discarded_after_delivery()

    # Act: the sentence about "Restaurar".
    note = discard_note(job, utc_now())

    # Assert: back to "pronto", and the clip is made again.
    assert "“Restaurar” volta o vídeo para pronto" in note.text
    assert "renderizado e entregue de novo" in note.text, (
        "the reviewer must know the clip will be made again"
    )


def test_the_history_lines_are_in_portuguese():
    # Act: the two new kinds of line in a job's history.
    withdrawn = kind_text("clip_withdrawn")
    late_clip = kind_text("clip_withdrawal_requested")

    # Assert: both have pt-BR words.
    assert withdrawn == "clipe retirado do estúdio"
    assert "depois do descarte" in late_clip
