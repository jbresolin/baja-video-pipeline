"""The page scripts of "Não concluiu" (LIVESTACK-91), in Node.

What this module is for: on the job page, the "Não concluiu" block has a
box ("A passagem não foi concluída") and, while it is ticked, the
"Abandono" mark. The scripts:

* js/player.js sets the mark like the largada: "Marcar" or the a key at
  the current frame, written rounded down to the millisecond, a line on
  the cut bar (#abort-mark), "Limpar". The a key and the line work only
  while the box is ticked;
* js/aborted_run.js puts the class "run-aborted" on the form while the box
  is ticked (the stylesheet then shows the block's details and hides the
  parts that need an official time) and shows "Marque o momento do
  abandono…" while the mark is empty;
* js/mark_outside_cut.js warns when the mark is outside the cut;
* js/review_form.js sends the box and the mark (or clear_abort_mark);
* js/overlay_preview.js draws what the clip will show, by
  abortedRunNow(): the clock running until the mark, then the text in
  its place; without a clock, the text in the result line's place;
* js/pass_clock.js's countAtMark is the same rule as the Python one;
* the Settings form (js/results_config_fields.js) has a field for the
  prova's abort text, written as typed.

What these tests prove: those behaviours, on small stand-ins for the page
(plain objects with only what the scripts read and write).

What they do not cover: a real browser (there is no browser test setup):
the stylesheet hiding and showing the parts is checked only as text
(test_aborted_run_page.py).
"""

import json
import shutil
import subprocess

import pytest

from review_ui.catalog import SCRIPT_TEXT
from review_ui.templating import STATIC_DIR
from shared.pass_clock import count_at_mark
from tests.review_ui.configurator_node import SYNCED_PROVAS, run_node
from tests.shared.test_count_at_mark import COUNT_CASES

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
const { abortedRunNow, asksForTheMark, setupAbortedRun } = await import(input.aborted_run);
const { setupMarkOutsideCut } = await import(input.mark_outside_cut);
const { countAtMark } = await import(input.pass_clock);

// A form field the scripts can read and write; its events reach the form.
function field(value) {
  return {
    value,
    dispatchEvent(event) { this.owner?.fire(event.type, { target: this }); },
  };
}

// The review form, with the block's paragraphs the scripts show and hide.
function reviewForm(fields) {
  const listeners = {};
  const paragraphs = {
    "#pass-abort-no-mark": { hidden: true },
    "#pass-abort-after-cut": { hidden: true },
    "#pass-abort-before-cut": { hidden: true },
  };
  const classes = new Set();
  for (const [name, input] of Object.entries(fields)) {
    input.name = name;
    input.owner = { fire: (type, event) => form.fire(type, event) };
  }
  const form = {
    elements: fields,
    paragraphs,
    classes,
    classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)) },
    querySelectorAll: () => [],
    querySelector: (selector) => paragraphs[selector] ?? null,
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
const line = () => {
  const mark = elements["abort-mark"];
  return { hidden: mark.hidden, left: mark.style.left };
};

// --- Not ticked: the a key does nothing. ---
const box = { checked: false };
const fields = {
  cut_in_s: field("0.500"), cut_out_s: field("9.500"), abort_mark_s: field(""),
  run_aborted: box,
};
const form = reviewForm(fields);
const player = setupPlayer({ video, form, jobElement });
setupAbortedRun({ form });
setupMarkOutsideCut({ form, duration: 10 });
const untickedA = player.handleKey({ key: "a", shiftKey: false });
const unticked = {
  aHandled: untickedA, field: fields.abort_mark_s.value, start: player.abortStart(),
  formClass: form.classes.has("run-aborted"),
  noMarkShown: !form.paragraphs["#pass-abort-no-mark"].hidden,
};

// --- Ticked: the class, the "mark it" hint, then the a key. ---
box.checked = true;
form.fire("change", { target: { name: "run_aborted" } });
const tickedNoMark = {
  formClass: form.classes.has("run-aborted"),
  noMarkShown: !form.paragraphs["#pass-abort-no-mark"].hidden,
  start: player.abortStart(),
};
const tickedA = player.handleKey({ key: "a", shiftKey: false });
const afterA = {
  aHandled: tickedA, field: fields.abort_mark_s.value, start: player.abortStart(),
  line: line(), noMarkShown: !form.paragraphs["#pass-abort-no-mark"].hidden,
};
player.handleKey({ key: "=", shiftKey: false });
const afterNudge = fields.abort_mark_s.value;

