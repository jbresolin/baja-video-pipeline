"""What the version buttons and the toggle send, in the page scripts (LIVESTACK-92), run in Node.

What this module is for: two small pieces of the job page's scripts.

* static/js/versions.js: "Descartar esta versão" and "Voltar para a versão
  anterior" ask the reviewer first (the browser's own confirm box, drawn
  over the page, so nothing on the page moves); "Publicar" asks nothing.
  "Voltar" must then send the acknowledgement the orchestrator requires,
  because the version it removes was delivered to the studio.
* static/js/review_form.js: "Marcar para revisão antes de publicar" goes
  with "Pronto" and "Salvar e reprocessar" only; a plain "Salvar" leaves
  the saved choice alone.

What these tests prove: which question is asked for each button, exactly
what each request carries, and when the toggle is sent.

What they do not cover: a real browser (there is no browser test setup);
the pages are in test_versions_page.py.
"""

import json
import shutil
import subprocess

import pytest

from review_ui.catalog import SCRIPT_TEXT, text
from review_ui.templating import STATIC_DIR

NODE_SCRIPT = """
const input = JSON.parse(process.env.CASES);
globalThis.document = { getElementById: () => ({ textContent: input.catalog }) };
const { versionActionQuestion, versionActionBody } = await import(input.versions);
const { collectReviewBody } = await import(input.review_form);
// A stand-in for the <form>: only what collectReviewBody reads.
function form(holdTicked) {
  return { elements: {
    prova: { value: "Enduro" }, car_number: { value: "42" }, passagem: { value: "3" },
    cut_in_s: { value: "1" }, cut_out_s: { value: "5" }, show_pass: { checked: true },
    rotation: { value: "0" }, no_audio: { checked: false },
    hold_for_review: { checked: holdTicked },
  } };
}
console.log(JSON.stringify({
  question_publish: versionActionQuestion("publish-held-version"),
  question_drop: versionActionQuestion("drop-held-version"),
  question_roll_back: versionActionQuestion("roll-back-version"),
  body_publish: versionActionBody("publish-held-version", 7),
  body_drop: versionActionBody("drop-held-version", 7),
  body_roll_back: versionActionBody("roll-back-version", 7),
  ready_ticked: collectReviewBody(form(true), 7, "ready"),
  reprocess_unticked: collectReviewBody(form(false), 7, "reprocess"),
  save_ticked: collectReviewBody(form(true), 7, "save"),
}));
"""


@pytest.fixture(scope="module")
def js() -> dict:
    """What the scripts answered for every case above (one Node run)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    cases = {
        "catalog": json.dumps(SCRIPT_TEXT),
        "versions": (STATIC_DIR / "js" / "versions.js").as_uri(),
        "review_form": (STATIC_DIR / "js" / "review_form.js").as_uri(),
    }
    finished = subprocess.run(
        [node, "--input-type=module", "-e", NODE_SCRIPT],
        env={"CASES": json.dumps(cases), "PATH": ""},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)


def test_publicar_asks_nothing(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the question for "Publicar".
    question = js["question_publish"]

    # Assert: none (the reviewer just watched the clip; publishing is the point).
    assert question is None, "Publicar must not ask a question"


def test_descartar_esta_versao_asks_first(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the question for "Descartar esta versão".
    question = js["question_drop"]

    # Assert: the catalog's question, which says the job goes back.
    assert question == text("script.confirm_drop_held")


def test_voltar_asks_with_the_notice_about_the_studio(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the question for "Voltar para a versão anterior".
    question = js["question_roll_back"]

    # Assert: the notice: delivered, leaves the studio, what aired stays aired.
    assert question == text("script.confirm_roll_back")
    assert "já foi entregue ao estúdio" in question
    assert "não tem como desfazer" in question


def test_only_voltar_sends_the_acknowledgement(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the three bodies.
    bodies = (js["body_publish"], js["body_drop"], js["body_roll_back"])

    # Assert: each carries the page's job version; only "Voltar" the acknowledgement.
    assert bodies[0] == {"expected_version": 7}
    assert bodies[1] == {"expected_version": 7}
    assert bodies[2] == {"expected_version": 7, "acknowledge_delivered_clip": True}


def test_the_toggle_goes_with_pronto_and_reprocessar(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: "Pronto" with the box ticked, "Salvar e reprocessar" with it unticked.
    ready, reprocess = js["ready_ticked"], js["reprocess_unticked"]

    # Assert: sent as ticked or not.
    assert ready["hold_for_review"] is True
    assert reprocess["hold_for_review"] is False


def test_a_plain_save_leaves_the_toggle_out(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: "Salvar" with the box ticked.
    body = js["save_ticked"]

    # Assert: left out ("keep"): the toggle only changes with a render.
    assert "hold_for_review" not in body
