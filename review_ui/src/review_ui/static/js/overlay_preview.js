// "Pré-visualizar overlay" on the job page (LIVESTACK-48).
//
// Draws the clip's overlay over the proxy, in HTML/CSS with BajaOvrLay's
// tokens.css, Bebas Neue and the units' Roboto Condensed (served scoped to
// .overlay-preview, see review_ui/overlay_preview.py), so the reviewer can check that the clock
// lines up before spending a render. It is a quick check, not a pixel copy
// of the worker's drawing:
//   * the texts come from the server as a render gets them (names after
//     the Settings' choices, the result line, the official time in clock
//     units: #overlay-preview-data), fetched again after a save
//     (GET /review/api/jobs/{id}/overlay-preview); the page's own fields
//     are read live, so unsaved edits show (prova, passagem and its toggle,
//     "Mostrar resultado", "Mostrar cronômetro", the largada and the cuts),
//     and so does a typed car number with the team the form looked up for
//     it ("team-looked-up" from js/review_form.js);
//   * the clock follows the same rule as the clip (js/pass_clock.js),
//     from the video's currentTime, frame by frame (requestAnimationFrame);
//     with a clock, the result pill appears when it stops (LIVESTACK-53);
//   * outside the cut there is no clip, so nothing is drawn;
//   * for "Aceleração e Velocidade" the top speed sits under the clock,
//     right-aligned with it, from the speed mark to the end of the clip,
//     and only when the clip has a clock (LIVESTACK-67, shownFromMarkAt);
//     for a prova that shows it N s before the clip's end (LIVESTACK-68)
//     from the form's cut-out minus N (player.speedStart()).
//   * without a clock, a result that starts at a moment of the clip
//     (LIVESTACK-75: the "Resultado" mark, or N s before the form's
//     cut-out) is drawn from there to the end (player.resultStart(),
//     shownFromMarkAt), before a save; otherwise on the whole cut.
//   * a run that was not completed (LIVESTACK-91, "Não concluiu" ticked):
//     never the result line; with a clock, the clock runs from the largada
//     and, from the "Abandono" mark on, the prova's abort text takes its
//     place, as typed; without one, the text is in the result line's place
//     from the mark (abortedRunNow, player.abortStart());
//   * a general video (LIVESTACK-74, "Vídeo geral" ticked) shows its title
//     where the team goes, with no car chip, over its second line (else
//     the prova), all read live from the form; nothing with "Sem tarja",
//     and never a result, a clock or a speed.
// Laid out on a 1920×1080 stage like the clip, scaled to the player.
import { abortedRunNow } from "./aborted_run.js";
import { clockText, clockTextAt, resultShownAt, shownFromMarkAt } from "./pass_clock.js";

const STAGE_WIDTH = 1920;
const STAGE_HEIGHT = 1080;
const SEPARATOR_OR_ARROW = /\s*([·→])\s*/;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The clock's (and the speed's) unit as the clip draws it: as configured,
// "s" or "km/h", in Roboto Condensed (LIVESTACK-76; capitals before, when it
// was Bebas Neue); "" for none. A clock from before the unit existed has
// none on record (null).
export function clockUnitText(unit) {
  return (unit ?? "").trim();
}

// A time with its unit, "66 s" or "66,5 seg": the number, the unit.
const TIME_WITH_UNIT = /^(\d[\d.,]*)\s+(\S.*)$/;

// The result line as the worker splits it (worker/overlay_result.py):
// words in capitals, a muted "·", the "→". The time (first, and after the
// "→") carries its unit apart, as typed ("11,32 m"), drawn like the clip's
// in Roboto Condensed (.ovl-unit; LIVESTACK-78). The line is split before
// the capitals, or the unit's case would be lost.
export function resultParts(line) {
  const parts = [];
  const pieces = line.trim().split(SEPARATOR_OR_ARROW);
  pieces.forEach((piece, index) => {
    const isSeparator = index % 2 === 1;
    if (!isSeparator) {
      const words = piece.trim();
      if (!words) return;
      const isTime = !parts.length || parts[parts.length - 1].kind === "arrow";
      const time = isTime ? words.match(TIME_WITH_UNIT) : null;
      if (time) parts.push({ text: time[1], kind: "words", unit: time[2] });
      else parts.push({ text: words.toUpperCase(), kind: "words" });
      return;
    }
    if (!parts.length || parts[parts.length - 1].kind !== "words") return;
    parts.push({ text: piece, kind: piece === "→" ? "arrow" : "separator" });
  });
  if (parts.length && parts[parts.length - 1].kind !== "words") parts.pop();
  return parts;
}

