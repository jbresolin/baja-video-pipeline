"""The page scripts for the result line from a mark or the clip's end (LIVESTACK-75), in Node.

What this module is for: for a prova without a clock, the job page's
"Resultado da passagem" block may now say when the result appears.

* The mark mode: the block has a "Resultado" mark field (result_mark_s).
  js/player.js sets it like the largada: "Marcar" or the r key at the
  current frame, written rounded down to the millisecond, a line on the
  cut bar (#result-mark), "Limpar". While the field is empty the block
  says the result is on the whole clip (#pass-result-no-mark).
* The end mode: no mark field; the block carries N in
  data-result-seconds-before-end, and the line on the cut bar is drawn at
  the cut-out minus N, following the cut-out. The r key marks nothing.
* player.resultStart() is where the result starts (null = the whole
  clip), and js/overlay_preview.js's resultShownNow() decides from it
  whether the preview shows the result at a moment, before a save.
* js/review_form.js sends the mark (or clear_result_mark when empty).
* A general video ("Vídeo geral" ticked) has no result: no line, r
  marks nothing.

What these tests prove: those behaviours, on small stand-ins for the page
(plain objects with only what the scripts read and write). The rule for
the end mode is checked against the shared vectors in
tests/shared/test_speed_before_end_rule.py.

What they do not cover: a real browser (there is no browser test setup);
the speed's marks (test_avf_speed_js.py, test_speed_before_end_js.py).
"""

import json
import shutil
import subprocess

import pytest

from review_ui.catalog import SCRIPT_TEXT
from review_ui.templating import STATIC_DIR

NODE_SCRIPT = """
const input = JSON.parse(process.env.CASES);

// --- Stand-ins for the page: every element the player looks up. ---
const elements = {};
function fakeElement() {
  return {
    hidden: true, textContent: input.catalog, style: {}, dataset: {}, title: "",
    classList: { toggle() {} }, addEventListener() {}, setAttribute() {},
    getBoundingClientRect: () => ({ left: 0, width: 100 }),
    setPointerCapture() {}, hasPointerCapture: () => false,
  };
}
globalThis.document = {
  getElementById: (id) => (elements[id] ??= fakeElement()),
  querySelector: () => fakeElement(),
};

const { setupPlayer } = await import(input.player);
const { collectReviewBody } = await import(input.review_form);
const { BLOCK_FIELDS } = await import(input.pass_blocks);
const { resultShownNow } = await import(input.overlay_preview);

// A form field the scripts can read and write; its events reach the form.
function field(value) {
  return {
    value,
    dispatchEvent(event) { this.owner?.fire(event.type, { target: this }); },
  };
}

// The review form. `resultBlock` is the result block, found by the attribute
// that carries N; null = no such block (the mark mode, or no mode).
function reviewForm(fields, resultBlock = null) {
  const listeners = {};
  for (const [name, input] of Object.entries(fields)) {
    input.name = name;
    input.owner = { fire: (type, event) => form.fire(type, event) };
  }
  const form = {
    elements: fields,
    querySelectorAll: () => [],
    querySelector: (selector) =>
      selector === "[data-result-seconds-before-end]" ? resultBlock : null,
    addEventListener: (type, listener) => { (listeners[type] ??= []).push(listener); },
    fire(type, event = {}) { for (const listener of listeners[type] ?? []) listener(event); },
  };
  return form;
}

// A 10 s video, paused on the frame at 6.2333… s of a 30 fps proxy.
const video = {
  currentTime: 6.233333333333333, duration: 10, paused: true,
  addEventListener() {}, pause() {}, play() {},
};
const jobElement = { dataset: { frameRate: "30", duration: "10" } };
// The line on the cut bar, and the "Sem marca de resultado" hint.
const line = () => {
  const mark = elements["result-mark"];
  return { hidden: mark.hidden, left: mark.style.left };
};
const noMarkHint = () => elements["pass-result-no-mark"].hidden;

// --- Mark mode: the result mark field, empty at first. ---
const markFields = {
  cut_in_s: field("0.500"), cut_out_s: field("9.500"), result_mark_s: field(""),
};
const markForm = reviewForm(markFields);
const markPlayer = setupPlayer({ video, form: markForm, jobElement });
const beforeMarking = { start: markPlayer.resultStart(), line: line(), hintHidden: noMarkHint() };
// The reviewer presses r on the frame at 6.2333 s.
const rHandled = markPlayer.handleKey({ key: "r", shiftKey: false });
const afterR = {
  field: markFields.result_mark_s.value, start: markPlayer.resultStart(),
  line: line(), hintHidden: noMarkHint(),
};
// "=" nudges the mark one frame later (r made it the active mark).
markPlayer.handleKey({ key: "=", shiftKey: false });
const afterNudge = markFields.result_mark_s.value;
// "Limpar".
const limpar = { closest: (selector) => (selector === "[data-clear-result-mark]" ? {} : null) };
markForm.fire("click", { target: limpar });
const afterClear = {
  field: markFields.result_mark_s.value, start: markPlayer.resultStart(),
  line: line(), hintHidden: noMarkHint(),
};

// --- End mode: N = 3, no mark field. ---
const endFields = { cut_in_s: field("0.500"), cut_out_s: field("9.500") };
const endForm = reviewForm(endFields, { dataset: { resultSecondsBeforeEnd: "3.0" } });
const endPlayer = setupPlayer({ video, form: endForm, jobElement });
const endStart = { start: endPlayer.resultStart(), line: line() };
const rInEndMode = endPlayer.handleKey({ key: "r", shiftKey: false });
endFields.cut_out_s.value = "8.250";
endFields.cut_out_s.dispatchEvent({ type: "input" });
const endAfterCutOut = { start: endPlayer.resultStart(), line: line() };

// --- No mode: neither the field nor N. ---
const plainForm = reviewForm({ cut_in_s: field("0.500"), cut_out_s: field("9.500") });
const plainPlayer = setupPlayer({ video, form: plainForm, jobElement });
const plain = {
  start: plainPlayer.resultStart(), line: line(),
  rHandled: plainPlayer.handleKey({ key: "r", shiftKey: false }),
};

// --- A general video: the mark field is there (hidden), the box ticked. ---
const generalFields = {
  cut_in_s: field("0.500"), cut_out_s: field("9.500"), result_mark_s: field("6.200"),
  general_video: { checked: true },
};
const generalForm = reviewForm(generalFields);
const generalPlayer = setupPlayer({ video, form: generalForm, jobElement });
const general = {
  start: generalPlayer.resultStart(), line: line(),
  rHandled: generalPlayer.handleKey({ key: "r", shiftKey: false }),
  field: generalFields.result_mark_s.value,
};

// --- The request body. ---
function body(extra) {
  return collectReviewBody({ elements: {
    prova: { value: "Suspensão 1" },
    car_number: { value: "14" }, passagem: { value: "1" },
    cut_in_s: { value: "" }, cut_out_s: { value: "" }, show_pass: { checked: true },
    rotation: { value: "0" }, no_audio: { checked: false }, ...extra,
  } }, 3, "save");
}

// --- The preview's decision, at frames around a start of 6.233 s. ---
const preview = {
  wholeClip: resultShownNow({ now: 1.0, clock: null, largada: null, resultStart: null }),
  frameBefore: resultShownNow({ now: 6.2, clock: null, largada: null, resultStart: 6.233 }),
  atStart: resultShownNow({ now: 6.233, clock: null, largada: null, resultStart: 6.233 }),
  afterStart: resultShownNow({ now: 9.0, clock: null, largada: null, resultStart: 6.233 }),
  // With a clock (66,0 s from a largada at 1 s) the freeze decides, not the start.
  clockRunning: resultShownNow({
    now: 30.0, clock: { official_units: 660, decimals: 1 }, largada: 1.0, resultStart: null,
  }),
};

console.log(JSON.stringify({
  beforeMarking, rHandled, afterR, afterNudge, afterClear,
  endStart, rInEndMode, endAfterCutOut, plain, general,
  marked: body({ result_mark_s: { value: "6.233" } }),
  cleared: body({ result_mark_s: { value: "" } }),
  withoutField: body({}),
  blockFields: BLOCK_FIELDS,
  preview,
}));
"""


