// The running clock's rule, for the overlay preview (LIVESTACK-48).
//
// The same rule as shared/pass_clock.py (Python, and the ffmpeg expression
// the worker renders with): the clock starts at 0 on the largada, runs, and
// freezes on the official time; before the largada it is not shown. At
// every moment it shows min(elapsed, official) rounded down to the
// decimals, with a decimal comma ("0,0", "9,9", "10,0", "66,0").
//
// Times are compared in whole microseconds, each rounded half up on its
// own, and the count is kept in whole clock units (66 s with 1 decimal =
// 660), so no float rounding can make the preview differ from the clip.
// tests/fixtures/pass_clock/vectors.json holds cases that this file and
// the Python rule must both get right (test_pass_clock_rule.py runs both).
//
// With a clock, the result pill appears when the clock freezes, never
// while it runs (LIVESTACK-53): resultShownAt, also from the vectors.
//
// The top speed under the clock (LIVESTACK-67, "Aceleração e Velocidade")
// is shown from the speed-trap mark to the end of the clip, by the
// largada's rule: shownFromMarkAt, checked against the vectors' speed_cases.
// A prova may instead show it for the last N seconds of the clip
// (LIVESTACK-68): startBeforeClipEnd says where that starts, checked
// against the vectors' speed_before_end_cases.
// The result line of a prova without a clock (LIVESTACK-75) uses the same
// two rules: from the "Resultado" mark, or N s before the clip's end. They
// were called speedShownAt and speedStartBeforeEnd until the result shared them.

const MICROSECONDS_PER_SECOND = 1_000_000;

export function microseconds(seconds) {
  return Math.floor(seconds * MICROSECONDS_PER_SECOND + 0.5);
}

// Microseconds since the largada (negative before it).
export function elapsedMicroseconds(rawTimeSeconds, largadaSeconds) {
  return microseconds(rawTimeSeconds) - microseconds(largadaSeconds);
}

// The clock's count at `elapsedUs`, in units of its last decimal; null before the largada.
export function clockUnits(elapsedUs, officialUnits, decimals) {
  if (elapsedUs < 0) return null;
  const perSecond = 10 ** decimals;
  // Whole numbers below 2^53 throughout, so the division is exact enough
  // for Math.floor (the true quotient is never within 1e-6 of a whole
  // number unless it is one).
  return Math.min(Math.floor((elapsedUs * perSecond) / MICROSECONDS_PER_SECOND), officialUnits);
}

// What a clock that never stops shows at `markSeconds`, in units; 0 for a
// mark before the largada. An abandoned run (LIVESTACK-91) has no official
// time: its clock stops at the abort mark, on this count (rounded down like
// the running count), so frozen it shows what it would have shown running.
// The same rule as shared/pass_clock.py's count_at_mark.
export function countAtMark(markSeconds, largadaSeconds, decimals) {
  const elapsedUs = Math.max(0, elapsedMicroseconds(markSeconds, largadaSeconds));
  return Math.floor((elapsedUs * 10 ** decimals) / MICROSECONDS_PER_SECOND);
}

// 660 units with 1 decimal → "66,0"; 5 with 0 decimals → "5".
export function clockText(units, decimals) {
  const perSecond = 10 ** decimals;
  const whole = Math.floor(units / perSecond);
  if (decimals === 0) return String(whole);
  const fraction = String(units % perSecond).padStart(decimals, "0");
  return `${whole},${fraction}`;
}

// The clock's text at a moment of the raw video, or null when it is not shown.
export function clockTextAt(rawTimeSeconds, largadaSeconds, officialUnits, decimals) {
  const units = clockUnits(
    elapsedMicroseconds(rawTimeSeconds, largadaSeconds),
    officialUnits,
    decimals,
  );
  return units === null ? null : clockText(units, decimals);
}

// Microseconds after the largada at which the clock reaches the official
// time: a unit is 10^(6 - decimals) µs, a whole number for 0 to 3 decimals.
export function freezeElapsedMicroseconds(officialUnits, decimals) {
  return officialUnits * (MICROSECONDS_PER_SECOND / 10 ** decimals);
}

// With a clock, the result is shown from the freeze on, to the end of the clip.
export function resultShownAt(rawTimeSeconds, largadaSeconds, officialUnits, decimals) {
  const elapsed = elapsedMicroseconds(rawTimeSeconds, largadaSeconds);
  return elapsed >= freezeElapsedMicroseconds(officialUnits, decimals);
}

// True when the clip ends before the clock stops, so its result never
// appears. The clip has frames before its cut-out only.
export function clipEndsBeforeFreeze(cutOutSeconds, largadaSeconds, officialUnits, decimals) {
  const lastElapsed = elapsedMicroseconds(cutOutSeconds, largadaSeconds) - 1;
  return lastElapsed < freezeElapsedMicroseconds(officialUnits, decimals);
}

// A pill shown from a mark (the top speed, LIVESTACK-67; the result line
// from its start, LIVESTACK-75) is on from that mark to the end of the clip:
// the same whole-microsecond comparison as the largada's, so the frame the
// reviewer marked shows it and the frame before it does not.
export function shownFromMarkAt(rawTimeSeconds, markSeconds) {
  return elapsedMicroseconds(rawTimeSeconds, markSeconds) >= 0;
}

const MICROSECONDS_PER_MILLISECOND = 1_000;

// Where a pill shown for the last N s of the clip starts (the speed,
// LIVESTACK-68; the result line, LIVESTACK-75), the same rule as
// shared/pass_clock.py's start_before_clip_end: the clip ends at the
// cut-out, or at the end of the video without one; the start is that end
// minus N, rounded down to the millisecond, never before the cut-in. Whole
// microseconds, so 5.1 − 3 is 2.1, not 2.099 (the vectors'
// speed_before_end_cases). null when no end is known. The values are
// seconds, or null.
export function startBeforeClipEnd({ cutIn, cutOut, duration, secondsBeforeEnd }) {
  const clipEnd = cutOut ?? duration;
  if (clipEnd === null || clipEnd === undefined) return null;
  const startUs = microseconds(clipEnd) - microseconds(secondsBeforeEnd);
  // Math.floor rounds towards minus infinity, like Python's //.
  const startRoundedDownUs =
    Math.floor(startUs / MICROSECONDS_PER_MILLISECOND) * MICROSECONDS_PER_MILLISECOND;
  const cutInUs = microseconds(cutIn ?? 0);
  return Math.max(startRoundedDownUs, cutInUs) / MICROSECONDS_PER_SECOND;
}