// Whether the result pill is on at `now` (raw-video seconds), as in the clip.
// With a running clock (`clock` = the preview's clock data, null without one)
// from the clock's freeze (LIVESTACK-53); without one from `resultStart`
// (LIVESTACK-75: the "Resultado" mark, or N s before the cut-out), or on the
// whole cut when that is null.
export function resultShownNow({ now, clock, largada, resultStart }) {
  if (clock) return resultShownAt(now, largada, clock.official_units, clock.decimals);
  return resultStart === null || shownFromMarkAt(now, resultStart);
}

// The name pill's parts: the car number chip and the team, as the clip shows them.
export function nameParts({ carNumber, teamName }) {
  const parts = [];
  if (Number.isInteger(carNumber)) parts.push({ text: String(carNumber), kind: "chip" });
  if (teamName && teamName.trim()) parts.push({ text: teamName.trim().toUpperCase(), kind: "team" });
  return parts;
}

// What the preview keeps from a "team-looked-up" answer (GET /teams/{car}):
// the names the clip uses, by the Settings' choices, else the plain ones.
export function namesFromTeamAnswer(carNumber, team) {
  if (team === null) return { car_number: carNumber, team_name: null, school_name: null };
  return {
    car_number: carNumber,
    team_name: team.clip_team_name ?? team.team_name ?? null,
    school_name: team.clip_school_name ?? team.school ?? null,
  };
}

// The role pill's parts, as worker/overlay.py's OverlayText.role_parts().
export function roleParts({ prova, passagem, showPass, school }) {
  const parts = [];
  if (prova && prova.trim()) parts.push({ text: prova.trim().toUpperCase(), muted: false });
  if (showPass && Number.isInteger(passagem)) parts.push({ text: `PASSAGEM ${passagem}`, muted: false });
  if (school && school.trim()) parts.push({ text: school.trim().toUpperCase(), muted: true });
  return parts;
}

// A general video's lower third (LIVESTACK-74), as worker/overlay.py draws
// it: the title in the name pill with no car chip, the second line, else
// the prova, in the role pill. null with "Sem tarja": no lower third at all.
export function generalLowerThird({ title, secondLine, prova, noLowerThird }) {
  if (noLowerThird) return null;
  const name = title && title.trim() ? [{ text: title.trim().toUpperCase(), kind: "team" }] : [];
  const smallLine = [secondLine, prova].find((words) => words && words.trim());
  const role = smallLine ? [{ text: smallLine.trim().toUpperCase(), muted: false }] : [];
  return { name, role };
}

