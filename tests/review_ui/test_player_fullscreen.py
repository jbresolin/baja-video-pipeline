"""The job page's player in fullscreen, with the overlay preview on it (LIVESTACK-76).

What this module is for: the job page draws the overlay preview as a layer
over the <video>. The browser's own fullscreen (its button, a double-click)
puts only the <video> in fullscreen, so the layer disappears; João uses
Firefox, where the video's own fullscreen button cannot be hidden. So the
page puts its own container in fullscreen instead: the picture, the
overlay layer and the page's control bar (#player-frame). js/player_fullscreen.js:
  * a fullscreen button in the page's control bar, and the `f` key;
  * when the video alone goes fullscreen anyway (document.fullscreenElement
    is the <video>), it leaves that fullscreen and puts the container in
    fullscreen instead, at once; if the browser refuses, a note says to use
    the button or `f`;
  * a double-click on the picture opens (or leaves) the container's
    fullscreen itself, so the browser's double-click is not needed;
  * where the browser supports it, the video's own fullscreen button is
    hidden (controlsList="nofullscreen"; not in Firefox, hence the swap).
In fullscreen the overlay layer is placed from the video's size as on the
page (js/overlay_preview.js follows the video's resizes), and the marks'
keys keep working because they are read on the document; Esc leaves.

What these tests prove: the decisions, in Node, on stand-ins for the
document, the video, the container and the button (the repo's way of
testing page scripts); and that the job page carries the container, the
button, the attribute and the `f` line in the shortcuts box, in pt-BR.

What they do not cover: a real browser's fullscreen (there is no browser
test setup); whether Firefox lets the page re-enter fullscreen right after
leaving the video's (if not, the note is shown; see design §46).
"""

import json
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from review_ui.catalog import SCRIPT_TEXT
from review_ui.templating import STATIC_DIR
from tests.review_ui.sample_data import make_job

