// "Ouvir: resultado / original" under "Ver clipe" (LIVESTACK-87).
//
// For a clip whose music was reduced or removed, the reviewer can compare
// what goes on air with what was recorded, to hear whether any speech went
// away with the music. There is one picture (the clip's preview) and two
// sounds:
//
//   resultado  the preview's own sound, as the clip goes on air;
//   original   the review proxy's sound (the video as received). The proxy
//              is the whole raw, so its sound is played from the clip's
//              cut-in: second 0 of the clip is second `cutIn` of the proxy.
//
// While "original" is chosen the preview is muted and a hidden <audio>
// element follows it: it starts, stops and jumps when the preview does.
// Choosing "resultado" stops the <audio> and gives the preview its sound
// back. Nothing on the page moves either way.
//
// The functions take their elements, so the tests can run them in Node with
// small stand-ins (tests/review_ui/test_clip_listen_js.py).

// How far apart (seconds) the two may drift before the original is moved
// back in step. Browsers do not play two elements sample-exactly together;
// a quarter of a second is not audible as an echo here, since only one of
// the two sounds is ever heard.
const MAX_DRIFT_SECONDS = 0.25;

// Where the original sound must be when the clip's preview is at `clipTime`.
export function originalTimeFor(cutIn, clipTime) {
  return cutIn + clipTime;
}

// Put the original sound where the preview is, if it has drifted.
export function keepOriginalInStep(video, audio, cutIn) {
  const wanted = originalTimeFor(cutIn, video.currentTime);
  if (Math.abs(audio.currentTime - wanted) > MAX_DRIFT_SECONDS) audio.currentTime = wanted;
}

// Apply the chosen sound: "original" or "result".
export function applyListenChoice(choice, video, audio, cutIn) {
  if (choice === "original") {
    video.muted = true;
    audio.currentTime = originalTimeFor(cutIn, video.currentTime);
    if (!video.paused) audio.play();
    return;
  }
  audio.pause();
  video.muted = false;
}

// Wire the switch inside the "Ver clipe" box; does nothing when the box has
// no switch (a clip that kept its music, or no preview).
export function setupClipListen(previewBox) {
  const switchBox = previewBox?.querySelector("#clip-listen");
  const video = previewBox?.querySelector("video");
  const audio = previewBox?.querySelector("#clip-listen-original");
  if (!switchBox || !video || !audio) return;
  const cutIn = Number(switchBox.dataset.cutIn) || 0;
  const chosen = () => switchBox.querySelector("input[name=clip_listen]:checked")?.value;
  const listeningToOriginal = () => chosen() === "original";

  switchBox.addEventListener("change", () => applyListenChoice(chosen(), video, audio, cutIn));
  // The original follows the preview: start, stop, jump, and stay in step.
  video.addEventListener("play", () => {
    if (!listeningToOriginal()) return;
    keepOriginalInStep(video, audio, cutIn);
    audio.play();
  });
  video.addEventListener("pause", () => audio.pause());
  video.addEventListener("seeking", () => {
    if (listeningToOriginal()) audio.currentTime = originalTimeFor(cutIn, video.currentTime);
  });
  video.addEventListener("timeupdate", () => {
    if (listeningToOriginal() && !video.paused) keepOriginalInStep(video, audio, cutIn);
  });
  video.addEventListener("ratechange", () => {
    audio.playbackRate = video.playbackRate;
  });
}
