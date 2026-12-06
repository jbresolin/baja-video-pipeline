// The "Resultado na tarja" part of a prova's form (LIVESTACK-77).
//
// Off, a number (column, unit, decimals, penalties, corrected column) or
// "Passou / não passou" (column, the words and their texts, the count's
// names); for both, the extra columns and when the result appears. A
// number also has "Se estiver vazio, usar:", the other columns to read
// (LIVESTACK-89, js/results_config_alternative_fields.js). What a
// field description holds is explained at the top of
// js/results_config_fields.js.
import { t } from "./text.js";
import { alternativeRows } from "./results_config_alternative_fields.js";
import {
  columnField,
  decimalsField,
  namesFields,
  path,
  secondsField,
  textOf,
  unitField,
} from "./results_config_field_parts.js";
import {
  isObject,
  provaTable,
  resultKind,
  resultStartMode,
  rowsOfMap,
} from "./results_config_model.js";

// The result section: its kind, then the kind's own fields.
export function resultSection(provaId, entry, context) {
  const kind = resultKind(entry);
  const section = {
    key: "result",
    path: path(provaId, "result"),
    title: t("script.configurator.section.result"),
    fields: [
      {
        path: null, control: "radio", label: t("script.configurator.result.kind"),
        value: kind === "json_only" ? null : kind, action: { name: "result_kind", provaId },
        options: [
          { value: "off", label: t("script.configurator.result.off") },
          { value: "number", label: t("script.configurator.result.number") },
          { value: "verdict", label: t("script.configurator.result.verdict") },
        ],
      },
    ],
  };
  if (kind === "json_only") {
    section.fields.push({ control: "note", label: t("script.configurator.block_only_in_json") });
    return section;
  }
  if (kind === "off") return section;
  const result = entry.result;
  const table = provaTable(provaId, entry);
  const at = (...rest) => ["provas", provaId, "result", ...rest];
  section.fields.push(
    columnField(path(provaId, "result.column"), at("column"),
      t("script.configurator.column"), result.column ?? "", table, context),
  );
  if (kind === "number") {
    section.fields.push(
      unitField(path(provaId, "result.unit"), at("unit"), result.unit, "", "script.configurator.unit.hint"),
      decimalsField(path(provaId, "result.decimals"), at("decimals"), result.decimals),
      {
        path: path(provaId, "result.penalties"), control: "checkbox",
        label: t("script.configurator.penalties"), hint: t("script.configurator.penalties.hint"),
        value: result.penalties === true, segments: at("penalties"),
        write: { type: "bool", fallback: false },
      },
      columnField(path(provaId, "result.corrected_column"), at("corrected_column"),
        t("script.configurator.corrected_column"), result.corrected_column ?? "", table, context,
        { optional: true }),
      alternativeRows(provaId, entry, table, context),
    );
  } else {
    section.fields.push(verdictRows(provaId, result), ...countFields(provaId, result));
  }
  section.fields.push(extraRows(provaId, result, table, context), ...startFields(provaId, entry));
  return section;
}

function verdictRows(provaId, result) {
  return {
    path: path(provaId, "result.verdict"), control: "rows", rowsAction: { name: "verdict_rows", provaId },
    label: t("script.configurator.verdict"), hint: t("script.configurator.verdict.hint"),
    addLabel: t("script.configurator.verdict.add"),
    parts: [
      { name: "key", label: t("script.configurator.verdict.word") },
      { name: "value", label: t("script.configurator.verdict.shown") },
    ],
    rows: rowsOfMap(result.verdict).map(([word, shown]) => ({
      path: path(provaId, `result.verdict.${word}`), values: { key: word, value: textOf(shown) },
    })),
  };
}

function countFields(provaId, result) {
  const hasCount = "count" in result;
  const fields = [
    {
      path: path(provaId, "result.count"), control: "checkbox",
      label: t("script.configurator.count"), hint: t("script.configurator.count.hint"),
      value: hasCount, action: { name: "count", provaId },
    },
  ];
  if (hasCount && isObject(result.count)) {
    fields.push(...namesFields(path(provaId, "result.count"), ["provas", provaId, "result", "count"], result.count));
  }
  return fields;
}

function extraRows(provaId, result, table, context) {
  const extras = Array.isArray(result.extra) ? result.extra : [];
  return {
    path: path(provaId, "result.extra"), control: "group",
    label: t("script.configurator.extra"), hint: t("script.configurator.extra.hint"),
    addAction: { name: "extra_add", provaId }, addLabel: t("script.configurator.extra.add"),
    items: extras.map((item, index) => extraItem(provaId, item, index, table, context)),
  };
}

function extraItem(provaId, item, index, table, context) {
  const itemPath = path(provaId, `result.extra[${index}]`);
  const at = (...rest) => ["provas", provaId, "result", "extra", index, ...rest];
  if (!isObject(item)) {
    return { path: itemPath, fields: [{ control: "note", label: t("script.configurator.block_only_in_json") }] };
  }
  const byCount = isObject(item.unit);
  const fields = [
    columnField(`${itemPath}.column`, at("column"), t("script.configurator.column"),
      item.column ?? "", table, context),
    {
      path: null, control: "select", label: t("script.configurator.extra.unit_mode"),
      value: byCount ? "by_count" : "text", action: { name: "extra_unit_mode", provaId, index },
      options: [
        { value: "text", label: t("script.configurator.extra.unit_text") },
        { value: "by_count", label: t("script.configurator.extra.unit_by_count") },
      ],
    },
  ];
  if (byCount) fields.push(...namesFields(`${itemPath}.unit`, at("unit"), item.unit));
  else fields.push(unitField(`${itemPath}.unit`, at("unit"), item.unit, ""));
  fields.push(decimalsField(`${itemPath}.decimals`, at("decimals"), item.decimals));
  return { path: itemPath, fields, removeAction: { name: "extra_remove", provaId, index } };
}

// "Quando aparece": only without a clock; with one the result appears when it stops.
function startFields(provaId, entry) {
  const mode = resultStartMode(entry.result);
  const hasClock = "clock" in entry;
  const fields = [
    {
      path: path(provaId, "result.from_mark"), control: "radio",
      label: t("script.configurator.start"),
      hint: hasClock ? t("script.configurator.start.with_clock") : t("script.configurator.start.hint"),
      value: mode, action: { name: "result_start", provaId },
      options: [
        { value: "whole", label: t("script.configurator.start.whole") },
        { value: "mark", label: t("script.configurator.start.mark"), disabled: hasClock && mode !== "mark" },
        { value: "end", label: t("script.configurator.start.end"), disabled: hasClock && mode !== "end" },
      ],
    },
  ];
  if (mode === "end") {
    fields.push(
      secondsField(path(provaId, "result.seconds_before_end"),
        ["provas", provaId, "result", "seconds_before_end"], entry.result.seconds_before_end),
    );
  }
  return fields;
}