NODE_SCRIPT = r"""
const input = JSON.parse(process.env.CASES);
// text.js reads the pt-BR catalog from the page; here it is handed in.
globalThis.document = {
  getElementById: (id) => (id === "ui-text" ? { textContent: input.catalog } : null),
};
const { setupPlayerFullscreen } = await import(input.module);

// A stand-in document: a stack of fullscreen elements, like the browser's.
function makeDocument() {
  const listeners = {};
  return {
    stack: [],
    exitCalls: 0,
    get fullscreenElement() { return this.stack.at(-1) ?? null; },
    async exitFullscreen() {
      this.exitCalls += 1;
      this.stack.pop();
      this.fire("fullscreenchange");
    },
    addEventListener(type, listener) { (listeners[type] ??= []).push(listener); },
    fire(type) { for (const listener of listeners[type] ?? []) listener({}); },
  };
}

// A stand-in element that can go fullscreen in `doc` (or refuse to).
function makeElement(doc, name) {
  const listeners = {};
  const attributes = {};
  return {
    name,
    hidden: false,
    title: "",
    refuse: false,
    requestCalls: 0,
    async requestFullscreen() {
      this.requestCalls += 1;
      if (this.refuse) throw new TypeError("Request for fullscreen was denied");
      doc.stack.push(this);
      doc.fire("fullscreenchange");
    },
    setAttribute(key, value) { attributes[key] = String(value); },
    getAttribute: (key) => attributes[key] ?? null,
    addEventListener(type, listener) { (listeners[type] ??= []).push(listener); },
    fire(type, event = {}) { for (const listener of listeners[type] ?? []) listener(event); },
  };
}

// Lets the promises the page started finish (fullscreen requests are async).
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

// One page: document, video, container and button, set up like job.js does.
function makePage({ video = {}, containerCanFullscreen = true } = {}) {
  const doc = makeDocument();
  const videoElement = Object.assign(makeElement(doc, "video"), video);
  const container = makeElement(doc, "container");
  if (!containerCanFullscreen) delete container.requestFullscreen;
  const button = makeElement(doc, "button");
  const refusals = [];
  const fullscreen = setupPlayerFullscreen({
    doc,
    video: videoElement,
    container,
    button,
    onRefused: () => refusals.push("refused"),
  });
  const top = () => doc.fullscreenElement?.name ?? null;
  return { doc, video: videoElement, container, button, fullscreen, refusals, top };
}

const results = {};

// The button: in, then out.
{
  const page = makePage();
  results.startLabel = {
    title: page.button.title,
    pressed: page.button.getAttribute("aria-pressed"),
  };
  page.button.fire("click");
  await settle();
  results.afterFirstClick = {
    top: page.top(),
    title: page.button.title,
    ariaLabel: page.button.getAttribute("aria-label"),
    pressed: page.button.getAttribute("aria-pressed"),
  };
  page.button.fire("click");
  await settle();
  results.afterSecondClick = { top: page.top(), pressed: page.button.getAttribute("aria-pressed") };
}

// The keys: only "f" is the fullscreen key.
{
  const page = makePage();
  const keys = {};
  for (const key of ["f", "F", "k", "i", "l", " "]) keys[key] = page.fullscreen.handleKey({ key });
  await settle();
  results.keys = { handled: keys, top: page.top() };
  page.fullscreen.handleKey({ key: "f" });
  await settle();
  results.keys.topAfterSecondF = page.top();
}

// The video alone in fullscreen (the browser's button or double-click).
{
  const page = makePage();
  await page.video.requestFullscreen();
  await settle();
  results.videoAlone = {
    top: page.top(),
    exitCalls: page.doc.exitCalls,
    containerRequests: page.container.requestCalls,
    refusals: page.refusals.length,
  };
}

// The video's own fullscreen opened while the container was already fullscreen.
{
  const page = makePage();
  page.button.fire("click");
  await settle();
  await page.video.requestFullscreen();
  await settle();
  results.videoOverContainer = {
    top: page.top(),
    stack: page.doc.stack.map((element) => element.name),
    containerRequests: page.container.requestCalls,
  };
}

// The browser refuses the container's fullscreen after the swap.
{
  const page = makePage();
  page.container.refuse = true;
  await page.video.requestFullscreen();
  await settle();
  results.refused = { top: page.top(), refusals: page.refusals.length };
}

// A double-click on the picture.
{
  const page = makePage();
  let prevented = false;
  page.video.fire("dblclick", { preventDefault: () => { prevented = true; } });
  await settle();
  results.doubleClick = { top: page.top(), prevented };
}

// The video's own fullscreen button: hidden where the browser can.
{
  const tokens = [];
  const controlsList = {
    supports: (token) => token === "nofullscreen",
    add: (token) => tokens.push(token),
  };
  const chromeLike = { controlsList };
  makePage({ video: chromeLike });
  let firefoxLikeFailed = false;
  try { makePage({ video: { controlsList: undefined } }); } catch { firefoxLikeFailed = true; }
  results.controlsList = { tokens, firefoxLikeFailed };
}

// A browser without the Fullscreen API on elements.
{
  const page = makePage({ containerCanFullscreen: false });
  results.unsupported = {
    buttonHidden: page.button.hidden,
    fHandled: page.fullscreen.handleKey({ key: "f" }),
  };
}

console.log(JSON.stringify(results));
"""


