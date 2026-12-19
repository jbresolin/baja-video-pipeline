// "Não concluiu" on the job page (LIVESTACK-91).
//
// A run that was abandoned has no official time. The reviewer ticks "A
// passagem não foi concluída" in the "Não concluiu" block and marks the
// moment of the abandonment ("Abandono"). While the box is ticked:
//
//   * the form carries the class "run-aborted", so the block's details
//     ([data-abort-only]: the mark, where the text goes, the warnings) are
//     shown, and the parts that need an official time ([data-official-only]:
//     the result block, the clock's stop) are hidden (css/app.css). The box
//     sits above both blocks, so it never moves when they go;
//   * "Marque o momento do abandono…" is shown while the mark is empty
//     (the orchestrator refuses "Pronto" then).
//
// The block may come and go while the reviewer types the prova
// (js/pass_blocks.js), so everything is looked up each time.
//
// abortedRunNow() is what the overlay preview draws for such a run
// (js/overlay_preview.js), by the clip's rules.
import { clockTextAt, countAtMark, shownFromMarkAt } from "./pass_clock.js";

// Whether the form says the run was not completed: the box is on the page and ticked.
export function runIsAborted(form) {
  return Boolean(form.elements.run_aborted?.checked);
}

// The abort mark typed in the form, in seconds; null when empty (or no block).
export function abortMarkOf(form) {
  const value = parseFloat(form.elements.abort_mark_s?.value ?? "");
  return Number.isFinite(value) ? value : null;
}

// Whether "Marque o momento do abandono…" is shown: ticked, and no mark.
export function asksForTheMark({ aborted, mark }) {
  return aborted && mark === null;
}

// What the clip of a run that was not completed shows at `now` (raw-video
// seconds; LIVESTACK-91), as the worker draws it:
//   * with a clock (`clockOn`): the clock runs from the largada and stops at
//     the abort mark (`abortStart`), where the abort text takes its place;
//     with no mark yet it just runs (the job cannot be rendered then);
//   * without one: the abort text in the result line's place from the mark.
// `clockText` is the clock's text (null when not shown); the two booleans
// say where the abort text is drawn now, if anywhere.
export function abortedRunNow({ now, abortStart, clockOn, largada, decimals }) {
  const textShown = abortStart !== null && shownFromMarkAt(now, abortStart);
  if (!clockOn) return { clockText: null, textInClockPlace: false, textInResultPlace: textShown };
  if (textShown) return { clockText: null, textInClockPlace: true, textInResultPlace: false };
  const stopUnits =
    abortStart === null ? Number.MAX_SAFE_INTEGER : countAtMark(abortStart, largada, decimals);
  return {
    clockText: clockTextAt(now, largada, stopUnits, decimals),
    textInClockPlace: false,
    textInResultPlace: false,
  };
}

export function setupAbortedRun({ form }) {
  function update() {
    const aborted = runIsAborted(form);
    form.classList.toggle("run-aborted", aborted);
    const noMark = form.querySelector("#pass-abort-no-mark");
    if (noMark) noMark.hidden = !asksForTheMark({ aborted, mark: abortMarkOf(form) });
  }
  // Ticking, typing or marking (the player sends "input"), and new blocks.
  for (const type of ["input", "change", "pass-blocks-changed"]) form.addEventListener(type, update);
  update();
}
