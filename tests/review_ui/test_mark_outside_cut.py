"""The job page's warning for a speed or result mark outside the cut (LIVESTACK-75).

What this module is for: the speed mark (AVF) and the result mark
(Suspensão and other provas without a clock) say from which frame a pill
appears, up to the end of the clip. A mark at or after the end of the cut
is never reached: the clip would go out without the speed or the result,
silently. A result mark before the start of the cut shows the result from
the first frame, giving the outcome away. js/mark_outside_cut.js shows a
warning under the mark for each case, from the form's own fields, so it
follows every mark, nudge and cut before a save. It never blocks a save.

What these tests prove:
  * the rule (markAgainstTheCut), on a table of marks against a cut, in
    Node, including the end of the video when no cut-out is set;
  * the wiring: the right paragraph is shown and hidden as the fields
    change, for both marks;
  * the page: both blocks carry their warnings, hidden, in Portuguese, and
    the speed's end mode (no mark) carries none.

What they do not cover: a real browser (there is no browser test setup).
"""

import json
import shutil
import subprocess

import pytest

from review_ui.templating import STATIC_DIR
from tests.review_ui.sample_data import make_job, pass_result
from tests.review_ui.test_avf_speed_page import avf_job
from tests.review_ui.test_speed_before_end_page import before_end_job

NODE_SCRIPT = """
const input = JSON.parse(process.env.CASES);
const { markAgainstTheCut, setupMarkOutsideCut } = await import(input.module);

// --- The rule, on every row of the table. ---
const places = input.rows.map((row) => markAgainstTheCut(row));

// --- The wiring, on a stand-in form with both marks and their warnings. ---
function field(value) { return { value }; }
const fields = {
  cut_in_s: field("1.000"), cut_out_s: field("9.000"),
  speed_mark_s: field("5.000"), result_mark_s: field("5.000"),
};
const warnings = {
  "#pass-speed-after-cut": { hidden: false },
  "#pass-result-after-cut": { hidden: false },
  "#pass-result-before-cut": { hidden: false },
};
const listeners = {};
const form = {
  elements: fields,
  querySelector: (selector) => warnings[selector] ?? null,
  addEventListener: (type, listener) => { (listeners[type] ??= []).push(listener); },
  fire(type) { for (const listener of listeners[type] ?? []) listener({}); },
};
function shown() {
  return Object.fromEntries(Object.entries(warnings).map(([id, el]) => [id, !el.hidden]));
}
setupMarkOutsideCut({ form, duration: 12.0 });
const states = { inside: shown() };
fields.result_mark_s.value = "9.500";
fields.speed_mark_s.value = "9.000";
form.fire("input");
states.bothAfter = shown();
fields.result_mark_s.value = "0.400";
form.fire("input");
states.resultBefore = shown();
fields.cut_out_s.value = "";
fields.speed_mark_s.value = "11.000";
fields.result_mark_s.value = "";
form.fire("input");
states.noCutOutMarkBeforeVideoEnd = shown();

console.log(JSON.stringify({ places, states }));
"""

