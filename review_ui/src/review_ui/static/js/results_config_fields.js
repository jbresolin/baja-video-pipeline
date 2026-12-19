// Which fields the pass-results form shows, as plain data (LIVESTACK-77).
//
// For one prova (or the shared penalty names), this module says which
// fields there are, in which order, with their label, current value, the
// choices of a list, whether they are switched off and why, and how a
// change is written back (js/results_config_model.js). It touches no page
// element: js/results_config_render.js turns these descriptions into the
// form, so what the form offers can be tested in Node.
//
// A field description:
//   path      where the check's problems about it land ("provas.MAN.result.unit");
//             null for a control no rule is about (a mode, a block's switch)
//   control   "text" | "number" | "checkbox" | "radio" | "select" | "column"
//             | "table" | "rows" | "group" | "note"
//   label, hint, value, options (for "radio" and "select"), disabled
//   segments + write   a value written in place (withFieldInput in
//             js/results_config_model.js), or
//   action    a change of shape (withAction in js/results_config_changes.js:
//             a block on or off, a mode, an extra added)
// "column" offers the chosen table's real columns once they are loaded
// (`columns`, null until then: a text field); "table" offers the event's
// tables (`tables`, null when the API did not list them: a text field
// with "Carregar"). "rows" is a map edited as rows (verdict words,
// penalty names: `parts` per row, read back together into `rowsAction`);
// "group" is a list of items with their own fields (the extra columns,
// the alternatives of LIVESTACK-89; `addDisabled` switches its "add" off).
// "note" is a sentence (a block only the JSON can edit).
import { t } from "./text.js";
import {
  columnField,
  decimalsField,
  path,
  secondsField,
  textOf,
  unitField,
} from "./results_config_field_parts.js";
import {
  configuredProvaIds,
  isObject,
  provaKeysOnlyInJson,
  provaTable,
  resultKind,
  rowsOfMap,
  speedMode,
} from "./results_config_model.js";
import { resultSection } from "./results_config_result_fields.js";

// "Manobrabilidade (MAN)", or "MAN (não sincronizada)" for an id no synced prova has.
export function provaLabel(provaId, provas) {
  const synced = provas.find((prova) => prova.id === provaId);
  return synced
    ? t("script.configurator.prova_option", { name: synced.name, id: provaId })
    : t("script.configurator.prova_not_synced", { id: provaId });
}

// What a run that was not completed shows when the prova sets no
// `abort_text` (LIVESTACK-91; shared.models.DEFAULT_ABORT_TEXT).
export const DEFAULT_ABORT_TEXT = "NÃO CONCLUIU";

// The provas "Adicionar prova" offers: synced, not configured yet.
export function provasToAdd(document, provas) {
  const configured = new Set(configuredProvaIds(document));
  return provas
    .filter((prova) => !configured.has(prova.id))
    .map((prova) => ({ value: prova.id, label: provaLabel(prova.id, provas) }));
}

// --- One prova ---

// Everything the form shows for one prova: a title, its sections, the keys
// only the JSON shows. `context` = {provas: the synced provas [{id, name}],
// configuredIds: a Set of the configured ids, tables: the event's tables
// or null, columnsByTable: {"MAN": [columns]} for the tables loaded}.
export function provaCard(provaId, entry, context) {
  const card = {
    provaId,
    path: path(provaId),
    title: provaLabel(provaId, context.provas),
    onlyInJson: provaKeysOnlyInJson(entry),
    sections: [],
  };
  if (!isObject(entry)) return card;
  card.sections = [
    basicsSection(provaId, entry, context),
    resultSection(provaId, entry, context),
    clockSection(provaId, entry, context),
    speedSection(provaId, entry, context),
  ];
  return card;
}

// The prova, its table, how runs are read, and the job page's default.
function basicsSection(provaId, entry, context) {
  // Another configured prova is not offered: one entry per prova.
  const choices = context.provas
    .filter((prova) => prova.id === provaId || !context.configuredIds.has(prova.id))
    .map((prova) => ({ value: prova.id, label: provaLabel(prova.id, context.provas) }));
  if (!choices.some((choice) => choice.value === provaId)) {
    choices.unshift({ value: provaId, label: provaLabel(provaId, context.provas) });
  }
  const runs = entry.runs ?? "list_columns";
  const runsChoices = [
    { value: "list_columns", label: t("script.configurator.runs.list_columns") },
    { value: "rows", label: t("script.configurator.runs.rows") },
  ];
  if (!runsChoices.some((choice) => choice.value === runs)) {
    runsChoices.push({ value: textOf(runs), label: textOf(runs) });
  }
  return {
    key: "basics",
    title: t("script.configurator.section.prova"),
    fields: [
      {
        path: null, control: "select", label: t("script.configurator.prova"),
        value: provaId, options: choices, action: { name: "rename_prova", provaId },
      },
      {
        path: path(provaId, "resultado"), control: "table",
        label: t("script.configurator.table"), hint: t("script.configurator.table.hint"),
        value: provaTable(provaId, entry), tables: context.tables,
        segments: ["provas", provaId, "resultado"], write: { type: "text", fallback: provaId },
      },
      {
        path: path(provaId, "runs"), control: "select", label: t("script.configurator.runs"),
        value: textOf(runs), options: runsChoices,
        segments: ["provas", provaId, "runs"], write: { type: "text", fallback: "list_columns" },
      },
      {
        path: path(provaId, "show_by_default"), control: "checkbox",
        label: t("script.configurator.show_by_default"),
        hint: t("script.configurator.show_by_default.hint"),
        value: entry.show_by_default !== false,
        segments: ["provas", provaId, "show_by_default"], write: { type: "bool", fallback: true },
      },
      // "Não concluiu" (LIVESTACK-91): written as typed, case kept; the
      // default is not written unless the key was already there.
      {
        path: path(provaId, "abort_text"), control: "text",
        label: t("script.configurator.abort_text"),
        hint: t("script.configurator.abort_text.hint"),
        value: textOf(entry.abort_text, DEFAULT_ABORT_TEXT),
        segments: ["provas", provaId, "abort_text"],
        write: { type: "text", fallback: DEFAULT_ABORT_TEXT },
      },
    ],
  };
}