// --- The mark outside the cut. ---
fields.abort_mark_s.value = "9.800";
form.fire("input", { target: fields.abort_mark_s });
const afterTheEnd = {
  after: !form.paragraphs["#pass-abort-after-cut"].hidden,
  before: !form.paragraphs["#pass-abort-before-cut"].hidden,
};
fields.abort_mark_s.value = "0.200";
form.fire("input", { target: fields.abort_mark_s });
const beforeTheStart = {
  after: !form.paragraphs["#pass-abort-after-cut"].hidden,
  before: !form.paragraphs["#pass-abort-before-cut"].hidden,
};

// --- "Limpar". ---
const limpar = { closest: (selector) => (selector === "[data-clear-abort-mark]" ? {} : null) };
form.fire("click", { target: limpar });
const afterClear = {
  field: fields.abort_mark_s.value, start: player.abortStart(), line: line(),
  noMarkShown: !form.paragraphs["#pass-abort-no-mark"].hidden,
};

// --- The request body. ---
function body(extra) {
  return collectReviewBody({ elements: {
    prova: { value: "Manobrabilidade" },
    car_number: { value: "26" }, passagem: { value: "2" },
    cut_in_s: { value: "" }, cut_out_s: { value: "" }, show_pass: { checked: true },
    rotation: { value: "0" }, no_audio: { checked: false }, ...extra,
  } }, 3, "save");
}

// --- The preview: largada 1.5 s, the abort mark at 4.25 s, one decimal. ---
const withClock = (now, abortStart = 4.25) =>
  abortedRunNow({ now, abortStart, clockOn: true, largada: 1.5, decimals: 1 });
const withoutClock = (now) =>
  abortedRunNow({ now, abortStart: 4.25, clockOn: false, largada: null, decimals: 0 });
const preview = {
  beforeLargada: withClock(1.0),
  running: withClock(3.0),
  frameBeforeMark: withClock(4.2),
  atMark: withClock(4.25),
  later: withClock(9.0),
  noMarkYet: withClock(9.0, null),
  noClockBefore: withoutClock(4.2),
  noClockAt: withoutClock(4.25),
};

