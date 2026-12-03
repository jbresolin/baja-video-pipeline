// Configurações → "Resultados das passagens": the form per prova (LIVESTACK-77).
//
// The block's plain HTML is the JSON box with "Salvar" and "Testar"
// (templates/admin/_pass_results.html), which works without this script.
// With it, the block opens on a form instead, and the JSON box becomes
// "Avançado (JSON)":
//   * the form is drawn from the box's JSON (js/results_config_fields.js,
//     js/results_config_render.js) and every change is written straight
//     back into the box (js/results_config_model.js, _changes.js), so
//     "Salvar" saves the box exactly as before: one save, the same stored
//     text, the same admin history;
//   * after each change the orchestrator's own check runs on the text and
//     each problem shows beside its field (js/results_config_problems.js);
//   * under each open prova, a car and a passagem give a live "Testar" of
//     the unsaved form, drawn with the overlay's theme (_preview.js);
//   * "Avançado (JSON)" shows the box; back to the form reads it again.
//     A text the form cannot read (not JSON, not an object) stays in the
//     JSON view and says why.
import { t } from "./text.js";
import { withAction, withProvaAdded } from "./results_config_changes.js";
import { penaltiesCard, provaCard, provasToAdd } from "./results_config_fields.js";
import {
  configText,
  configuredProvaIds,
  provaTable,
  readConfigText,
  topKeysOnlyInJson,
  withFieldInput,
} from "./results_config_model.js";
import { createPreviews } from "./results_config_preview_panel.js";
import { showProblemsOnTheForm } from "./results_config_problems.js";
import { element, problemBox, renderField, renderSection } from "./results_config_render.js";
import {
  CHECK_DELAY_MS,
  fetchCheck,
  fetchColumns,
  fetchTables,
  isTableId,
  pausedCaller,
} from "./results_config_requests.js";

