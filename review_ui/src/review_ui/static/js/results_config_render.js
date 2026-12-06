// The pass-results form's elements, built from the field descriptions (LIVESTACK-77).
//
// js/results_config_fields.js says what to show; this module makes the
// elements and reports what the admin does through four callbacks:
//   onInput(field, value, rebuild)  a field with `segments` + `write` changed;
//                             `rebuild` is false while typing (the form is
//                             not rebuilt under the cursor), true for a choice
//   onAction(action, value)   a change of shape (a mode, a block, a row added)
//   onRows(field, rows)       a row of a map was typed in (verdict words, penalties)
//   onLoadTable(shortId)      "Carregar" next to a typed table id
// Every place a problem can show (a field, a row, a section, a prova) has
// `data-path` and a `.field-problem` child that js/results_configurator.js
// fills from the check. The controls belong to no form (their `form`
// attribute names one that does not exist), so the Settings form never
// sends them and Enter in a field does not save: only the JSON box,
// which the form keeps up to date, is saved.
// `data-focus` names each control, so the form can be rebuilt (columns
// loaded, a mode changed) without losing the admin's place.
import { t } from "./text.js";
import { rowsWithRepeatedKeys } from "./results_config_model.js";

// The id of a form that does not exist: the controls' form owner (see above).
const NO_FORM = "pass-results-configurator-controls";

export function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  if (tag === "input" || tag === "select") node.setAttribute("form", NO_FORM);
  return node;
}

// The empty box a problem's sentence goes in.
export function problemBox() {
  const box = element("div", "field-problem");
  box.setAttribute("role", "alert");
  return box;
}

function option(value, label, { disabled = false } = {}) {
  const node = element("option", "", label);
  node.value = value;
  node.disabled = disabled;
  return node;
}

function selectOf(choices, value) {
  const select = element("select");
  for (const choice of choices) select.append(option(choice.value, choice.label, choice));
  select.value = value;
  return select;
}

function textInput(value, type = "text") {
  const input = element("input");
  input.type = type;
  input.value = value;
  input.autocomplete = "off";
  input.spellcheck = false;
  return input;
}

// --- One field ---

// A field's frame: label, the control, its hint, its problem box.
function fieldFrame(field, control) {
  const frame = element("div", "config-field");
  if (field.path) frame.dataset.path = field.path;
  const label = element("label", "", field.label);
  label.append(control);
  frame.append(label);
  if (field.hint) frame.append(element("p", "hint", field.hint));
  frame.append(problemBox());
  return frame;
}

function checkboxField(field, callbacks) {
  const frame = element("div", "config-field check-field");
  if (field.path) frame.dataset.path = field.path;
  const input = element("input");
  input.type = "checkbox";
  input.checked = field.value;
  input.disabled = Boolean(field.disabled);
  input.dataset.focus = field.path ?? `${field.action?.name}:${field.action?.provaId}`;
  input.addEventListener("change", () => report(field, input.checked, callbacks));
  const label = element("label", "check");
  label.append(input, ` ${field.label}`);
  frame.append(label);
  if (field.hint) frame.append(element("p", "hint", field.hint));
  frame.append(problemBox());
  return frame;
}

function radioField(field, callbacks) {
  const frame = element("fieldset", "config-field choices");
  if (field.path) frame.dataset.path = field.path;
  frame.append(element("legend", "", field.label));
  // The name only groups the radios (they belong to no form, so it is never sent).
  const group = `${field.action.name}:${field.action.provaId ?? ""}`;
  for (const choice of field.options) {
    const input = element("input");
    input.type = "radio";
    input.name = group;
    input.value = choice.value;
    input.checked = choice.value === field.value;
    input.disabled = Boolean(choice.disabled);
    input.dataset.focus = `${group}:${choice.value}`;
    input.addEventListener("change", () => callbacks.onAction(field.action, choice.value));
    const label = element("label", "check");
    label.append(input, ` ${choice.label}`);
    frame.append(label);
  }
  if (field.hint) frame.append(element("p", "hint", field.hint));
  frame.append(problemBox());
  return frame;
}

// A choice made (a list, a box): a change of shape, or a value; the form is rebuilt.
function report(field, value, callbacks) {
  if (field.action) callbacks.onAction(field.action, value);
  else callbacks.onInput(field, value, true);
}

