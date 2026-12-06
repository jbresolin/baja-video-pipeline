"""What "Descartar" asks and sends, in the page script (LIVESTACK-90), run in Node.

What this module is for: the job page's "Descartar" button asks the
reviewer to confirm before anything is sent (static/js/review_form.js).
For a video whose clip was delivered it must ask with the notice about
the studio, and only then send the acknowledgement the orchestrator
requires.

What these tests prove: which question is asked in each case, and
exactly what the request carries.

What they do not cover: the real browser showing the question (there is
no browser test setup). The question is the browser's own confirm box,
which is drawn over the page: nothing on the page moves. The pages are in
test_discard_after_processing_page.py.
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
const { discardQuestion, discardBody } = await import(input.review_form);

console.log(JSON.stringify({
  question_nothing_delivered: discardQuestion(false),
  question_clip_delivered: discardQuestion(true),
  body_nothing_delivered: discardBody(7, false),
  body_clip_delivered: discardBody(7, true),
}));
"""


@pytest.fixture(scope="module")
def js() -> dict:
    """What the script answered for the four cases above (one Node run)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    cases = {
        "catalog": json.dumps(SCRIPT_TEXT),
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


def test_a_video_with_nothing_delivered_gets_the_usual_question(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the question for a video still awaiting review.
    question = js["question_nothing_delivered"]

    # Assert: the short question reviewers already know.
    assert question == text("script.confirm_discard"), "the usual question must not change"


def test_a_delivered_clip_gets_the_notice_about_the_studio(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the question for a video whose clip is in the studio.
    question = js["question_clip_delivered"]

    # Assert: the notice, not the usual question.
    assert question == text("script.confirm_discard_delivered"), (
        "a delivered clip must be discarded only after the notice"
    )
    assert "já foi entregue ao estúdio" in question


def test_the_acknowledgement_is_sent_only_for_a_delivered_clip(js):
    # Arrange: the answers were built in Node by the fixture.

    # Act: the two request bodies, for job version 7.
    plain, acknowledged = js["body_nothing_delivered"], js["body_clip_delivered"]

    # Assert: the plain discard is exactly what it always was; the
    # delivered one adds the acknowledgement and nothing else.
    assert plain == {"expected_version": 7, "action": "discard"}, (
        "a plain discard must send no extra field"
    )
    assert acknowledged == {
        "expected_version": 7,
        "action": "discard",
        "acknowledge_delivered_clip": True,
    }, "a confirmed discard of a delivered clip must carry the acknowledgement"
