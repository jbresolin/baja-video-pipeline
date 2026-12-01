"""A general video through the review UI and the REAL orchestrator (LIVESTACK-74).

What this module is for: the other general-video page tests use the fake
orchestrator. Here the review UI runs on top of the real one, so the whole
path the job page takes is exercised: the page's PATCH (relayed by the
review UI), the orchestrator's rules, and the page drawn from what it
stored.

What these tests prove:
* "Pronto" as a general video goes through the UI with only a title, and
  car and passagem typed before are stored as empty;
* without a title the UI passes on the orchestrator's "missing fields",
  naming the title (the page marks that field);
* the page then shows the general fields filled in and the car's hidden;
* unticking the box and "Pronto" again asks for car and passagem.

What they deliberately do not cover: the scripts (test_general_video_js.py).
"""

import re

from orchestrator.testing.harness import REVIEWER_NAME, REVIEWER_PASSWORD
from orchestrator.testing.scenarios import ensure_prova, hold_raw, make_proxy, receive_job
from shared.models import WorkerRole
from tests.review_ui.admin_browser import signed_in_browser


def interview_in_review(harness) -> str:
    """A new video held by the master, waiting for review."""
    master = harness.enroll(WorkerRole.MASTER, "master", tailnet_address="100.70.0.9")
    job_id = receive_job(harness)
    hold_raw(harness, master, job_id)
    make_proxy(harness, master, job_id)
    return job_id


def patch_review(browser, job_id, version, action, **fields):
    """What js/review_form.js sends to the review UI."""
    return browser.patch(
        f"/review/api/jobs/{job_id}/review",
        json={"expected_version": version, "action": action, **fields},
    )


def test_pronto_as_a_general_video_through_the_page(harness):
    # Arrange: an interview waiting for review, a reviewer on the job page.
    job_id = interview_in_review(harness)
    browser = signed_in_browser(harness, REVIEWER_NAME, REVIEWER_PASSWORD)
    version = harness.job(job_id)["version"]

    # Act: "Pronto" with the box ticked but no title, then with a title. A car
    # and passagem were typed before the box was ticked (the page leaves
    # them out; a script might not).
    no_title = patch_review(browser, job_id, version, "ready", general_video=True, general_title="")
    ready = patch_review(
        browser,
        job_id,
        version,
        "ready",
        general_video=True,
        general_title="Entrevista · Diretor de prova",
        general_second_line="",
        no_lower_third=False,
        car_number=42,
        passagem=2,
    )

    # Assert: refused naming the title, in pt-BR; then ready with no car.
    assert no_title.status_code == 422, no_title.text
    assert no_title.json()["error"]["details"]["missing"] == ["general_title"], "the title"
    # The page turns this code into "Faltam campos…" and marks the title field.
    assert no_title.json()["error"]["code"] == "missing_review_fields", "a missing field"
    assert ready.status_code == 200, ready.text
    job = ready.json()["job"]
    assert (job["state"], job["general_video"]) == ("ready", True), "ready as a general video"
    assert (job["car_number"], job["passagem"]) == (None, None), "no car and no passagem"

    # And the page, opened again, shows the general fields and hides the car's.
    page = browser.get(f"/review/jobs/{job_id}").text
    assert 'value="Entrevista · Diretor de prova"' in page, "the title is filled in"
    assert re.search(r'<div class="general-fields" id="general-fields">', page), "fields shown"
    assert re.search(r'<div class="car-only" data-car-only hidden>', page), "car's hidden"


def test_unticking_asks_for_the_car_again(harness):
    # Arrange: a general video saved with its title.
    job_id = interview_in_review(harness)
    ensure_prova(harness, "Enduro")
    browser = signed_in_browser(harness, REVIEWER_NAME, REVIEWER_PASSWORD)
    saved = patch_review(
        browser,
        job_id,
        harness.job(job_id)["version"],
        "save",
        general_video=True,
        general_title="Largada",
    )
    assert saved.status_code == 200, saved.text

    # Act: the box unticked, "Pronto" with only the prova.
    missing = patch_review(
        browser,
        job_id,
        saved.json()["job"]["version"],
        "ready",
        general_video=False,
        prova="Enduro",
    )

    # Assert: a car's video needs its car and passagem again.
    assert missing.status_code == 422, missing.text
    assert missing.json()["error"]["details"]["missing"] == ["car_number", "passagem"], (
        "unticked, car and passagem are required again"
    )
