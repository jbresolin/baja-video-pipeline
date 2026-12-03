// Where each problem of the configuration shows on the form (LIVESTACK-77).
//
// The orchestrator's check (POST /admin/pass-results/check, relayed by the
// review UI with its pt-BR sentence) names each problem's place as a path,
// "provas.MAN.result.decimals". The form marks every field, row and
// section with the path it is about (js/results_config_fields.js), so a
// problem shows beside the field of the same path. A path with no field
// of its own (a misspelt key, "provas.MAN.result.colum"; a word of a
// verdict) shows on the nearest place that has one: its row, its block,
// its prova, and at worst the top of the form, so no problem is ever lost.
// The first functions are plain data (tested in Node); the last one puts
// the sentences on the page.
import { t } from "./text.js";
import { element } from "./results_config_render.js";

// "provas.MAN.result.extra[0].unit" → "provas.MAN.result.extra[0]" →
// "provas.MAN.result.extra" → "provas.MAN.result" → … → "".
export function parentPath(path) {
  const index = path.match(/\[\d+\]$/);
  if (index) return path.slice(0, -index[0].length);
  const dot = path.lastIndexOf(".");
  return dot === -1 ? "" : path.slice(0, dot);
}

// The place on the form for a problem at `path`: itself, or its nearest parent there.
export function placeOnTheForm(path, pathsOnTheForm) {
  let place = path ?? "";
  while (place && !pathsOnTheForm.has(place)) place = parentPath(place);
  return place;
}

// Problems ({path, message_html}) grouped by the place they show at:
// a Map of place → [messages], in the check's order.
export function problemsByPlace(problems, pathsOnTheForm) {
  const byPlace = new Map();
  for (const problem of problems) {
    const place = placeOnTheForm(problem.path, pathsOnTheForm);
    if (!byPlace.has(place)) byPlace.set(place, []);
    byPlace.get(place).push(problem.message_html);
  }
  return byPlace;
}

// How many problems each prova has ("provas.MAN…" → "MAN"), for its card's title.
export function problemCountByProva(problems) {
  const counts = {};
  for (const problem of problems) {
    const found = /^provas\.([^.[\]]+)/.exec(problem.path ?? "");
    if (found) counts[found[1]] = (counts[found[1]] ?? 0) + 1;
  }
  return counts;
}

// --- On the page ---

// Every problem in the box of its place, each prova's count, and the summary line.
export function showProblemsOnTheForm(root, problems, checkFailed) {
  for (const box of root.querySelectorAll(".field-problem")) box.replaceChildren();
  const places = new Set([...root.querySelectorAll("[data-path]")].map((node) => node.dataset.path));
  places.add("");
  for (const [place, messages] of problemsByPlace(problems, places)) {
    // Every place with a data-path has its own box as a direct child (results_config_render.js).
    const holder = place === "" ? root : root.querySelector(`[data-path="${CSS.escape(place)}"]`);
    const target = holder.querySelector(":scope > .field-problem");
    for (const message of messages) {
      const line = element("p", "error-text");
      line.innerHTML = message;
      target.append(line);
    }
  }
  const counts = problemCountByProva(problems);
  for (const badge of root.querySelectorAll("[data-problem-count]")) {
    const count = counts[badge.dataset.problemCount] ?? 0;
    const key = count === 1 ? "script.configurator.problems.one" : "script.configurator.problems.other";
    badge.textContent = count ? t(key, { count }) : "";
  }
  const summary = root.querySelector(".configurator-summary");
  if (!summary) return;
  if (checkFailed) {
    summary.textContent = t("script.configurator.check_failed", { reason: checkFailed });
  } else if (problems.length === 1) {
    summary.textContent = t("script.configurator.summary.problems.one");
  } else if (problems.length) {
    summary.textContent = t("script.configurator.summary.problems.other", { count: problems.length });
  } else {
    summary.textContent = t("script.configurator.summary.ok");
  }
  summary.classList.toggle("error-text", Boolean(checkFailed || problems.length));
}