// A text or number input; it writes on every keystroke, without rebuilding the form.
function inputField(field, callbacks) {
  const input = textInput(field.value, field.control === "number" ? "number" : "text");
  if (field.control === "number") {
    input.min = String(field.min);
    input.max = String(field.max);
    input.step = String(field.step);
    input.inputMode = "decimal";
  }
  input.dataset.focus = field.path;
  input.addEventListener("input", () => callbacks.onInput(field, input.value, false));
  return fieldFrame(field, input);
}

function selectField(field, callbacks) {
  const select = selectOf(field.options, field.value);
  select.dataset.focus = field.path ?? `${field.action?.name}:${field.action?.provaId}:${field.action?.index ?? ""}`;
  select.addEventListener("change", () => report(field, select.value, callbacks));
  return fieldFrame(field, select);
}

// A column: the table's real columns when loaded, else a text field.
function columnField(field, callbacks, tableStatus) {
  if (!field.columns) {
    const frame = inputField({ ...field, control: "text" }, callbacks);
    const status = tableStatus(field.table);
    if (status) frame.insertBefore(status, frame.querySelector(".field-problem"));
    return frame;
  }
  const empty = field.optional ? t("script.configurator.column.none") : t("script.configurator.column.choose");
  const choices = [{ value: "", label: empty }];
  for (const column of field.columns) choices.push({ value: column.header, label: column.label });
  if (field.value && !field.columns.some((column) => column.header === field.value)) {
    choices.push({ value: field.value, label: t("script.configurator.column.not_in_table", { column: field.value }) });
  }
  const select = selectOf(choices, field.value);
  select.dataset.focus = field.path;
  select.addEventListener("change", () => callbacks.onInput(field, select.value, true));
  return fieldFrame(field, select);
}

// A results table: the event's list when the API gave one, else a text field and "Carregar".
function tableField(field, callbacks, tableStatus) {
  let frame;
  if (field.tables && field.tables.length) {
    const choices = [];
    if (!field.value) choices.push({ value: "", label: t("script.configurator.table.choose") });
    for (const table of field.tables) choices.push({ value: table.short_id, label: table.label });
    if (field.value && !field.tables.some((table) => table.short_id === field.value)) {
      choices.push({ value: field.value, label: t("script.configurator.table.not_listed", { table: field.value }) });
    }
    const select = selectOf(choices, field.value);
    select.dataset.focus = field.path;
    select.addEventListener("change", () => callbacks.onInput(field, select.value, true));
    frame = fieldFrame(field, select);
  } else {
    const input = textInput(field.value);
    input.maxLength = 3;
    input.size = 4;
    input.dataset.focus = field.path;
    input.addEventListener("input", () => callbacks.onInput(field, input.value.trim(), false));
    const load = element("button", "", t("script.configurator.table.load"));
    load.type = "button";
    load.addEventListener("click", () => callbacks.onLoadTable(input.value.trim()));
    const line = element("span", "inline-fields");
    line.append(input, load);
    frame = fieldFrame(field, line);
  }
  const status = tableStatus(field.value);
  if (status) frame.insertBefore(status, frame.querySelector(".field-problem"));
  return frame;
}

// --- Rows of a map (verdict words, penalty names) and items (extras) ---

function readRows(list, parts) {
  return [...list.querySelectorAll(":scope > .config-row")].map((row) => {
    const values = {};
    for (const part of parts) values[part.name] = row.querySelector(`[data-part="${part.name}"]`).value;
    // A verdict word's text, or a penalty's {one, other}.
    const value = "value" in values ? values.value : { one: values.one, other: values.other };
    return [values.key, value];
  });
}

// After typing: each row's problem place follows its key, and repeated keys are said.
function refreshRows(list, field) {
  const rows = [...list.querySelectorAll(":scope > .config-row")];
  const repeated = new Set(rowsWithRepeatedKeys(readRows(list, field.parts)));
  rows.forEach((row, index) => {
    const key = row.querySelector('[data-part="key"]').value;
    row.dataset.path = `${field.path}.${key}`;
    for (const input of row.querySelectorAll("[data-part]")) {
      if (input.dataset.part !== "key" && input.dataset.part !== "value") {
        input.closest(".config-part").dataset.path = `${field.path}.${key}.${input.dataset.part}`;
      }
    }
    row.querySelector(".row-note").hidden = !repeated.has(index);
  });
}