@pytest.fixture(scope="module")
def js() -> dict:
    """Everything the Node script printed, as one dict."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    scripts = STATIC_DIR / "js"
    cases = {
        "catalog": json.dumps(SCRIPT_TEXT),
        "player": (scripts / "player.js").as_uri(),
        "review_form": (scripts / "review_form.js").as_uri(),
        "pass_blocks": (scripts / "pass_blocks.js").as_uri(),
        "overlay_preview": (scripts / "overlay_preview.js").as_uri(),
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


# --- The mark mode ---


def test_before_marking_the_result_is_on_the_whole_clip(js):
    # Arrange: the mark mode's block with an empty mark field (done in the script).

    # Act: read the start, the line and the hint when the player set up.
    state = js["beforeMarking"]

    # Assert: no start, no line, and the hint says the whole clip.
    assert state["start"] is None, "no mark: the whole clip"
    assert state["line"]["hidden"] is True, "no line on the cut bar"
    assert state["hintHidden"] is False, "'Sem marca de resultado…' must be shown"


def test_the_r_key_marks_the_current_frame_rounded_down(js):
    # Arrange: the video paused at 6.2333… s (a 30 fps frame).

    # Act: the script pressed r.
    handled, state = js["rHandled"], js["afterR"]

    # Assert: a shortcut; the field rounded DOWN to the millisecond, so the
    # marked frame (at 6.2333 s) is at or after the mark and shows the result.
    assert handled is True, "r must be a shortcut when the mark field is there"
    assert state["field"] == "6.233", "written rounded down to the millisecond"
    assert state["start"] == 6.233, "the result starts at the mark"
    assert state["line"] == {"hidden": False, "left": "62.33%"}, "the line at 6.233 s of 10 s"
    assert state["hintHidden"] is True, "the 'no mark' hint goes once marked"


def test_the_nudge_keys_move_the_result_mark_by_a_frame(js):
    # Arrange: the mark at 6.233 s, the active mark after r.

    # Act: the script pressed "=".
    value = js["afterNudge"]

    # Assert: one 30 fps frame later, still rounded down: 6.2663… → 6.266.
    assert value == "6.266", "= must move the result mark one frame later"


def test_limpar_removes_the_mark_and_brings_back_the_whole_clip(js):
    # Arrange: the mark set, then "Limpar" clicked (done in the script).

    # Act: read the state after the click.
    state = js["afterClear"]

    # Assert: field empty, no start, no line, the hint back.
    assert state["field"] == "", "the field is emptied"
    assert state["start"] is None, "the whole clip again"
    assert state["line"]["hidden"] is True, "the line goes"
    assert state["hintHidden"] is False, "and the hint comes back"


# --- The end mode ---


def test_in_the_end_mode_the_line_is_n_seconds_before_the_cut_out(js):
    # Arrange: N = 3, the clip cut 0.5–9.5 s in a 10 s video.

    # Act: read the start and the line when the player set up.
    state = js["endStart"]

    # Assert: 9.5 − 3 = 6.5 s, at 65 % of the bar.
    assert state["start"] == 6.5, "the result starts 3 s before the cut-out"
    assert state["line"] == {"hidden": False, "left": "65%"}, "the line at the computed start"


def test_in_the_end_mode_the_line_follows_the_cut_out_and_r_marks_nothing(js):
    # Arrange: the cut-out moved to 8.25 s (done in the script), r pressed before.

    # Act: read the state.
    state, r_handled = js["endAfterCutOut"], js["rInEndMode"]

    # Assert: 8.25 − 3 = 5.25 s; and r was not a shortcut.
    assert state["start"] == 5.25, "the start must follow the cut-out"
    assert state["line"]["left"] == "52.5%", "and so must the line"
    assert r_handled is False, "r has no mark to set in the end mode"


# --- No mode, and a general video ---


def test_without_a_mode_there_is_no_line_and_no_r(js):
    # Arrange: a result block with neither a mark field nor N.

    # Act: read the state.
    state = js["plain"]

    # Assert: the whole clip, no line, r not a shortcut.
    assert state["start"] is None, "the whole clip"
    assert state["line"]["hidden"] is True, "no line"
    assert state["rHandled"] is False, "r marks nothing"


def test_a_general_video_has_no_result_line_and_r_marks_nothing(js):
    # Arrange: "Vídeo geral" ticked, a hidden mark field still holding 6.2 s.

    # Act: read the state after r was pressed.
    state = js["general"]

    # Assert: no start or line, and the hidden field untouched.
    assert state["start"] is None, "a general video has no result"
    assert state["line"]["hidden"] is True, "so no line on the cut bar"
    assert state["rHandled"] is False, "r must not mark a hidden field"
    assert state["field"] == "6.200", "the field keeps its value"


# --- What the form sends, and the live blocks ---


def test_the_form_sends_the_mark_or_clears_it(js):
    # Arrange: the same form with the mark set, emptied, or no mark field.

    # Act: the bodies built by the script.
    marked, cleared, without = js["marked"], js["cleared"], js["withoutField"]

    # Assert: the mark as a number; empty = clear; no field = nothing said.
    assert marked["result_mark_s"] == 6.233, "a set mark is sent as seconds"
    assert "clear_result_mark" not in marked, "and not cleared"
    assert cleared.get("clear_result_mark") is True, "an empty field removes the mark"
    assert "result_mark_s" not in cleared, "with no value sent"
    assert "result_mark_s" not in without and "clear_result_mark" not in without, (
        "a prova without the mark says nothing about it (the stored one stays)"
    )


def test_a_mark_typed_before_the_block_is_swapped_is_kept(js):
    # Arrange: the fields js/pass_blocks.js carries over when a block comes back.

    # Act: read the list.
    fields = js["blockFields"]

    # Assert: the result mark is one of them, like the largada.
    assert "result_mark_s" in fields, "a mark set on the page must survive a block swap"


# --- The overlay preview ---


# Each row: the moment, and what the preview must show, and why the row exists.
PREVIEW_CASES = [
    # No start: the result on the whole cut, as before.
    pytest.param("wholeClip", True, id="no-start-whole-clip"),
    # The frame before the start: not yet.
    pytest.param("frameBefore", False, id="frame-before-the-start"),
    # Exactly at the start: shown (the clip's rule).
    pytest.param("atStart", True, id="at-the-start"),
    # Later: still shown, to the end of the clip.
    pytest.param("afterStart", True, id="after-the-start"),
    # With a running clock, the freeze decides (66,0 s from 1 s): not yet at 30 s.
    pytest.param("clockRunning", False, id="clock-decides"),
]


@pytest.mark.parametrize(("moment", "shown"), PREVIEW_CASES)
def test_the_preview_shows_the_result_from_its_start(js, moment, shown):
    # Arrange: the moments computed in the script.

    # Act: read the decision for this moment.
    decision = js["preview"][moment]

    # Assert: the preview follows the clip's rule.
    assert decision is shown, f"at {moment} the preview must {'' if shown else 'not '}show it"