console.log(JSON.stringify({
  unticked, tickedNoMark, afterA, afterNudge, afterTheEnd, beforeTheStart, afterClear,
  ticked: body({ run_aborted: { checked: true }, abort_mark_s: { value: "4.250" } }),
  tickedNoMarkBody: body({ run_aborted: { checked: true }, abort_mark_s: { value: "" } }),
  unticked_body: body({ run_aborted: { checked: false }, abort_mark_s: { value: "4.250" } }),
  noBlock: body({}),
  blockFields: BLOCK_FIELDS,
  asks: [
    asksForTheMark({ aborted: true, mark: null }),
    asksForTheMark({ aborted: true, mark: 4.25 }),
    asksForTheMark({ aborted: false, mark: null }),
  ],
  counts: input.counts.map(([mark, largada, decimals]) => countAtMark(mark, largada, decimals)),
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
        "aborted_run": (scripts / "aborted_run.js").as_uri(),
        "mark_outside_cut": (scripts / "mark_outside_cut.js").as_uri(),
        "pass_clock": (scripts / "pass_clock.js").as_uri(),
        # The shared count table (tests/shared/test_count_at_mark.py): mark, largada, decimals.
        "counts": [list(case.values[:3]) for case in COUNT_CASES],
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


# --- The box and the mark ---


def test_while_the_box_is_unticked_the_a_key_marks_nothing(js):
    # Arrange: the block on the page, the box not ticked (done in the script).

    # Act: the script pressed a.
    state = js["unticked"]

    # Assert: not a shortcut then, nothing written, the form not in the abort mode.
    assert state["aHandled"] is False, "a run like any other has no abort mark to set"
    assert state["field"] == "", "the field stays empty"
    assert state["start"] is None, "and the preview draws no abort text"
    assert state["formClass"] is False, "the parts needing an official time stay shown"
    assert state["noMarkShown"] is False, "no 'mark it' hint while unticked"


def test_ticking_the_box_switches_the_form_and_asks_for_the_mark(js):
    # Arrange: the box ticked, the mark still empty (done in the script).

    # Act: read the form's state.
    state = js["tickedNoMark"]

    # Assert: the form is in the abort mode and the hint asks for the mark.
    assert state["formClass"] is True, "the form gets the class 'run-aborted'"
    assert state["noMarkShown"] is True, "'Marque o momento do abandono…' is shown"
    assert state["start"] is None, "no mark yet"


def test_the_a_key_marks_the_current_frame_rounded_down(js):
    # Arrange: the box ticked, the video paused at 6.2333… s.

    # Act: the script pressed a.
    state = js["afterA"]

    # Assert: written rounded DOWN to the millisecond, the line drawn, the hint gone.
    assert state["aHandled"] is True, "a is the shortcut while ticked"
    assert state["field"] == "6.233", "rounded down, so the marked frame shows the text"
    assert state["start"] == 6.233, "the preview's text starts there"
    assert state["line"] == {"hidden": False, "left": "62.33%"}, "the line at 6.233 s of 10 s"
    assert state["noMarkShown"] is False, "the hint goes once marked"


def test_the_nudge_keys_move_the_abort_mark_by_a_frame(js):
    # Arrange: the abort mark at 6.233 s, the active mark after a.

    # Act: the script pressed "=".
    value = js["afterNudge"]

    # Assert: one 30 fps frame later, still rounded down.
    assert value == "6.266", "= must move the abort mark one frame later"


def test_a_mark_outside_the_cut_warns(js):
    # Arrange: the cut 0.5–9.5 s; the mark moved to 9.8 s, then to 0.2 s.

    # Act: read which warning showed each time.
    after, before = js["afterTheEnd"], js["beforeTheStart"]

    # Assert: the right warning, alone, each time.
    assert after == {"after": True, "before": False}, "9.8 s is never reached by the clip"
    assert before == {"after": False, "before": True}, "0.2 s shows the text from frame one"


def test_limpar_removes_the_mark(js):
    # Arrange: the mark set, then "Limpar" clicked (done in the script).

    # Act: read the state after the click.
    state = js["afterClear"]

    # Assert: empty field, no line, and the hint asks for the mark again.
    assert state["field"] == "", "the field is emptied"
    assert state["start"] is None, "no text in the preview"
    assert state["line"]["hidden"] is True, "no line on the cut bar"
    assert state["noMarkShown"] is True, "the box is still ticked, so the hint is back"


def test_the_hint_rule(js):
    # Arrange: three cases: ticked and empty, ticked and marked, unticked.

    # Act: the rule's answers (worked out in the script).
    ticked_empty, ticked_marked, unticked = js["asks"]

    # Assert: only ticked and empty asks for the mark.
    assert (ticked_empty, ticked_marked, unticked) == (True, False, False)


# --- The request body ---


def test_the_body_carries_the_box_and_the_mark(js):
    # Arrange + act: the bodies the script built.
    ticked, no_mark = js["ticked"], js["tickedNoMarkBody"]

    # Assert: the box and the mark; an empty mark is sent as "remove it".
    assert (ticked["run_aborted"], ticked["abort_mark_s"]) == (True, 4.25), "both are sent"
    assert "clear_abort_mark" not in ticked, "nothing to clear when marked"
    assert no_mark["clear_abort_mark"] is True, "an empty field removes the mark"
    assert "abort_mark_s" not in no_mark, "and sends no value"


def test_unticking_is_sent_too(js):
    # Arrange + act: the box unticked with a mark in the field.
    body = js["unticked_body"]

    # Assert: false is sent (the mark is kept, the orchestrator ignores it then).
    assert body["run_aborted"] is False, "unticking must reach the orchestrator"


def test_a_page_without_the_block_sends_neither(js):
    # Arrange + act: a prova that does not offer it (no block on the page).
    body = js["noBlock"]

    # Assert: left out, so the saved values are kept.
    assert "run_aborted" not in body and "abort_mark_s" not in body, "left out = keep"
    assert "clear_abort_mark" not in body, "and nothing is removed"


def test_the_blocks_fields_are_carried_over_when_the_prova_changes(js):
    # Arrange + act: the fields js/pass_blocks.js keeps when a block is redrawn.
    fields = js["blockFields"]

    # Assert: the box and the mark are among them.
    assert {"run_aborted", "abort_mark_s"} <= set(fields), "typed values survive a redraw"


# --- The overlay preview ---


# Each row: the moment, what the preview shows, and why the row exists.
PREVIEW_ROWS = [
    # Before the largada: nothing in the corner.
    ("beforeLargada", {"clockText": None, "textInClockPlace": False, "textInResultPlace": False}),
    # Running: 3.0 − 1.5 = 1.5 s.
    ("running", {"clockText": "1,5", "textInClockPlace": False, "textInResultPlace": False}),
    # The frame before the mark: still the clock, on the count it stops on.
    (
        "frameBeforeMark",
        {"clockText": "2,7", "textInClockPlace": False, "textInResultPlace": False},
    ),
    # On the mark: the text, no clock.
    ("atMark", {"clockText": None, "textInClockPlace": True, "textInResultPlace": False}),
    # To the end of the clip.
    ("later", {"clockText": None, "textInClockPlace": True, "textInResultPlace": False}),
    # No mark yet: the clock just runs (the job cannot be rendered yet).
    ("noMarkYet", {"clockText": "7,5", "textInClockPlace": False, "textInResultPlace": False}),
    # No clock: nothing before the mark...
    ("noClockBefore", {"clockText": None, "textInClockPlace": False, "textInResultPlace": False}),
    # ...and the text in the result line's place from it.
    ("noClockAt", {"clockText": None, "textInClockPlace": False, "textInResultPlace": True}),
]


@pytest.mark.parametrize(("moment", "expected"), PREVIEW_ROWS)
def test_the_preview_follows_the_clips_timeline(js, moment, expected):
    # Arrange: largada 1.5 s, abort mark 4.25 s, one decimal (in the script).

    # Act: what the preview draws at that moment.
    shown = js["preview"][moment]

    # Assert: as the row says, like the clip.
    assert shown == expected, f"at '{moment}' the preview must show {expected}"


def test_the_count_rule_is_the_same_in_javascript_and_python(js):
    # Arrange: the shared table of marks (tests/shared/test_count_at_mark.py).
    expected = [count_at_mark(*case.values[:3]) for case in COUNT_CASES]

    # Act: the JavaScript counts (worked out in the script).
    counted = js["counts"]

    # Assert: the same count for every row.
    assert counted == expected, "the preview's clock must stop where the clip's does"


# --- The Settings form's field ---

CONFIGURATOR_SCRIPT = """
const fields = await import(`${scripts}/results_config_fields.js`);
const model = await import(`${scripts}/results_config_model.js`);
const context = {
  provas: input.provas, configuredIds: new Set(["MAN"]), tables: null, columnsByTable: {},
};
function abortField(entry) {
  const card = fields.provaCard("MAN", entry, context);
  return card.sections[0].fields.find((field) => field.path === "provas.MAN.abort_text");
}
const document = { provas: { MAN: { clock: { column: "Tempo" } } } };
const untouched = abortField(document.provas.MAN);
const typed = model.withFieldInput(document, untouched.segments, "Não concluiu", untouched.write);
const retyped = model.withFieldInput(document, untouched.segments, "NÃO CONCLUIU", untouched.write);
console.log(JSON.stringify({
  untouched: { value: untouched.value, control: untouched.control },
  typed: typed.provas.MAN,
  retyped: retyped.provas.MAN,
  shownAfter: abortField(typed.provas.MAN).value,
  onlyInJson: model.provaKeysOnlyInJson(typed.provas.MAN),
}));
"""


@pytest.fixture(scope="module")
def form() -> dict:
    """What the configurator's scripts said about the abort text field."""
    return run_node(CONFIGURATOR_SCRIPT, {"provas": SYNCED_PROVAS})


def test_the_form_shows_the_default_text_until_one_is_typed(form):
    # Arrange + act: Manobrabilidade's card, its JSON without abort_text.
    field = form["untouched"]

    # Assert: a text field showing the default.
    assert field == {"value": "NÃO CONCLUIU", "control": "text"}, "the default is shown"


def test_a_typed_text_is_written_as_typed_and_read_back(form):
    # Arrange + act: "Não concluiu" typed in the field (in the script).
    written, shown = form["typed"], form["shownAfter"]

    # Assert: in the JSON exactly so, and the form shows it back (the round trip).
    assert written["abort_text"] == "Não concluiu", "written as typed, lowercase kept"
    assert shown == "Não concluiu", "and read back into the field"
    assert form["onlyInJson"] == [], "the form knows the key: it is not 'only in the JSON'"


def test_retyping_the_default_adds_no_key(form):
    # Arrange + act: the default typed again in a JSON without the key.
    written = form["retyped"]

    # Assert: nothing added: the JSON says no more than the admin wrote.
    assert "abort_text" not in written, "re-entering what the form shows must not add a key"
