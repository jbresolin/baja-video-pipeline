""" "Ver clipe" while the job page stays open: the page script, run in Node.

What this module is for: js/clip_preview_refresh.js decides what the job
page does with the "Ver clipe" box its poll brings back. The bug it fixes:
a page opened before a clip's preview reached the server said "A prévia
está sendo feita…" for as long as it stayed open, because the poll never
looked at the box (2026-12-19).

What these tests prove, one case each:
  * nothing changed: nothing happens;
  * the box is closed: the fresh box replaces it at once (only its title
    line can change, so nothing below it moves);
  * the box is open: its contents stay, and its one note line says a newer
    preview came, with "Mostrar"; clicking it swaps the box, still open;
  * the preview is playing: nothing happens until it is paused.

What they do not cover: a real browser (there is no browser test setup).
The elements below are small stand-ins with just what the script touches.
The server side is in test_clip_preview_refresh_pages.py.
"""

import json
import shutil
import subprocess

import pytest

from review_ui.catalog import SCRIPT_TEXT, text
from review_ui.templating import STATIC_DIR

# Stand-ins for the page: a "Ver clipe" box (a <details>) with an optional
# <video> and its one note line, and a document that makes text and buttons.
NODE_SCRIPT = """
const input = JSON.parse(process.env.CASES);

function makeNote() {
  return { children: [], replaceChildren(...nodes) { this.children = nodes; } };
}
function makeBox(key, { open = false, playing = null } = {}) {
  const [state, version] = key.split(":");
  const box = {
    dataset: { previewKey: key, previewState: state, previewVersion: version },
    open,
    note: makeNote(),
    video: playing === null ? null : { paused: !playing },
    replacedBy: null,
    querySelector(selector) {
      if (selector === "video") return this.video;
      if (selector === "[data-preview-note]") return this.note;
      return null;
    },
    replaceWith(other) { this.replacedBy = other; },
  };
  return box;
}
globalThis.document = {
  getElementById: (id) => (id === "ui-text" ? { textContent: input.catalog } : null),
  createTextNode: (words) => ({ words }),
  createElement: () => ({
    listeners: {},
    addEventListener(name, handler) { this.listeners[name] = handler; },
  }),
};

const { refreshClipPreview, previewRefreshAction } = await import(input.script);
const setUp = [];
const remember = (box) => setUp.push(box.dataset.previewKey);
const results = {};

// 1. Nothing changed.
{
  const current = makeBox("ready:1");
  results.unchanged = refreshClipPreview(current, makeBox("ready:1"), remember);
}
// 2. Closed box, the preview of version 2 arrived.
{
  const current = makeBox("making:2");
  const fresh = makeBox("ready:2");
  results.closed = {
    action: refreshClipPreview(current, fresh, remember),
    replaced_by_fresh: current.replacedBy === fresh,
    fresh_still_closed: fresh.open === false,
  };
}
// 3. Open box: offer, then click "Mostrar".
{
  const current = makeBox("making:2", { open: true });
  const fresh = makeBox("ready:2");
  const action = refreshClipPreview(current, fresh, remember);
  const [words, button] = current.note.children;
  const replacedBeforeClick = current.replacedBy !== null;
  const pollAgain = refreshClipPreview(current, makeBox("ready:2"), remember);
  button.listeners.click();
  results.open = {
    action,
    words: words.words,
    button: button.textContent,
    replaced_before_click: replacedBeforeClick,
    poll_again: pollAgain,
    replaced_after_click: current.replacedBy === fresh,
    fresh_opened: fresh.open === true,
  };
}
// 4. Playing: wait.
{
  const current = makeBox("ready:1", { open: true, playing: true });
  results.playing = {
    action: refreshClipPreview(current, makeBox("ready:2"), remember),
    replaced: current.replacedBy !== null,
    note_untouched: current.note.children.length === 0,
  };
}
// 5. An open box whose preview went away (evicted): the general words.
{
  const current = makeBox("ready:1", { open: true, playing: false });
  refreshClipPreview(current, makeBox("evicted:1"), remember);
  results.evicted_words = current.note.children[0].words;
}
// 6. No box on the page or in the poll (no clip yet): nothing.
results.no_box = [
  refreshClipPreview(null, makeBox("ready:1"), remember),
  refreshClipPreview(makeBox("ready:1"), null, remember),
];
results.set_up = setUp;
results.closed_playing_check = previewRefreshAction({
  currentKey: "ready:1", freshKey: "ready:2", isOpen: false, isPlaying: true,
});
console.log(JSON.stringify(results));
"""


