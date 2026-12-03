// The building blocks of the pass-results form's fields (LIVESTACK-77).
//
// Small makers of field descriptions shared by js/results_config_fields.js
// and js/results_config_result_fields.js: a column picker, decimals, a
// unit, N seconds, names by count. What a description holds is explained
// at the top of js/results_config_fields.js.
import { t } from "./text.js";

// The number fields' own limits (min/max on the input, so the arrows stop
// there). The rules themselves are the orchestrator's check: a value typed
// past them is still sent, and the check's sentence shows beside the field.
export const MAX_DECIMALS = 3;
export const MAX_SECONDS_BEFORE_END = 30;

// "provas.MAN.result.unit": a field's place as the check names it.
export function path(provaId, ...rest) {
  return ["provas", provaId, ...rest].join(".");
}

// A value as a text field shows it; a value of the wrong type (from the
// JSON view) as its JSON, so the admin sees what the check complains about.
export function textOf(value, fallback = "") {
  if (value === undefined) return fallback;
  return typeof value === "string" ? value : JSON.stringify(value);
}

// A number as a number field shows it (the decimal point HTML needs).
export function numberOf(value, fallback) {
  if (value === undefined) return String(fallback);
  return typeof value === "number" ? String(value) : textOf(value);
}

// The picker of a column of `table`: its real columns once loaded.
export function columnField(fieldPath, segments, label, value, table, context, { optional = false } = {}) {
  const columns = context.columnsByTable[table] ?? null;
  return {
    path: fieldPath, control: "column", label, value: textOf(value),
    columns, optional, table,
    segments, write: optional ? { type: "optional_text" } : { type: "text" },
  };
}

// "Casas decimais", 0 to 3, 0 when absent.
export function decimalsField(fieldPath, segments, value) {
  return {
    path: fieldPath, control: "number", label: t("script.configurator.decimals"),
    value: numberOf(value, 0), min: 0, max: MAX_DECIMALS, step: 1,
    segments, write: { type: "whole_number", fallback: 0 },
  };
}

// "Unidade", the text after a number; `fallback` is its value when absent.
export function unitField(fieldPath, segments, value, fallback, hintKey) {
  return {
    path: fieldPath, control: "text", label: t("script.configurator.unit"),
    hint: hintKey ? t(hintKey) : undefined, value: textOf(value, fallback),
    segments, write: { type: "text", fallback },
  };
}

// N of "nos últimos N s": empty is written as null, which the check refuses.
export function secondsField(fieldPath, segments, value) {
  return {
    path: fieldPath, control: "number", label: t("script.configurator.seconds_before_end"),
    value: value === null || value === undefined ? "" : numberOf(value, ""),
    min: 0.1, max: MAX_SECONDS_BEFORE_END, step: 0.1,
    segments, write: { type: "seconds" },
  };
}

// The two names by count: "1 → cone", "vários → cones".
export function namesFields(fieldPath, segments, names) {
  return [
    {
      path: `${fieldPath}.one`, control: "text", label: t("script.configurator.name_one"),
      value: textOf(names.one), segments: [...segments, "one"], write: { type: "text" },
    },
    {
      path: `${fieldPath}.other`, control: "text", label: t("script.configurator.name_other"),
      value: textOf(names.other), segments: [...segments, "other"], write: { type: "text" },
    },
  ];
}
