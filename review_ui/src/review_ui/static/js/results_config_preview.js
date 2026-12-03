// The live preview under each prova's form (LIVESTACK-77).
//
// The admin picks a car and a passagem; the page sends the form's
// configuration, saved or not, to "Testar" (POST
// /review/api/admin/pass-results/preview, which relays the orchestrator's
// POST /admin/pass-results/test) and gets back the texts a render would
// burn in, and why one is missing. This module draws them:
//   * the pills, as the clip shows them at its end (the clock stopped on
//     the official time, the result and the speed on screen), with the
//     very classes, tokens and font of the job page's "Pré-visualizar
//     overlay" (js/overlay_preview.js's parts, css/overlay_preview.css and
//     BajaOvrLay's tokens.css scoped to .overlay-preview);
//   * under them, the sentences: the line or why none, when it appears,
//     where the clock stops, the speed, the fetch, unknown penalty icons,
//     and the car's row as the results API sent it, as a list.
// previewParts() is plain data, tested in Node; the rest builds elements.
import { clockUnitText, nameParts, resultParts, roleParts } from "./overlay_preview.js";

const STAGE_WIDTH = 1920;
// The stage's resize watcher per preview box, so a redraw stops the old one.
const stageWatchers = new WeakMap();

// What the pills show, from the relay's `pills` and the form's prova and passagem.
export function previewParts({ pills, provaName, passagem }) {
  return {
    name: nameParts({ carNumber: pills.car_number, teamName: pills.team_name }),
    role: roleParts({ prova: provaName, passagem, showPass: true, school: pills.school_name }),
    result: pills.result_text ? resultParts(pills.result_text) : [],
    clock: pills.clock ? { digits: pills.clock.text, unit: clockUnitText(pills.clock.unit) } : null,
    speed: pills.speed ? { digits: pills.speed.text, unit: clockUnitText(pills.speed.unit) } : null,
  };
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

// A sentence the server built (escaped there; may hold <strong>, <code>).
function serverSentence(html, className = "") {
  const paragraph = element("p", className);
  paragraph.innerHTML = html;
  return paragraph;
}

// The orchestrator's own English words, marked as such.
function englishDetail(text) {
  const span = element("span", "small", text);
  span.lang = "en";
  return span;
}

// The 1920×1080 stage with the pills, scaled to `frame`'s width (as the
// job page's preview is scaled to the player). Returns its resize watcher.
function drawStage(frame, parts) {
  const scope = element("div", "overlay-preview configurator-overlay");
  const stage = element("div", "ovl-stage");
  const lowerThird = element("div", "ovl-lower-third");
  const namePill = element("div", "ovl-pill ovl-name-pill");
  for (const part of parts.name) {
    namePill.append(element("span", part.kind === "chip" ? "ovl-chip" : "ovl-team", part.text));
  }
  const rolePill = element("div", "ovl-pill ovl-role-pill");
  parts.role.forEach((part, index) => {
    if (index) rolePill.append(element("span", "ovl-separator", "·"));
    rolePill.append(element("span", part.muted ? "ovl-muted" : "ovl-words", part.text));
  });
  namePill.hidden = parts.name.length === 0;
  rolePill.hidden = parts.role.length === 0;
  lowerThird.append(namePill, rolePill);
  stage.append(lowerThird);
  if (parts.result.length) {
    const row = element("div", "ovl-result-row");
    const pill = element("div", "ovl-pill ovl-result-pill");
    for (const part of parts.result) {
      const span = element("span", `ovl-${part.kind}`, part.text);
      if (part.unit) span.append(" ", element("span", "ovl-unit", part.unit));
      pill.append(span);
    }
    row.append(pill);
    stage.append(row);
  }
  if (parts.clock) {
    const pill = element("div", "ovl-pill ovl-clock-pill");
    const line = element("span", "ovl-clock-text");
    const unit = element("span", "ovl-clock-unit", parts.clock.unit);
    unit.hidden = !parts.clock.unit;
    line.append(element("span", "ovl-clock-digits", parts.clock.digits), unit);
    pill.append(line);
    stage.append(pill);
  }
  if (parts.speed) {
    const pill = element("div", "ovl-pill ovl-speed-pill");
    const unit = element("span", "ovl-speed-unit", parts.speed.unit);
    unit.hidden = !parts.speed.unit;
    pill.append(element("span", "ovl-speed-number", parts.speed.digits), unit);
    stage.append(pill);
  }
  scope.append(stage);
  frame.replaceChildren(scope);
  const fit = () => {
    stage.style.transform = `scale(${frame.clientWidth / STAGE_WIDTH})`;
  };
  fit();
  const watcher = new ResizeObserver(fit);
  watcher.observe(frame);
  return watcher;
}

// The car's row(s) as the API sent them: "Coluna: valor (como o site mostra)", one line each.
function drawRows(rows, rowTitle) {
  const list = element("div", "configurator-car-rows");
  rows.forEach((row, index) => {
    const caption = element("p", "hint", rows.length > 1 ? `${rowTitle} ${index + 1}` : rowTitle);
    const cells = element("dl", "configurator-cells");
    for (const [column, raw, display] of row) {
      cells.append(element("dt", "", column));
      const value = element("dd");
      value.append(element("code", "", raw));
      // The site's display HTML (as text) when the API sent one ("—" = none) and it differs.
      const hasDisplay = display && display !== "—" && display !== raw;
      if (hasDisplay) value.append(" ", element("code", "muted", display));
      cells.append(value);
    }
    list.append(caption, cells);
  });
  return list;
}

// Fill `box` with the answer of the preview relay (see routes_admin_pass_results_api.py).
export function drawPreview(box, answer, { provaName, passagem, rowTitle }) {
  stageWatchers.get(box)?.disconnect();
  box.replaceChildren();
  if (answer.refused_html) {
    box.append(serverSentence(answer.refused_html, "error-text"));
    return;
  }
  const frame = element("div", "configurator-stage-frame");
  box.append(frame);
  stageWatchers.set(box, drawStage(frame, previewParts({ pills: answer.pills, provaName, passagem })));
  if (answer.line) {
    box.append(element("p", "pass-pill configurator-line", answer.line));
  } else if (answer.problem) {
    const paragraph = element("p", "configurator-problem", answer.problem);
    if (answer.detail) paragraph.append(" ", englishDetail(answer.detail));
    box.append(paragraph);
  }
  for (const key of ["result_timing_html", "clock_html", "speed_html", "fetched_html"]) {
    if (answer[key]) box.append(serverSentence(answer[key], key === "fetched_html" ? "hint" : ""));
  }
  if (answer.fetch_warning) {
    const warning = element("p", "warning-text", answer.fetch_warning);
    if (answer.fetch_error) warning.append(" ", englishDetail(answer.fetch_error));
    box.append(warning);
  }
  if (answer.unknown_penalties) box.append(element("p", "warning-text", answer.unknown_penalties));
  if (answer.rows?.length) box.append(drawRows(answer.rows, rowTitle));
}