export function setupConfigurator({ root, textarea, viewSwitch, jsonView, pageData }) {
  const state = {
    document: null,
    // The event's tables ([{short_id, label}]) or null when not listed.
    tables: null,
    tablesError: null,
    // Per table id: {columns} once loaded, {loading: true}, or {problemHtml, detail}.
    columns: {},
    problems: [],
    checkFailed: null,
    // The provas whose form is open (and "(penalties)" for the penalty names).
    open: new Set(),
  };
  const previews = createPreviews({ root, textarea, pageData });

  // --- The check ---

  const check = pausedCaller(CHECK_DELAY_MS, () => fetchCheck(textarea.value), (answer) => {
    state.checkFailed = answer.ok ? null : answer.message;
    state.problems = answer.ok ? answer.data.problems : [];
    showProblems();
  });

  function showProblems() {
    showProblemsOnTheForm(root, state.problems, state.checkFailed);
  }

  // --- Tables and columns ---

  async function loadTables() {
    const answer = await fetchTables();
    state.tables = answer.ok && answer.data.tables.length ? answer.data.tables : null;
    state.tablesError = answer.ok ? answer.data.error_html : answer.message;
    render();
  }

  async function loadColumns(shortId, { again = false } = {}) {
    if (!isTableId(shortId)) return;
    const known = state.columns[shortId];
    if (known && (known.loading || !again)) return;
    state.columns[shortId] = { loading: true };
    const answer = await fetchColumns(shortId);
    if (!answer.ok) state.columns[shortId] = { problemHtml: answer.message };
    else if (answer.data.problem_html) {
      state.columns[shortId] = { problemHtml: answer.data.problem_html, detail: answer.data.detail };
    } else state.columns[shortId] = { columns: answer.data.columns, loadedHtml: answer.data.loaded_html };
    render();
  }

  // The tables an open prova uses: its own, and its speed's.
  function loadColumnsOfOpenProvas() {
    for (const provaId of state.open) {
      const entry = state.document.provas?.[provaId];
      if (!entry || typeof entry !== "object") continue;
      loadColumns(provaTable(provaId, entry));
      if (entry.speed && typeof entry.speed.resultado === "string") loadColumns(entry.speed.resultado);
    }
  }

  // The line under a table or column field: loading, loaded, or why not.
  function tableStatus(shortId) {
    const status = state.columns[shortId];
    if (!shortId || !status) return null;
    if (status.loading) {
      return element("p", "hint", t("script.configurator.columns.loading", { table: shortId }));
    }
    const line = element("p", status.problemHtml ? "warning-text" : "hint");
    line.innerHTML = status.problemHtml ?? status.loadedHtml ?? "";
    if (status.detail) {
      const detail = element("span", "small", status.detail);
      detail.lang = "en";
      line.append(" ", detail);
    }
    return line;
  }

  function formContext() {
    const columnsByTable = {};
    for (const [shortId, status] of Object.entries(state.columns)) {
      if (status.columns) columnsByTable[shortId] = status.columns;
    }
    return {
      provas: pageData.provas,
      configuredIds: new Set(configuredProvaIds(state.document)),
      tables: state.tables,
      columnsByTable,
    };
  }

  // --- Changes ---

  function changed(document, { rebuild }) {
    state.document = document;
    textarea.value = configText(document);
    if (rebuild) render();
    check.soon();
    for (const provaId of state.open) previews.soon(provaId);
  }

  const callbacks = {
    onInput(field, value, rebuild) {
      changed(withFieldInput(state.document, field.segments, value, field.write), { rebuild });
      if (field.control === "table") loadColumns(value);
    },
    onAction(action, value) {
      if (action.name === "remove_prova") {
        const question = t("script.configurator.confirm_remove", { prova: action.provaId });
        if (!window.confirm(question)) return;
      }
      if (action.name === "rename_prova" && state.open.delete(action.provaId)) state.open.add(value);
      changed(withAction(state.document, action, value), { rebuild: true });
      loadColumnsOfOpenProvas();
    },
    onRows(field, rows) {
      changed(withAction(state.document, field.rowsAction, rows), { rebuild: false });
    },
    onLoadTable(shortId) {
      loadColumns(shortId, { again: true });
    },
  };

  // --- Drawing the form ---

  function provaElement(provaId, entry, context) {
    const card = provaCard(provaId, entry, context);
    const details = element("details", "configurator-card");
    details.dataset.path = card.path;
    details.open = state.open.has(provaId);
    const summary = element("summary", "", card.title);
    const badge = element("span", "problem-count");
    badge.dataset.problemCount = provaId;
    summary.append(" ", badge);
    details.append(summary, problemBox());
    details.addEventListener("toggle", () => {
      if (details.open) {
        state.open.add(provaId);
        loadColumnsOfOpenProvas();
        previews.soon(provaId);
      } else state.open.delete(provaId);
    });
    for (const section of card.sections) details.append(renderSection(section, callbacks, tableStatus));
    if (card.onlyInJson.length) {
      const keys = card.onlyInJson.join(", ");
      details.append(element("p", "hint", t("script.configurator.only_in_json", { keys })));
    }
    if (card.sections.length) details.append(previews.block(provaId));
    const remove = element("button", "link-button danger", t("script.configurator.remove_prova"));
    remove.type = "button";
    remove.addEventListener("click", () => callbacks.onAction({ name: "remove_prova", provaId }, null));
    details.append(remove);
    return details;
  }

  function addProvaLine() {
    const line = element("div", "inline-fields configurator-add");
    const choices = provasToAdd(state.document, pageData.provas);
    if (!choices.length) {
      line.append(element("p", "hint", t("script.configurator.add.none")));
      return line;
    }
    const select = element("select");
    for (const choice of choices) select.append(new Option(choice.label, choice.value));
    const add = element("button", "", t("script.configurator.add"));
    add.type = "button";
    add.addEventListener("click", () => {
      state.open.add(select.value);
      changed(withProvaAdded(state.document, select.value), { rebuild: true });
      loadColumnsOfOpenProvas();
    });
    line.append(select, add);
    return line;
  }

  function render() {
    // Nothing to draw while the JSON box cannot be read (the JSON view says why).
    if (!state.document) return;
    // Keep the admin's place: the control with the focus, and its cursor.
    const focused = document.activeElement;
    const focusKey = root.contains(focused) ? focused.dataset.focus : null;
    const cursor = focusKey && "selectionStart" in focused ? [focused.selectionStart, focused.selectionEnd] : null;

    const context = formContext();
    const parts = [problemBox()];
    const topOnly = topKeysOnlyInJson(state.document);
    if (topOnly.length) {
      parts.push(element("p", "hint", t("script.configurator.only_in_json", { keys: topOnly.join(", ") })));
    }
    if (state.tablesError) {
      const line = element("p", "warning-text");
      line.innerHTML = state.tablesError;
      parts.push(line);
    }
    const penalties = element("details", "configurator-card penalties-card");
    penalties.append(element("summary", "", t("script.configurator.penalty_names.title")));
    penalties.open = state.open.has("(penalties)");
    penalties.addEventListener("toggle", () => {
      if (penalties.open) state.open.add("(penalties)");
      else state.open.delete("(penalties)");
    });
    penalties.append(renderField(penaltiesCard(state.document), callbacks, tableStatus));
    parts.push(penalties);
    const ids = configuredProvaIds(state.document);
    if (!ids.length) parts.push(element("p", "hint", t("script.configurator.no_provas")));
    for (const provaId of ids) parts.push(provaElement(provaId, state.document.provas[provaId], context));
    const save = element("button", "primary", t("script.configurator.save"));
    save.type = "submit";
    save.name = "action";
    save.value = "save";
    parts.push(addProvaLine(), element("p", "configurator-summary"), save);
    root.replaceChildren(...parts);

    for (const provaId of state.open) previews.draw(provaId);
    showProblems();
    const again = focusKey && root.querySelector(`[data-focus="${CSS.escape(focusKey)}"]`);
    if (again) {
      again.focus();
      if (cursor && "setSelectionRange" in again && again.type === "text") again.setSelectionRange(...cursor);
    }
  }

  // --- The two views ---

  const note = element("p", "warning-text configurator-note");
  note.hidden = true;
  viewSwitch.after(note);

  function showView(view) {
    root.hidden = view !== "form";
    jsonView.hidden = view !== "json";
    for (const button of viewSwitch.querySelectorAll("[data-view]")) {
      button.setAttribute("aria-pressed", String(button.dataset.view === view));
    }
  }

  // Read the JSON box into the form; false (and the reason said) when it cannot be.
  function openForm() {
    const read = readConfigText(textarea.value);
    note.hidden = read.ok;
    if (!read.ok) {
      note.textContent = t(`script.configurator.cannot_read.${read.reason}`);
      showView("json");
      return false;
    }
    state.document = read.document;
    render();
    showView("form");
    check.now();
    loadColumnsOfOpenProvas();
    return true;
  }

  viewSwitch.addEventListener("click", (event) => {
    const button = event.target.closest("[data-view]");
    if (!button) return;
    if (button.dataset.view === "form") openForm();
    else {
      note.hidden = true;
      showView("json");
    }
  });

  viewSwitch.hidden = false;
  openForm();
  loadTables();
  return { state, render, openForm };
}

const root = document.getElementById("pass-results-configurator");
if (root) {
  setupConfigurator({
    root,
    textarea: document.getElementById("config_text"),
    viewSwitch: document.getElementById("pass-results-views"),
    jsonView: document.getElementById("pass-results-json"),
    pageData: JSON.parse(document.getElementById("pass-results-configurator-data").textContent),
  });
}