function clockSection(provaId, entry, context) {
  const hasClock = "clock" in entry;
  const isVerdict = resultKind(entry) === "verdict";
  const section = {
    key: "clock",
    path: path(provaId, "clock"),
    title: t("script.configurator.section.clock"),
    fields: [
      {
        path: null, control: "checkbox", label: t("script.configurator.clock.on"),
        hint: isVerdict ? t("script.configurator.clock.not_with_verdict") : t("script.configurator.clock.hint"),
        value: hasClock, disabled: isVerdict && !hasClock, action: { name: "clock", provaId },
      },
    ],
  };
  if (!hasClock) return section;
  if (!isObject(entry.clock)) {
    section.fields.push({ control: "note", label: t("script.configurator.block_only_in_json") });
    return section;
  }
  const at = (...rest) => ["provas", provaId, "clock", ...rest];
  section.fields.push(
    columnField(path(provaId, "clock.column"), at("column"), t("script.configurator.column"),
      entry.clock.column ?? "", provaTable(provaId, entry), context),
    decimalsField(path(provaId, "clock.decimals"), at("decimals"), entry.clock.decimals),
    unitField(path(provaId, "clock.unit"), at("unit"), entry.clock.unit, "s", "script.configurator.clock.unit.hint"),
  );
  return section;
}

function speedSection(provaId, entry, context) {
  const hasSpeed = "speed" in entry;
  const hasClock = "clock" in entry;
  const section = {
    key: "speed",
    path: path(provaId, "speed"),
    title: t("script.configurator.section.speed"),
    fields: [
      {
        path: null, control: "checkbox", label: t("script.configurator.speed.on"),
        hint: t("script.configurator.speed.hint"),
        value: hasSpeed, disabled: !hasClock && !hasSpeed, action: { name: "speed", provaId },
      },
    ],
  };
  if (!hasSpeed) return section;
  if (!isObject(entry.speed)) {
    section.fields.push({ control: "note", label: t("script.configurator.block_only_in_json") });
    return section;
  }
  const speed = entry.speed;
  const at = (...rest) => ["provas", provaId, "speed", ...rest];
  const speedTable = textOf(speed.resultado);
  const mode = speedMode(speed);
  section.fields.push(
    {
      path: path(provaId, "speed.resultado"), control: "table",
      label: t("script.configurator.speed.table"), value: speedTable, tables: context.tables,
      segments: at("resultado"), write: { type: "text" },
    },
    columnField(path(provaId, "speed.column"), at("column"), t("script.configurator.column"),
      speed.column ?? "", speedTable, context),
    unitField(path(provaId, "speed.unit"), at("unit"), speed.unit, ""),
    decimalsField(path(provaId, "speed.decimals"), at("decimals"), speed.decimals),
    {
      path: null, control: "radio", label: t("script.configurator.speed.mode"),
      value: mode, action: { name: "speed_mode", provaId },
      options: [
        { value: "mark", label: t("script.configurator.speed.mark") },
        { value: "end", label: t("script.configurator.start.end") },
      ],
    },
  );
  if (mode === "end") {
    section.fields.push(secondsField(path(provaId, "speed.seconds_before_end"),
      at("seconds_before_end"), speed.seconds_before_end));
  }
  return section;
}

// --- The penalty names, shared by every prova ---

export function penaltiesCard(document) {
  return {
    path: "penalties", control: "rows", rowsAction: { name: "penalty_rows" },
    label: t("script.configurator.penalty_names"), hint: t("script.configurator.penalty_names.hint"),
    addLabel: t("script.configurator.penalty_names.add"),
    parts: [
      { name: "key", label: t("script.configurator.penalty_names.icon") },
      { name: "one", label: t("script.configurator.name_one") },
      { name: "other", label: t("script.configurator.name_other") },
    ],
    rows: rowsOfMap(document.penalties).map(([icon, names]) => ({
      path: `penalties.${icon}`,
      values: { key: icon, one: textOf(names?.one), other: textOf(names?.other) },
      partPaths: { one: `penalties.${icon}.one`, other: `penalties.${icon}.other` },
    })),
  };
}

// --- Every place a field shows problems, for js/results_config_problems.js ---

// The paths of every field, row and section of the form, top level ("") included.
export function pathsOnTheForm(cards, penalties) {
  const paths = new Set([""]);
  const add = (value) => {
    if (value) paths.add(value);
  };
  add(penalties.path);
  for (const row of penalties.rows) {
    add(row.path);
    for (const partPath of Object.values(row.partPaths ?? {})) add(partPath);
  }
  for (const card of cards) {
    add(card.path);
    for (const section of card.sections) {
      add(section.path);
      for (const field of section.fields) addFieldPaths(field, add);
    }
  }
  return paths;
}

function addFieldPaths(field, add) {
  add(field.path);
  for (const row of field.rows ?? []) add(row.path);
  for (const item of field.items ?? []) {
    add(item.path);
    for (const inner of item.fields) add(inner.path);
  }
}
