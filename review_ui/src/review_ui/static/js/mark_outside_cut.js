// "A marca está depois do fim do corte" on the job page (LIVESTACK-75, and
// the abort mark of LIVESTACK-91).
//
// The speed mark (LIVESTACK-67) and the result mark (LIVESTACK-75) say
// from which frame a pill appears, up to the end of the clip. A mark at or
// after the end of the cut is never reached, so the clip goes out without
// the speed or the result, and nothing else on the page would say so. A
// result mark before the start of the cut shows the result from the very
// first frame, which gives the outcome away before the car gets there.
// Each block says so from the form's own fields, so it follows every mark,
// nudge and cut before a save. It never blocks anything: the orchestrator
// stores the marks as they are.
//
// (A speed mark before the cut needs no warning of its own: it is before
// the largada too, and js/speed_order.js already says so.)
import { microseconds } from "./pass_clock.js";

export const AFTER_THE_END = "after_the_end";
export const BEFORE_THE_START = "before_the_start";

// Where the mark is against the cut: AFTER_THE_END, BEFORE_THE_START, or
// null when it is inside (or when something needed is missing). Without a
// cut-out the clip ends with the video (`duration`); without a cut-in it
// starts at 0. Compared in whole microseconds like every mark
// (js/pass_clock.js), so a mark on the cut-in's own frame is inside.
export function markAgainstTheCut({ mark, cutIn, cutOut, duration }) {
  if (mark === null) return null;
  const clipEnd = cutOut ?? duration;
  if (clipEnd !== null && microseconds(mark) >= microseconds(clipEnd)) return AFTER_THE_END;
  const clipStart = cutIn ?? 0;
  if (microseconds(mark) < microseconds(clipStart)) return BEFORE_THE_START;
  return null;
}

function fieldNumber(form, name) {
  const value = parseFloat(form.elements[name]?.value ?? "");
  return Number.isFinite(value) ? value : null;
}

// The warnings each mark has on the page: the field, and the paragraph to
// show for each place. A missing paragraph means "no warning for that".
const MARKS = [
  { field: "speed_mark_s", [AFTER_THE_END]: "#pass-speed-after-cut" },
  {
    field: "result_mark_s",
    [AFTER_THE_END]: "#pass-result-after-cut",
    [BEFORE_THE_START]: "#pass-result-before-cut",
  },
  // The abort mark (LIVESTACK-91): after the cut the clip goes out without
  // the abort text; before it, the text is on from the first frame. Its
  // warnings sit in the block's [data-abort-only] part, so they show only
  // while "Não concluiu" is ticked.
  {
    field: "abort_mark_s",
    [AFTER_THE_END]: "#pass-abort-after-cut",
    [BEFORE_THE_START]: "#pass-abort-before-cut",
  },
];

// `duration` is the raw video's length (Job.duration_s), the end of the
// clip when no cut-out is set; null when unknown.
export function setupMarkOutsideCut({ form, duration }) {
  function update() {
    const cutIn = fieldNumber(form, "cut_in_s");
    const cutOut = fieldNumber(form, "cut_out_s");
    for (const mark of MARKS) {
      const place = markAgainstTheCut({ mark: fieldNumber(form, mark.field), cutIn, cutOut, duration });
      for (const where of [AFTER_THE_END, BEFORE_THE_START]) {
        // The blocks may come and go (js/pass_blocks.js): look them up each time.
        const warning = mark[where] ? form.querySelector(mark[where]) : null;
        if (warning) warning.hidden = place !== where;
      }
    }
  }
  // Typing, marking (the player sends "input"), and new blocks.
  for (const type of ["input", "change", "pass-blocks-changed"]) form.addEventListener(type, update);
  update();
}