# Each row: the mark and the cut, and where the rule must place the mark.
# A 12 s video; null = not set.
RULE_ROWS = [
    # Well inside the cut: no warning.
    ({"mark": 5.0, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, None),
    # Exactly on the cut-out: the clip's last frame is before it, so never shown.
    ({"mark": 9.0, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, "after_the_end"),
    # After the cut-out: never shown.
    ({"mark": 9.5, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, "after_the_end"),
    # One millisecond before the cut-out: the last frames show it.
    ({"mark": 8.999, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, None),
    # No cut-out: the clip ends with the video, so 11 s is inside...
    ({"mark": 11.0, "cutIn": 1.0, "cutOut": None, "duration": 12.0}, None),
    # ...and the video's own end is not.
    ({"mark": 12.0, "cutIn": 1.0, "cutOut": None, "duration": 12.0}, "after_the_end"),
    # Before the cut-in: shown from the very first frame.
    ({"mark": 0.4, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, "before_the_start"),
    # On the cut-in's own frame: that is the clip's first frame, fine.
    ({"mark": 1.0, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, None),
    # The float trap: 0.1 + 0.2 is the same frame as 0.3 (compared in microseconds).
    ({"mark": 0.1 + 0.2, "cutIn": 0.3, "cutOut": 9.0, "duration": 12.0}, None),
    # No cut-in: the clip starts at 0, so nothing is before it.
    ({"mark": 0.0, "cutIn": None, "cutOut": 9.0, "duration": 12.0}, None),
    # No mark: nothing to warn about.
    ({"mark": None, "cutIn": 1.0, "cutOut": 9.0, "duration": 12.0}, None),
    # No cut-out and the duration unknown: cannot tell, so no warning.
    ({"mark": 50.0, "cutIn": 1.0, "cutOut": None, "duration": None}, None),
]


@pytest.fixture(scope="module")
def js() -> dict:
    """Everything the Node script printed, as one dict."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    cases = {
        "module": (STATIC_DIR / "js" / "mark_outside_cut.js").as_uri(),
        "rows": [row for row, _expected in RULE_ROWS],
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


@pytest.mark.parametrize("row_number", range(len(RULE_ROWS)))
def test_the_rule_places_the_mark_against_the_cut(js, row_number):
    # Arrange: one row of the table (the script ran them all).
    row, expected = RULE_ROWS[row_number]

    # Act: what the rule said for that row.
    place = js["places"][row_number]

    # Assert: inside (None), after the end, or before the start, as the row says.
    assert place == expected, f"mark {row['mark']} against the cut {row}: expected {expected}"


def test_a_mark_inside_the_cut_hides_every_warning(js):
    # Arrange: both marks at 5 s, the cut 1–9 s (set up in the script; the
    # warnings started shown, so this also proves the first update hides them).

    # Act: the state right after the page set the script up.
    shown = js["states"]["inside"]

    # Assert: no warning is shown.
    assert not any(shown.values()), f"marks inside the cut must not warn: {shown}"


def test_marks_after_the_cut_warn_under_each_mark(js):
    # Arrange: the result mark moved to 9.5 s and the speed's to 9.0 s, the cut ending at 9 s.

    # Act: the state after the form's "input" event.
    shown = js["states"]["bothAfter"]

    # Assert: both after-the-cut warnings are shown, and not the before one.
    assert shown["#pass-speed-after-cut"], "the speed mark at the cut-out must warn"
    assert shown["#pass-result-after-cut"], "the result mark after the cut-out must warn"
    assert not shown["#pass-result-before-cut"], "it is not before the cut"


def test_a_result_mark_before_the_cut_warns_that_it_shows_from_the_start(js):
    # Arrange: the result mark moved to 0.4 s, before the cut-in at 1 s.

    # Act: the state after the form's "input" event.
    shown = js["states"]["resultBefore"]

    # Assert: the before-the-cut warning is shown, the after one hidden.
    assert shown["#pass-result-before-cut"], "a result mark before the cut gives the outcome away"
    assert not shown["#pass-result-after-cut"], "it is not after the cut"


def test_without_a_cut_out_the_video_end_counts_and_an_empty_mark_never_warns(js):
    # Arrange: the cut-out emptied (the clip ends with the 12 s video), the
    # speed mark at 11 s, the result mark emptied.

    # Act: the state after the form's "input" event.
    shown = js["states"]["noCutOutMarkBeforeVideoEnd"]

    # Assert: nothing warns.
    assert not any(shown.values()), f"11 s is inside a 12 s video; no mark, no warning: {shown}"


# --- The page ---


def test_the_result_mark_block_carries_both_warnings_hidden(ui, fake_orchestrator):
    # Arrange: car 14's Suspensão 1 job, the prova in the mark mode.
    fake_orchestrator.add_job(
        make_job(
            "job-result-mark",
            prova="Suspensão 1",
            car_number=14,
            passagem=1,
            pass_result=pass_result(text="Passou · 1 cone", from_mark=True),
        )
    )

    # Act: open the job page.
    html = ui.get("/review/jobs/job-result-mark").text

    # Assert: both warnings are there, hidden until the script shows one, in Portuguese.
    assert 'id="pass-result-after-cut" hidden' in html, "the after-the-cut warning is on the page"
    assert 'id="pass-result-before-cut" hidden' in html, "the before-the-cut warning is on the page"
    assert "o clipe sai sem o resultado" in html, "the after-the-cut words say what goes wrong"
    assert "aparece desde o primeiro quadro" in html, "the before-the-cut words say what goes wrong"


def test_the_end_mode_has_no_result_mark_warnings(ui, fake_orchestrator):
    # Arrange: the same job, the prova showing the result for the last 3 s (no mark).
    fake_orchestrator.add_job(
        make_job(
            "job-result-end",
            prova="Suspensão 1",
            car_number=14,
            passagem=1,
            pass_result=pass_result(text="Passou · 1 cone", seconds_before_end=3.0),
        )
    )

    # Act: open the job page.
    html = ui.get("/review/jobs/job-result-end").text

    # Assert: no mark, so no mark warnings.
    assert "pass-result-after-cut" not in html, "the end mode has no mark to warn about"
    assert "pass-result-before-cut" not in html, "the end mode has no mark to warn about"


def test_the_speed_mark_block_carries_its_after_the_cut_warning(ui, fake_orchestrator):
    # Arrange: car 1's AVF job, the speed from the reviewer's mark.
    fake_orchestrator.add_job(avf_job("job-avf-mark"))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-avf-mark").text

    # Assert: the warning is there, hidden until the script shows it, in Portuguese.
    assert 'id="pass-speed-after-cut" hidden' in html, "the after-the-cut warning is on the page"
    assert "o clipe sai sem a velocidade" in html, "the words say what goes wrong"


def test_the_speeds_end_mode_has_no_mark_warning(ui, fake_orchestrator):
    # Arrange: car 1's AVF job, the speed shown 3 s before the end (no mark).
    fake_orchestrator.add_job(before_end_job("job-avf-end"))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-avf-end").text

    # Assert: no mark, so no mark warning.
    assert "pass-speed-after-cut" not in html, "the end mode has no mark to warn about"
