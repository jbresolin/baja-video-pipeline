// "Ver clipe" keeps up with the clip's preview while the page is open.
//
// The bug this fixes (2026-12-19): the job page polls only the status strip
// and the event log. A clip's preview reaches the server a little after the
// clip itself (the PC delivers the clip, then makes and sends the preview),
// and that changes neither, so a page opened in between said "A prévia está
// sendo feita…" for as long as it stayed open. The poll now brings the
// "Ver clipe" box too, and this decides what to do with it.
//
// The UI rule: nothing on the page moves without the reviewer's command.
//   * The box is closed: only its one-line title can change, so the fresh
//     box replaces it at once.
//   * The box is open: its contents would change size, so they stay; the
//     one-line note inside it says a newer preview came, with "Mostrar".
//     Clicking it is the reviewer's command to swap.
//   * The preview is playing: nothing happens until it is paused.
//
// The functions take their elements, so the tests can run them in Node with
// small stand-ins (tests/review_ui/test_clip_preview_refresh_js.py).

import { t } from "./text.js";

// What to do with a freshly polled "Ver clipe" box: "none", "wait", "swap"
// or "offer". A key is "<state>:<version>", one per preview the box shows.
export function previewRefreshAction({ currentKey, freshKey, isOpen, isPlaying }) {
  if (!currentKey || !freshKey || currentKey === freshKey) return "none";
  if (isPlaying) return "wait";
  if (!isOpen) return "swap";
  return "offer";
}

// The words of the note in an open box: a preview that arrived names its
// version; any other change (none came, it was evicted) is said generally.
export function newerPreviewNote(freshState, freshVersion) {
  if (freshState === "ready") return t("script.clip_preview.arrived", { version: freshVersion });
  return t("script.clip_preview.changed");
}

// Bring the page's "Ver clipe" box up to date with `freshBox`, polled from
// the server. `afterSwap(box)` runs on the box that is now on the page (the
// "Ouvir" switch needs setting up again). Returns the action taken.
export function refreshClipPreview(currentBox, freshBox, afterSwap) {
  if (!currentBox || !freshBox) return "none";
  const video = currentBox.querySelector("video");
  const action = previewRefreshAction({
    currentKey: currentBox.dataset.previewKey,
    freshKey: freshBox.dataset.previewKey,
    isOpen: currentBox.open,
    isPlaying: Boolean(video) && !video.paused,
  });
  if (action === "swap") swapPreviewBox(currentBox, freshBox, afterSwap);
  if (action === "offer") offerNewerPreview(currentBox, freshBox, afterSwap);
  return action;
}

function swapPreviewBox(currentBox, freshBox, afterSwap) {
  // Keep it open if the reviewer had opened it.
  freshBox.open = currentBox.open;
  currentBox.replaceWith(freshBox);
  afterSwap(freshBox);
}

// Replace the open box's one-line note with "a newer preview came" and a
// button; the rest of the box stays as it is until the button is clicked.
function offerNewerPreview(currentBox, freshBox, afterSwap) {
  const note = currentBox.querySelector("[data-preview-note]");
  if (!note) return;
  const words = newerPreviewNote(freshBox.dataset.previewState, freshBox.dataset.previewVersion);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "action subtle";
  button.textContent = t("script.clip_preview.show");
  button.addEventListener("click", () => swapPreviewBox(currentBox, freshBox, afterSwap));
  note.replaceChildren(document.createTextNode(`${words} `), button);
  // The next poll compares against the preview on offer, so the note is
  // not rebuilt every few seconds; a still newer one replaces the offer.
  currentBox.dataset.previewKey = freshBox.dataset.previewKey;
}