export function setupOverlayPreview({ video, form, player }) {
  const box = document.getElementById("overlay-preview");
  const toggle = document.getElementById("overlay-preview-toggle");
  const dataElement = document.getElementById("overlay-preview-data");
  if (!box || !toggle || !dataElement || !video) return;
  // Changed by "team-looked-up" (names) and after a save (everything).
  let data = JSON.parse(dataElement.textContent);
  const jobId = form.closest("[data-job-id]")?.dataset.jobId;

  // --- The pills; their contents are redrawn when the data changes. ---
  const stage = element("div", "ovl-stage");
  const lowerThird = element("div", "ovl-lower-third");
  const namePill = element("div", "ovl-pill ovl-name-pill");
  const rolePill = element("div", "ovl-pill ovl-role-pill");
  lowerThird.append(namePill, rolePill);
  const resultRow = element("div", "ovl-result-row");
  const resultPill = element("div", "ovl-pill ovl-result-pill");

  function fillNameAndResult() {
    namePill.replaceChildren();
    for (const part of nameParts({ carNumber: data.car_number, teamName: data.team_name })) {
      namePill.append(element("span", part.kind === "chip" ? "ovl-chip" : "ovl-team", part.text));
    }
    namePill.hidden = namePill.childElementCount === 0;
    resultPill.replaceChildren();
    for (const part of data.result_text ? resultParts(data.result_text) : []) {
      const span = element("span", `ovl-${part.kind}`, part.text);
      // Inside the words' span, so it keeps the space and sits on their baseline.
      if (part.unit) span.append(" ", element("span", "ovl-unit", part.unit));
      resultPill.append(span);
    }
  }
  fillNameAndResult();

  // A car number typed in the form: its team, as the form looked it up.
  form.addEventListener("team-looked-up", (event) => {
    const { carNumber, team } = event.detail;
    data = { ...data, ...namesFromTeamAnswer(carNumber, team) };
    fillNameAndResult();
  });

  // Saved without a reload: the server's texts may have changed (a result
  // for the new car or passagem, its official time), so fetch them again.
  form.addEventListener("review-saved", async () => {
    if (!jobId) return;
    const answer = await fetch(`/review/api/jobs/${encodeURIComponent(jobId)}/overlay-preview`, {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });
    if (!answer.ok) return;
    data = await answer.json();
    clockWidthSet = false;
    clockDigits.style.width = "";
    fillNameAndResult();
  });

  // Prova, car or passagem changed (js/pass_blocks.js, LIVESTACK-53): the
  // result line and the official time for what the form says now.
  form.addEventListener("pass-blocks-changed", (event) => {
    data = {
      ...data,
      result_text: event.detail.result_text,
      clock: event.detail.clock,
      speed: event.detail.speed,
      // "Não concluiu" (LIVESTACK-91): the prova's text and the clock's format.
      abort_text: event.detail.abort_text ?? null,
      clock_format: event.detail.clock_format ?? null,
    };
    clockWidthSet = false;
    clockDigits.style.width = "";
    fillNameAndResult();
  });

  // The clock, top right (LIVESTACK-53): digits, then its small unit ("66,0 s").
  const clockPill = element("div", "ovl-pill ovl-clock-pill");
  const clockLine = element("span", "ovl-clock-text");
  const clockDigits = element("span", "ovl-clock-digits");
  const clockUnit = element("span", "ovl-clock-unit");
  clockLine.append(clockDigits, clockUnit);
  clockPill.append(clockLine);
  // The top speed under the clock (LIVESTACK-67): "37,2", then its small unit.
  const speedPill = element("div", "ovl-pill ovl-speed-pill");
  const speedNumber = element("span", "ovl-speed-number");
  const speedUnit = element("span", "ovl-speed-unit");
  speedPill.append(speedNumber, speedUnit);
  // "Não concluiu" (LIVESTACK-91): the abort text in the clock's place, or
  // in the result line's; its words exactly as configured.
  const abortClockPill = element("div", "ovl-pill ovl-clock-pill");
  const abortClockText = element("span", "ovl-words");
  abortClockPill.append(abortClockText);
  const abortResultPill = element("div", "ovl-pill ovl-result-pill");
  const abortResultText = element("span", "ovl-words");
  abortResultPill.append(abortResultText);
  resultRow.append(resultPill, abortResultPill);
  stage.append(lowerThird, resultRow, clockPill, abortClockPill, speedPill);
  box.append(stage);

  // The clock pill keeps the official time's width while it runs, like the clip's.
  let clockWidthSet = false;
  function fixClockWidth() {
    if (clockWidthSet || !data.clock) return;
    clockUnit.textContent = clockUnitText(data.clock.unit);
    clockUnit.hidden = clockUnit.textContent === "";
    clockDigits.textContent = clockText(data.clock.official_units, data.clock.decimals);
    const width = clockDigits.offsetWidth;
    if (width) {
      clockDigits.style.width = `${width}px`;
      clockWidthSet = true;
    }
  }

  function fieldNumber(name) {
    const field = form.elements[name];
    if (!field) return null;
    const value = parseFloat(field.value);
    return Number.isFinite(value) ? value : null;
  }

  function checked(name, whenAbsent) {
    const field = form.elements[name];
    return field ? field.checked : whenAbsent;
  }

  function updateRole() {
    const parts = roleParts({
      prova: form.elements.prova.value,
      passagem: fieldNumber("passagem"),
      showPass: form.elements.show_pass.checked,
      school: data.school_name,
    });
    rolePill.replaceChildren();
    parts.forEach((part, index) => {
      if (index) rolePill.append(element("span", "ovl-separator", "·"));
      rolePill.append(element("span", part.muted ? "ovl-muted" : "ovl-words", part.text));
    });
    rolePill.hidden = parts.length === 0;
  }

  // The stage over the 16:9 picture the clip will be, fitted in the player.
  function placeStage() {
    const width = video.clientWidth;
    const height = video.clientHeight;
    const scale = Math.min(width / STAGE_WIDTH, height / STAGE_HEIGHT);
    const left = video.offsetLeft + (width - STAGE_WIDTH * scale) / 2;
    const top = video.offsetTop + (height - STAGE_HEIGHT * scale) / 2;
    stage.style.transform = `translate(${left}px, ${top}px) scale(${scale})`;
  }

  // "Vídeo geral" (LIVESTACK-74): the title's lower third, from the form.
  function drawGeneralVideo() {
    const lower = generalLowerThird({
      title: form.elements.general_title?.value,
      secondLine: form.elements.general_second_line?.value,
      prova: form.elements.prova.value,
      noLowerThird: form.elements.no_lower_third?.checked,
    });
    lowerThird.hidden = lower === null;
    namePill.replaceChildren(...(lower?.name ?? []).map((part) => element("span", "ovl-team", part.text)));
    namePill.hidden = namePill.childElementCount === 0;
    rolePill.replaceChildren(...(lower?.role ?? []).map((part) => element("span", "ovl-words", part.text)));
    rolePill.hidden = rolePill.childElementCount === 0;
    resultPill.hidden = true;
    clockPill.hidden = true;
    speedPill.hidden = true;
    abortClockPill.hidden = true;
    abortResultPill.hidden = true;
  }

  // Back from a general video: the car's name pill as the server sent it.
  form.addEventListener("general-video-changed", (event) => {
    if (!event.detail.general) {
      lowerThird.hidden = false;
      fillNameAndResult();
    }
  });

  function draw() {
    const now = video.currentTime;
    const cutIn = player.readMark("in") ?? 0;
    const cutOut = player.readMark("out") ?? Number.POSITIVE_INFINITY;
    stage.hidden = now < cutIn || now > cutOut;
    if (form.elements.general_video?.checked) {
      drawGeneralVideo();
      return;
    }
    updateRole();
    if (data.abort_text && checked("run_aborted", false)) {
      drawAbortedRun(now);
      return;
    }
    abortClockPill.hidden = true;
    abortResultPill.hidden = true;
    const largada = fieldNumber("largada_s");
    const clockOn = data.clock && largada !== null && checked("show_clock", false);
    let clock = null;
    if (clockOn) {
      fixClockWidth();
      clock = clockTextAt(now, largada, data.clock.official_units, data.clock.decimals);
    }
    const resultNow = resultShownNow({
      now,
      clock: clockOn ? data.clock : null,
      largada,
      resultStart: player.resultStart(),
    });
    resultPill.hidden = !(data.result_text && checked("show_pass_result", false) && resultNow);
    clockPill.hidden = clock === null;
    if (clock !== null) clockDigits.textContent = clock;
    drawSpeed(now, clockOn);
  }

  // The speed, only in a clip with a clock, from its start on (as the
  // render lays it on: it may show before the clock's largada). The start
  // is the speed mark, or N s before the form's cut-out (LIVESTACK-68).
  function drawSpeed(now, clockOn) {
    const speedStart = player.speedStart();
    const speedOn = clockOn && data.speed && speedStart !== null && shownFromMarkAt(now, speedStart);
    speedPill.hidden = !speedOn;
    if (speedOn) {
      speedNumber.textContent = data.speed.text;
      speedUnit.textContent = clockUnitText(data.speed.unit);
      speedUnit.hidden = speedUnit.textContent === "";
    }
  }

  // "Não concluiu" ticked (LIVESTACK-91): no result line, and the abort text
  // in the clock's place (the clock stopping at the mark) or the result's.
  function drawAbortedRun(now) {
    const largada = fieldNumber("largada_s");
    const format = data.clock_format;
    const clockOn = Boolean(format) && largada !== null && checked("show_clock", false);
    const shown = abortedRunNow({
      now,
      abortStart: player.abortStart(),
      clockOn,
      largada,
      decimals: format?.decimals ?? 0,
    });
    resultPill.hidden = true;
    // The digits keep no fixed width here: the clock stops at the mark,
    // not at an official time the width could be measured from.
    clockWidthSet = false;
    clockDigits.style.width = "";
    clockPill.hidden = shown.clockText === null;
    if (shown.clockText !== null) {
      clockDigits.textContent = shown.clockText;
      clockUnit.textContent = clockUnitText(format.unit);
      clockUnit.hidden = clockUnit.textContent === "";
    }
    abortClockText.textContent = data.abort_text;
    abortClockPill.hidden = !shown.textInClockPlace;
    abortResultText.textContent = data.abort_text;
    abortResultPill.hidden = !shown.textInResultPlace;
    drawSpeed(now, clockOn);
  }

  let frameRequest = null;
  function loop() {
    draw();
    frameRequest = window.requestAnimationFrame(loop);
  }

  function setOn(on) {
    box.hidden = !on;
    if (frameRequest !== null) window.cancelAnimationFrame(frameRequest);
    frameRequest = null;
    if (on) {
      placeStage();
      loop();
    }
  }

  toggle.addEventListener("change", () => setOn(toggle.checked));
  new ResizeObserver(() => {
    if (!box.hidden) placeStage();
  }).observe(video);
  setOn(toggle.checked);
}