@pytest.fixture(scope="module")
def js() -> dict:
    """Everything the Node script recorded, as one dict."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed; the JavaScript half needs it")
    cases = {
        "module": (STATIC_DIR / "js" / "player_fullscreen.js").as_uri(),
        "catalog": json.dumps(SCRIPT_TEXT),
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


# --- The button ---


def test_the_button_starts_as_open_fullscreen(js):
    # Arrange: a page just set up, nothing in fullscreen (in the script).

    # Act: read the button's label and pressed state.
    label = js["startLabel"]

    # Assert: it offers fullscreen, in Portuguese, and is not pressed.
    assert label["title"] == SCRIPT_TEXT["script.player.fullscreen"], "it offers fullscreen"
    assert label["pressed"] == "false", "nothing is in fullscreen yet"


def test_the_button_puts_the_container_in_fullscreen_and_takes_it_out(js):
    # Arrange: the same page; the button was clicked twice (in the script).

    # Act: read the state after each click.
    first, second = js["afterFirstClick"], js["afterSecondClick"]

    # Assert: the container (never the video) went fullscreen, the button
    # says how to leave, then the second click left fullscreen.
    assert first["top"] == "container", "the container, with the overlay, must be fullscreen"
    assert first["title"] == SCRIPT_TEXT["script.player.exit_fullscreen"], "it offers to leave"
    assert first["ariaLabel"] == first["title"], "screen readers hear the same words"
    assert first["pressed"] == "true", "the button shows it is on"
    assert second["top"] is None, "the second click leaves fullscreen"
    assert second["pressed"] == "false", "the button shows it is off again"


# --- The key ---


def test_only_the_f_key_is_the_fullscreen_key(js):
    # Arrange: f, F and some player keys were handed to the module (in the script).

    # Act: read which ones it handled.
    handled = js["keys"]["handled"]

    # Assert: only "f"; the player's keys (k, i, l, space) are left to the
    # player, so the marks and nudges keep working in fullscreen.
    assert handled == {"f": True, "F": False, "k": False, "i": False, "l": False, " ": False}


def test_the_f_key_opens_and_closes_the_containers_fullscreen(js):
    # Arrange: the page after one "f", then after a second one (in the script).

    # Act: read where fullscreen was after each.
    keys = js["keys"]

    # Assert: the first opened the container's fullscreen, the second left it.
    assert keys["top"] == "container", "f must put the container in fullscreen"
    assert keys["topAfterSecondF"] is None, "a second f leaves fullscreen"


# --- The browser's own fullscreen, swapped for the container's ---


def test_the_video_alone_in_fullscreen_is_swapped_for_the_container(js):
    # Arrange: the video went fullscreen by itself (its button, a double-click).

    # Act: read the state once the page reacted.
    swap = js["videoAlone"]

    # Assert: it left the video's fullscreen once and put the container in.
    assert swap["top"] == "container", "the container must end up in fullscreen"
    assert swap["exitCalls"] == 1, "the video's fullscreen is left once"
    assert swap["containerRequests"] == 1, "the container is asked once"
    assert swap["refusals"] == 0, "nothing was refused, so no note"


def test_the_video_over_the_containers_fullscreen_just_goes_back_to_the_container(js):
    # Arrange: the container was fullscreen, then the video's own button was used.

    # Act: read the state once the page reacted.
    over = js["videoOverContainer"]

    # Assert: leaving the video's fullscreen is enough; no second request.
    assert over["top"] == "container", "the container must be what is shown"
    assert over["stack"] == ["container"], "the video no longer sits in fullscreen on top"
    assert over["containerRequests"] == 1, "only the first click asked for fullscreen"


def test_a_refused_swap_leaves_fullscreen_and_says_how_to_get_the_overlay(js):
    # Arrange: the browser refuses the container's fullscreen (no user gesture left).

    # Act: read the state once the page reacted.
    refused = js["refused"]

    # Assert: not stuck in the video's fullscreen without the overlay, and
    # the note (use the button or f) is shown once.
    assert refused["top"] is None, "the video's fullscreen without the overlay is left"
    assert refused["refusals"] == 1, "the reviewer is told once how to get it"


def test_a_double_click_on_the_picture_opens_the_containers_fullscreen(js):
    # Arrange: a double-click on the video (in the script).

    # Act: read the state after it.
    double_click = js["doubleClick"]

    # Assert: the container went fullscreen and the browser's own double-click was stopped.
    assert double_click["top"] == "container", "a double-click must show the overlay too"
    assert double_click["prevented"], "the browser's own double-click action is prevented"


def test_the_videos_own_fullscreen_button_is_hidden_where_the_browser_can(js):
    # Arrange: a Chrome-like video (controlsList supports nofullscreen) and a
    # Firefox-like one (no controlsList at all).

    # Act: read what the module did to each.
    controls_list = js["controlsList"]

    # Assert: "nofullscreen" added to the first; the second set up without an error.
    assert controls_list["tokens"] == ["nofullscreen"], "hide the native button where possible"
    assert not controls_list["firefoxLikeFailed"], "Firefox has no controlsList; that is fine"


def test_without_the_fullscreen_api_the_button_is_hidden_and_f_does_nothing(js):
    # Arrange: a browser whose elements have no requestFullscreen.

    # Act: read the button and the key.
    unsupported = js["unsupported"]

    # Assert: no button that would do nothing, and f is not swallowed.
    assert unsupported["buttonHidden"], "the button must be hidden"
    assert unsupported["fHandled"] is False, "f must not be handled"


# --- The job page ---


class ElementTree(HTMLParser):
    """Records, for each element with an id or a data-player, the ids of its ancestors."""

    VOID = {"input", "br", "img", "meta", "link", "hr", "source", "track", "wbr", "area"}

    def __init__(self):
        super().__init__()
        self.open_ids: list[str | None] = []
        self.ancestors: dict[str, list[str]] = {}
        self.attributes: dict[str, dict[str, str | None]] = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        name = attributes.get("id") or (
            f"data-player={attributes['data-player']}" if "data-player" in attributes else None
        )
        if name:
            self.ancestors[name] = [ancestor for ancestor in self.open_ids if ancestor]
            self.attributes[name] = attributes
        if tag not in self.VOID:
            self.open_ids.append(attributes.get("id"))

    def handle_endtag(self, tag):
        if tag not in self.VOID and self.open_ids:
            self.open_ids.pop()


def parse_job_page(html):
    tree = ElementTree()
    tree.feed(html)
    return tree


def test_the_job_page_wraps_the_picture_overlay_and_controls_in_one_container(
    ui, fake_orchestrator
):
    # Arrange: a job with its proxy, so the page has a player.
    fake_orchestrator.add_job(make_job("job-fullscreen"))

    # Act: open the job page and read which element sits inside which.
    tree = parse_job_page(ui.get("/review/jobs/job-fullscreen").text)

    # Assert: the video, the overlay layer, the cut bar and the fullscreen
    # button are all inside #player-frame, the element that goes fullscreen.
    for inside in ["player", "overlay-preview", "cut-bar", "data-player=fullscreen"]:
        assert "player-frame" in tree.ancestors[inside], f"{inside} must be inside #player-frame"


def test_the_fullscreen_button_and_the_native_button_attribute_are_on_the_page(
    ui, fake_orchestrator
):
    # Arrange: a job with its proxy.
    fake_orchestrator.add_job(make_job("job-fullscreen-button"))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-fullscreen-button").text
    tree = parse_job_page(html)

    # Assert: a button labelled in Portuguese, and the video asking the
    # browser to hide its own fullscreen button where it can.
    button = tree.attributes["data-player=fullscreen"]
    assert button["type"] == "button", "a plain button, never a form submit"
    assert button["title"] == SCRIPT_TEXT["script.player.fullscreen"], "labelled in pt-BR"
    assert button["aria-label"] == button["title"], "screen readers hear the same words"
    assert tree.attributes["player"]["controlslist"] == "nofullscreen", "native button hidden"


def test_the_shortcuts_box_lists_the_f_key(ui, fake_orchestrator):
    # Arrange: a job with its proxy.
    fake_orchestrator.add_job(make_job("job-fullscreen-key"))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-fullscreen-key").text

    # Assert: the shortcuts box has an "f" line with its pt-BR words.
    assert "<dt><kbd>f</kbd></dt>" in html, "the f key must be in the shortcuts box"
    assert "tela cheia com o overlay" in html, "with its words in Portuguese"


def test_a_job_without_a_proxy_has_no_fullscreen_button(ui, fake_orchestrator):
    # Arrange: a job whose proxy is not there (no player to show).
    fake_orchestrator.add_job(make_job("job-no-proxy", proxy_available=False))

    # Act: open the job page.
    tree = parse_job_page(ui.get("/review/jobs/job-no-proxy").text)

    # Assert: nothing to put in fullscreen, so no button.
    assert "data-player=fullscreen" not in tree.attributes, "no player, no fullscreen button"
