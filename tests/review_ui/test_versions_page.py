"""The job page's versions, through the review UI and the REAL orchestrator (LIVESTACK-92).

What this is for: "Marcar para revisão antes de publicar", the "Versão N
aguardando revisão para publicar" box with "Publicar" and "Descartar esta
versão", the "Versões do clipe" list and "Voltar para a versão anterior".
The review UI runs on top of the real orchestrator here, so the whole path
a click takes is exercised: what the page script sends, the review UI
relaying it, the orchestrator's rules, and the page drawn from what it
stored. The cast is the orchestrator tests' (car 42 of the invented
"Equipe Baja Exemplo", a master PC and a studio PC).

What these tests prove:

* the toggle is on the review form, off by default, ticked once saved;
* a held version's page shows the box, a player for the kept clip and
  both buttons, and "Publicar" through the UI publishes it;
* the queue's "Aguardando publicação" lists only held videos, with a badge;
* "Voltar" through the UI, with the confirmation the script sends, rolls
  back, and the page lists the versions with who removed what;
* a refusal (the kept copy is gone) comes back in pt-BR.

What they do not cover: the questions the script asks (test_versions_js.py)
and a real browser.
"""

import pytest

from orchestrator.testing.harness import REVIEWER_NAME, REVIEWER_PASSWORD
from orchestrator.testing.scenarios import hold_raw, make_proxy, receive_job
from tests.orchestrator.discard_after_processing_helpers import (
    FIRST_CLIP,
    SECOND_CLIP,
    enroll_master_and_studio,
    reviewed_job,
)
from tests.orchestrator.hold_and_roll_back_helpers import (
    archive_every_version,
    deliver_version,
    master_heartbeat,
    outbox_file,
    ready_with_hold,
    render_and_upload,
    reprocess,
)
from tests.review_ui.admin_browser import signed_in_browser


@pytest.fixture
def fleet(harness):
    """The master PC (able to upload the clips it keeps) and an up-to-date studio PC."""
    fleet = enroll_master_and_studio(harness)
    master_heartbeat(harness, fleet, [])
    return fleet


@pytest.fixture
def browser(harness):
    """The reviewer ana, signed in on a review UI wired to the real orchestrator."""
    return signed_in_browser(harness, REVIEWER_NAME, REVIEWER_PASSWORD)


def click_version_button(browser, harness, job_id, action, **fields):
    """What js/versions.js sends when a version button is clicked (after its question)."""
    body = {"expected_version": harness.job(job_id)["version"], **fields}
    return browser.post(f"/review/api/jobs/{job_id}/versions/{action}", json=body)


def test_the_toggle_is_on_the_form_and_off_by_default(harness, fleet, browser):
    # Arrange: a video waiting for review.
    job_id = receive_job(harness)
    hold_raw(harness, fleet.master, job_id)
    make_proxy(harness, fleet.master, job_id)

    # Act: open its page.
    page = browser.get(f"/review/jobs/{job_id}").text

    # Assert: the checkbox is there, unticked, with its pt-BR label.
    assert 'name="hold_for_review"' in page, "the toggle must be on the form"
    assert 'name="hold_for_review" checked' not in page, "off by default"
    assert "Marcar para revisão antes de publicar" in page


def test_a_held_version_shows_its_box_player_and_buttons(harness, fleet, browser):
    # Arrange: "Pronto" with the toggle on; the master rendered it.
    job_id = ready_with_hold(harness, fleet)
    render_and_upload(harness, fleet, job_id, FIRST_CLIP)

    # Act: open the page.
    page = browser.get(f"/review/jobs/{job_id}").text

    # Assert: the box, a player for the kept clip, both buttons, the toggle
    # still ticked, and the status strip saying it waits for review.
    assert "Versão 1 aguardando revisão para publicar" in page
    assert f"/clip-downloads/{job_id}" in page, "the player plays the copy the VPS keeps"
    assert 'data-version-action="publish-held-version"' in page
    assert 'data-version-action="drop-held-version"' in page
    assert 'name="hold_for_review" checked' in page, "the saved choice is shown"
    assert "aguardando revisão para publicar: o estúdio só recebe" in page


