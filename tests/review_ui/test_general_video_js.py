"""The job page scripts for "Vídeo geral" (LIVESTACK-74), run in Node.

Background for a beginner: the job page's scripts run in the reviewer's
browser. There is no browser in these tests, so the parts that decide
something are plain functions, imported in Node and given stand-ins for
the page's form (objects with just the fields they read).

What these tests prove:
* js/review_form.js sends the box, the title, the second line and "Sem
  tarja" when the box is ticked, and none of the car's fields (car,
  passagem, the result and clock toggles, the largada, the wait for the
  result); unticked, it sends the box as false and the car's fields as
  before;
* js/general_video.js shows the title's fields and hides the car's parts
  exactly while the box is ticked;
* js/overlay_preview.js draws a general video's lower third as the worker
  does: the title with no car chip, the second line else the prova, and
  nothing with "Sem tarja".

What they deliberately do not cover: the page itself (test_general_video_page.py).
"""

import json
import shutil
import subprocess

import pytest

from review_ui.catalog import SCRIPT_TEXT
from review_ui.templating import STATIC_DIR

NODE_SCRIPT = """
const input = JSON.parse(process.env.CASES);
globalThis.document = { getElementById: () => ({ textContent: input.catalog }) };
const { collectReviewBody } = await import(input.review_form);
const { visibleParts } = await import(input.general_video);
const { generalLowerThird } = await import(input.overlay_preview);

// A stand-in for the job page's <form>: only what collectReviewBody reads.
// Car 42, passagem 2 and a largada were typed before the box was ticked.
function form(general) {
  return { elements: {
    prova: { value: "Enduro" }, car_number: { value: "42" }, passagem: { value: "2" },
    cut_in_s: { value: "1.5" }, cut_out_s: { value: "" }, show_pass: { checked: true },
    rotation: { value: "0" }, no_audio: { checked: false },
    show_pass_result: { checked: true }, largada_s: { value: "3.2" }, show_clock: { checked: true },
    wait_for_result: { checked: true, disabled: false },
    general_video: { checked: general },
    general_title: { value: "  Entrevista · Diretor de prova  " },
    general_second_line: { value: "" },
    no_lower_third: { checked: false },
  } };
}

console.log(JSON.stringify({
  general_ready: collectReviewBody(form(true), 4, "ready"),
  car_ready: collectReviewBody(form(false), 4, "ready"),
  parts_general: visibleParts(true),
  parts_car: visibleParts(false),
  lower_with_second_line: generalLowerThird({
    title: "Entrevista · Diretor de prova", secondLine: "Organização", prova: "Enduro",
    noLowerThird: false,
  }),
  lower_with_prova: generalLowerThird({
    title: "Largada do Enduro", secondLine: "  ", prova: "Enduro", noLowerThird: false,
  }),
  lower_title_alone: generalLowerThird({
    title: "Entrevista", secondLine: "", prova: "", noLowerThird: false,
  }),
  lower_sem_tarja: generalLowerThird({
    title: "Entrevista", secondLine: "Organização", prova: "Enduro", noLowerThird: true,
  }),
}));
"""


@pytest.fixture(scope="module")
def js_results() -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    cases = {
        "catalog": json.dumps(SCRIPT_TEXT),
        "review_form": (STATIC_DIR / "js" / "review_form.js").as_uri(),
        "general_video": (STATIC_DIR / "js" / "general_video.js").as_uri(),
        "overlay_preview": (STATIC_DIR / "js" / "overlay_preview.js").as_uri(),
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


def test_a_general_video_sends_its_fields_and_none_of_the_cars(js_results):
    # Arrange and act: "Pronto" with the box ticked (js_results ran it in Node).
    body = js_results["general_ready"]

    # Assert: the box, the trimmed title, the emptied second line ("" clears
    # it), "Sem tarja", the prova, the cut and the picture options...
    assert body["general_video"] is True, "the box must be sent ticked"
    assert body["general_title"] == "Entrevista · Diretor de prova", "the title, trimmed"
    assert body["general_second_line"] == "", "an empty second line is sent to clear it"
    assert body["no_lower_third"] is False, "Sem tarja must be sent"
    assert (body["prova"], body["cut_in_s"], body["rotation"]) == ("Enduro", 1.5, 0), (
        "the prova, the cut and the picture options still travel"
    )
    # ...and nothing of a car's video, even typed before the box was ticked.
    for left_out in (
        "car_number",
        "passagem",
        "show_pass",
        "show_pass_result",
        "largada_s",
        "clear_largada",
        "show_clock",
        "wait_for_result",
    ):
        assert left_out not in body, f"{left_out} must not be sent for a general video"


def test_unticked_the_box_is_sent_false_and_the_cars_fields_as_before(js_results):
    # Arrange and act: "Pronto" with the box unticked.
    body = js_results["car_ready"]

    # Assert: a car's video: car, passagem, toggles, largada and the wait.
    assert body["general_video"] is False, "the box must be sent unticked"
    assert (body["car_number"], body["passagem"]) == (42, 2), "the car's fields are sent"
    assert (body["show_pass_result"], body["largada_s"], body["wait_for_result"]) == (
        True,
        3.2,
        True,
    ), "the result, the clock and the wait are sent as before"
    assert "general_title" not in body, "the title is kept, not sent, for a car's video"


def test_ticking_the_box_shows_the_title_fields_and_hides_the_cars(js_results):
    # Assert: ticked, the title's fields and the "prova optional" hint show.
    assert js_results["parts_general"] == {
        "carParts": False,
        "generalFields": True,
        "provaOptionalHint": True,
    }, "a general video hides the car's parts"
    # Unticked, everything is back as for any car's video.
    assert js_results["parts_car"] == {
        "carParts": True,
        "generalFields": False,
        "provaOptionalHint": False,
    }, "a car's video shows the car's parts"


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        # Title and second line: the second line wins over the prova.
        (
            "lower_with_second_line",
            {
                "name": [{"text": "ENTREVISTA · DIRETOR DE PROVA", "kind": "team"}],
                "role": [{"text": "ORGANIZAÇÃO", "muted": False}],
            },
        ),
        # A blank second line: the prova's name in the small pill.
        (
            "lower_with_prova",
            {
                "name": [{"text": "LARGADA DO ENDURO", "kind": "team"}],
                "role": [{"text": "ENDURO", "muted": False}],
            },
        ),
        # Neither: the title alone.
        ("lower_title_alone", {"name": [{"text": "ENTREVISTA", "kind": "team"}], "role": []}),
        # "Sem tarja": no lower third at all.
        ("lower_sem_tarja", None),
    ],
    ids=["second-line", "prova", "title-alone", "sem-tarja"],
)
def test_the_preview_draws_the_general_lower_third_like_the_worker(js_results, case, expected):
    # Assert: no car chip ever; capitals; the small pill's choice as the worker's.
    assert js_results[case] == expected, f"the preview's lower third for {case}"
