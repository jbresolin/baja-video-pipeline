// The job page's player in fullscreen, with the overlay preview on it (LIVESTACK-76).
//
// The overlay preview (js/overlay_preview.js) is a layer over the <video>.
// The browser's own fullscreen (the video's button, a double-click) puts
// only the <video> in fullscreen, so the layer is not shown there. So the
// page puts its own container in fullscreen instead (#player-frame: the
// picture, the overlay layer and the page's control bar):
//   * the fullscreen button in the page's control bar, and the f key;
//   * a double-click on the picture opens (or leaves) the container's
//     fullscreen itself, and stops the browser's own;
//   * if the video still ends up alone in fullscreen (the browser's button:
//     Firefox, which João uses, cannot hide it), the page leaves that
//     fullscreen and puts the container in, at once. Browsers only allow
//     fullscreen right after a click or a key, and this request comes after
//     the browser's own, so it may be refused: then the page says to use
//     the button or f (onRefused) rather than leaving the video there
//     without the overlay;
//   * where the browser supports it the video's own fullscreen button is
//     hidden (controlsList "nofullscreen", also set in the template).
// In fullscreen the overlay layer is placed from the video's size as on the
// page (overlay_preview.js and render_options.js follow the video's resizes),
// the marks' keys keep working (job.js listens on the document) and Esc
// leaves (the browser does that).
import { t } from "./text.js";

// The key that opens and closes the container's fullscreen. Not used by
// the player (js/player.js) nor by the page (js/job.js).
export const FULLSCREEN_KEY = "f";

// The outcomes of a fullscreen change asked for by the page.
const ENTERED = "entered";
const LEFT = "left";
const REFUSED = "refused";
const BACK_TO_CONTAINER = "back-to-container";
const NOTHING_TO_SWAP = "nothing-to-swap";

// Ask the browser to put `container` in fullscreen; REFUSED when it says no
// (the request came too long after a click or a key, or it is not allowed).
async function requestContainerFullscreen(container) {
  try {
    await container.requestFullscreen();
    return ENTERED;
  } catch {
    return REFUSED;
  }
}

// Open the container's fullscreen, or leave it when it is already open.
// Something else in fullscreen (the video alone) is left first.
export async function toggleContainerFullscreen({ doc, container }) {
  if (doc.fullscreenElement === container) {
    await doc.exitFullscreen();
    return LEFT;
  }
  if (doc.fullscreenElement) await doc.exitFullscreen();
  return requestContainerFullscreen(container);
}

// The video alone in fullscreen: leave that, and show the container instead.
// When the video's fullscreen was opened over the container's (its button
// pressed in fullscreen), leaving it is enough: the container is back.
export async function swapVideoFullscreenForContainer({ doc, video, container }) {
  if (doc.fullscreenElement !== video) return NOTHING_TO_SWAP;
  await doc.exitFullscreen();
  if (doc.fullscreenElement === container) return BACK_TO_CONTAINER;
  return requestContainerFullscreen(container);
}

// Hide the video's own fullscreen button where the browser can (Chrome,
// Edge); Firefox has no controlsList, and the swap above covers it.
function hideNativeFullscreenButton(video) {
  const controlsList = video.controlsList;
  if (controlsList && typeof controlsList.supports === "function") {
    if (controlsList.supports("nofullscreen")) controlsList.add("nofullscreen");
  }
}

// Wires the button, the f key, the double-click and the swap. `doc` is the
// page's document (a stand-in in the tests); `onRefused` is called when the
// browser would not put the container in fullscreen. Returns handleKey(event),
// true when the key was the fullscreen key (the caller prevents its default).
export function setupPlayerFullscreen({ doc, video, container, button, onRefused }) {
  const doesNothing = { handleKey: () => false };
  if (!video || !container || !button) return doesNothing;
  if (typeof container.requestFullscreen !== "function") {
    // No Fullscreen API on elements: no button that would do nothing.
    button.hidden = true;
    return doesNothing;
  }
  hideNativeFullscreenButton(video);

  async function reportRefusal(outcome) {
    if ((await outcome) === REFUSED && onRefused) onRefused();
  }

  function toggle() {
    reportRefusal(toggleContainerFullscreen({ doc, container }));
  }

  // The button says what a click will do, in its title and for screen readers.
  function showState() {
    const isOn = doc.fullscreenElement === container;
    const label = t(isOn ? "script.player.exit_fullscreen" : "script.player.fullscreen");
    button.title = label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-pressed", String(isOn));
  }

  button.addEventListener("click", toggle);
  video.addEventListener("dblclick", (event) => {
    event.preventDefault();
    toggle();
  });
  doc.addEventListener("fullscreenchange", () => {
    showState();
    if (doc.fullscreenElement === video) {
      reportRefusal(swapVideoFullscreenForContainer({ doc, video, container }));
    }
  });
  showState();

  function handleKey(event) {
    if (event.key !== FULLSCREEN_KEY) return false;
    toggle();
    return true;
  }
  return { handleKey };
}