def test_publicar_through_the_page(harness, fleet, browser):
    # Arrange: a held version.
    job_id = ready_with_hold(harness, fleet)
    render_and_upload(harness, fleet, job_id, FIRST_CLIP)

    # Act: click "Publicar".
    response = click_version_button(browser, harness, job_id, "publish-held-version")

    # Assert: published, with the pt-BR message; the page no longer shows the box.
    assert response.status_code == 200, response.text
    assert response.json()["message"] == "Publicado: o estúdio vai receber esta versão."
    assert response.json()["job"]["held_version"] is None
    page = browser.get(f"/review/jobs/{job_id}").text
    assert 'data-version-action="publish-held-version"' not in page


def test_the_queue_lists_only_videos_waiting_for_publication(harness, fleet, browser):
    # Arrange: one held video, one delivered normally.
    held_job = ready_with_hold(harness, fleet)
    render_and_upload(harness, fleet, held_job, FIRST_CLIP)
    normal_job = reviewed_job(harness, fleet, passagem=4)
    deliver_version(harness, fleet, normal_job, SECOND_CLIP)

    # Act: the "Aguardando publicação" preset.
    page = browser.get("/review/?held=1").text

    # Assert: the held video with its badge; not the other one.
    assert f"/review/jobs/{held_job}" in page
    assert f"/review/jobs/{normal_job}" not in page
    assert "aguardando publicação" in page, "the row carries the badge"


def test_voltar_through_the_page_and_the_versions_list(harness, fleet, browser):
    # Arrange: versions 1 and 2 delivered, both archived by the master.
    job_id = reviewed_job(harness, fleet)
    master_heartbeat(harness, fleet, [job_id])
    deliver_version(harness, fleet, job_id, FIRST_CLIP)
    reprocess(harness, job_id, cut_in_s=2.0)
    deliver_version(harness, fleet, job_id, SECOND_CLIP)
    archive_every_version(harness, fleet, job_id)
    before = browser.get(f"/review/jobs/{job_id}").text
    assert "Voltar para a versão anterior (v1)" in before, "the button must be offered"

    # Act: click "Voltar", confirmed (the script then sends the acknowledgement).
    response = click_version_button(
        browser, harness, job_id, "roll-back-version", acknowledge_delivered_clip=True
    )

    # Assert: done, with the message naming version 1; the list shows
    # version 2 removed by ana and waiting for the studio to delete it.
    assert response.status_code == 200, response.text
    assert "Voltando para a versão 1" in response.json()["message"]
    page = browser.get(f"/review/jobs/{job_id}").text
    assert "Versões do clipe (2)" in page
    assert "removida (voltou para a anterior) por ana" in page
    assert "Aguardando o estúdio apagar a versão 2" in page, "the status strip says so"


def test_a_refusal_comes_back_in_portuguese(harness, fleet, browser):
    # Arrange: a held version whose outbox copy was lost, never archived.
    job_id = ready_with_hold(harness, fleet)
    render_and_upload(harness, fleet, job_id, FIRST_CLIP)
    outbox_file(harness, job_id).unlink()

    # Act: click "Publicar".
    response = click_version_button(browser, harness, job_id, "publish-held-version")

    # Assert: refused; the page shows the pt-BR sentence.
    assert response.status_code == 409, response.text
    assert response.json()["text"].startswith("A cópia guardada desta versão não existe")


def test_an_unknown_version_action_is_refused(harness, fleet, browser):
    # Arrange: any job.
    job_id = reviewed_job(harness, fleet)

    # Act: a made-up action name.
    response = browser.post(
        f"/review/api/jobs/{job_id}/versions/delete-everything", json={"expected_version": 1}
    )

    # Assert: not found; nothing is relayed to the orchestrator.
    assert response.status_code == 404