function rowsField(field, callbacks) {
  const frame = element("fieldset", "config-field config-rows");
  frame.dataset.path = field.path;
  frame.append(element("legend", "", field.label));
  if (field.hint) frame.append(element("p", "hint", field.hint));
  frame.append(problemBox());
  const list = element("div", "config-row-list");
  const send = () => callbacks.onRows(field, readRows(list, field.parts));
  field.rows.forEach((row, index) => {
    const line = element("div", "config-row");
    line.dataset.path = row.path;
    for (const part of field.parts) {
      const input = textInput(row.values[part.name]);
      input.dataset.part = part.name;
      input.dataset.focus = `${field.path}#${index}.${part.name}`;
      input.addEventListener("input", () => {
        refreshRows(list, field);
        send();
      });
      const holder = element("div", "config-part");
      if (row.partPaths?.[part.name]) holder.dataset.path = row.partPaths[part.name];
      const label = element("label", "", part.label);
      label.append(input);
      holder.append(label, problemBox());
      line.append(holder);
    }
    const remove = element("button", "link-button", t("script.configurator.remove"));
    remove.type = "button";
    remove.addEventListener("click", () => {
      const rows = readRows(list, field.parts).filter((_, position) => position !== index);
      callbacks.onAction(field.rowsAction, rows);
    });
    const note = element("p", "row-note warning-text", t("script.configurator.repeated_key"));
    note.hidden = true;
    line.append(remove, note, problemBox());
    list.append(line);
  });
  const add = element("button", "", field.addLabel);
  add.type = "button";
  add.addEventListener("click", () => {
    const empty = field.parts.length === 2 ? ["", ""] : ["", { one: "", other: "" }];
    callbacks.onAction(field.rowsAction, [...readRows(list, field.parts), empty]);
  });
  frame.append(list, add);
  refreshRows(list, field);
  return frame;
}

function groupField(field, callbacks, tableStatus) {
  const frame = element("fieldset", "config-field config-group");
  frame.dataset.path = field.path;
  frame.append(element("legend", "", field.label));
  if (field.hint) frame.append(element("p", "hint", field.hint));
  frame.append(problemBox());
  for (const item of field.items) {
    const box = element("div", "config-item");
    box.dataset.path = item.path;
    box.append(problemBox());
    for (const inner of item.fields) box.append(renderField(inner, callbacks, tableStatus));
    if (item.removeAction) {
      const remove = element("button", "link-button", t("script.configurator.remove"));
      remove.type = "button";
      remove.addEventListener("click", () => callbacks.onAction(item.removeAction, null));
      box.append(remove);
    }
    frame.append(box);
  }
  const add = element("button", "", field.addLabel);
  add.type = "button";
  // Switched off when one more item would be refused (the hint says why).
  add.disabled = Boolean(field.addDisabled);
  add.addEventListener("click", () => callbacks.onAction(field.addAction, null));
  frame.append(add);
  return frame;
}

// Any field description as its element. `tableStatus(shortId)` gives the
// line saying whether a table's columns are loaded (or why not), or null.
export function renderField(field, callbacks, tableStatus) {
  switch (field.control) {
    case "text":
    case "number":
      return inputField(field, callbacks);
    case "checkbox":
      return checkboxField(field, callbacks);
    case "radio":
      return radioField(field, callbacks);
    case "select":
      return selectField(field, callbacks);
    case "column":
      return columnField(field, callbacks, tableStatus);
    case "table":
      return tableField(field, callbacks, tableStatus);
    case "rows":
      return rowsField(field, callbacks);
    case "group":
      return groupField(field, callbacks, tableStatus);
    default:
      return element("p", "hint", field.label);
  }
}

// A section of a prova's form ("Resultado na tarja", "Cronômetro", …).
export function renderSection(section, callbacks, tableStatus) {
  const box = element("fieldset", "configurator-section");
  if (section.path) box.dataset.path = section.path;
  box.append(element("legend", "", section.title), problemBox());
  for (const field of section.fields) box.append(renderField(field, callbacks, tableStatus));
  return box;
}