@pytest.fixture(scope="module")
def js() -> dict:
    """What the script did in each case above (one Node run)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    cases = {
        "catalog": json.dumps(SCRIPT_TEXT),
        "script": (STATIC_DIR / "js" / "clip_preview_refresh.js").as_uri(),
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


def test_when_nothing_changed_nothing_happens(js):
    # Arrange: the poll brought the same preview the page shows (built in Node).

    # Act: what the script did.
    action = js["unchanged"]

    # Assert: nothing, so the page does not flicker every few seconds.
    assert action == "none", "an unchanged box must be left alone"


def test_a_closed_box_is_replaced_at_once(js):
    # Arrange: the page said "being made"; the poll brought the ready preview.

    # Act: what the script did with the closed box.
    closed = js["closed"]

    # Assert: swapped for the fresh box, and still closed (only the one-line
    # title can change, so nothing below it moves).
    assert closed["action"] == "swap", "a closed box must be updated at once"
    assert closed["replaced_by_fresh"], "the fresh box must take its place"
    assert closed["fresh_still_closed"], "the box must stay closed"


def test_an_open_box_offers_the_new_preview_and_swaps_only_on_click(js):
    # Arrange: the reviewer had opened the box while it said "being made".

    # Act: what the script did, before and after "Mostrar" is clicked.
    opened = js["open"]

    # Assert: the note line says the preview of version 2 came, with a button.
    assert opened["action"] == "offer", "an open box must not change by itself"
    assert opened["words"] == text("script.clip_preview.arrived", version="2") + " ", (
        "the note must name the version that arrived"
    )
    assert opened["button"] == text("script.clip_preview.show"), "the button must say 'Mostrar'"
    # Nothing else changed until the click, and the next poll does not
    # rebuild the offer every few seconds.
    assert not opened["replaced_before_click"], "the box must stay until the click"
    assert opened["poll_again"] == "none", "the offer must not be rebuilt on every poll"
    # The click is the reviewer's command: the new box, still open.
    assert opened["replaced_after_click"], "'Mostrar' must swap the box"
    assert opened["fresh_opened"], "the new box must be open, as the old one was"


def test_a_playing_preview_is_never_interrupted(js):
    # Arrange: the reviewer is watching version 1 when version 2's preview arrives.

    # Act: what the script did.
    playing = js["playing"]

    # Assert: nothing at all until the video is paused.
    assert playing["action"] == "wait", "a playing preview must not be touched"
    assert not playing["replaced"], "the box must not be swapped"
    assert playing["note_untouched"], "not even the note line changes"
    assert js["closed_playing_check"] == "wait", "playing wins even if the box were closed"


def test_an_open_box_whose_preview_went_away_says_so_in_general_words(js):
    # Arrange: the preview was deleted to free the server's disk.

    # Act: the note line's words.
    words = js["evicted_words"]

    # Assert: the general sentence, not "a preview arrived".
    assert words == text("script.clip_preview.changed") + " ", "the general words for any change"


def test_a_page_or_poll_without_the_box_is_left_alone(js):
    # Arrange: a video with no clip yet has no "Ver clipe" box.

    # Act: what the script did with a missing box on either side.
    actions = js["no_box"]

    # Assert: nothing; a box appearing out of nowhere would move the page
    # (the job's own change brings the "reload" banner instead).
    assert actions == ["none", "none"], "no box on one side means no change"


def test_the_listen_switch_is_set_up_on_every_box_put_on_the_page(js):
    # Arrange: the cases above swapped twice (closed box, and "Mostrar").

    # Act: which boxes were handed to the set-up function.
    set_up = js["set_up"]

    # Assert: both swapped-in boxes, so "Ouvir: resultado / original" works on them.
    assert set_up == ["ready:2", "ready:2"], "every swapped-in box must be set up"
