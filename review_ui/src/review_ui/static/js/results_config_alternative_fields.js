// "Se estiver vazio, usar:" in a prova's "Resultado na tarja" (LIVESTACK-89).
//
// A number result reads one column. In Tração a run's value is in one of
// two columns (a time when the car finished, a distance when it stopped),
// so the result may list other columns to read, in order, when its own
// has no value for the run: the configuration's `result.or` list
// (docs/design.md §50). This module describes that list for the form: one
// item per alternative with its column (from the table's real columns),
// unit and decimals, a button to add one and one to remove each.
//
// An alternative may also have `penalties`, `corrected_column` and
// `extra` in the JSON. The form has no fields for those: it keeps them as
// they are and lists them under "Só no JSON" (js/results_config_model.js).
// With a clock in the prova the check refuses the list (the clock stops on
// one column's time), so "add" is switched off and the hint says why;
// rows already there stay editable so they can be removed.
// What a field description holds is explained at the top of
// js/results_config_fields.js.
import { t } from "./text.js";
import { columnField, decimalsField, path, unitField } from "./results_config_field_parts.js";
import { isObject } from "./results_config_model.js";

// The check accepts at most this many (MAX_ALTERNATIVES in the
// orchestrator's pass_results_config_alternatives.py). Past it "add" is
// switched off; a longer list typed in the JSON still shows, with the
// check's sentence beside it.
export const MAX_ALTERNATIVES = 3;

// The alternatives of `result` as a "group" field: items, add, remove.
export function alternativeRows(provaId, entry, table, context) {
  const result = entry.result;
  const hasClock = "clock" in entry;
  const groupPath = path(provaId, "result.or");
  if ("or" in result && !Array.isArray(result.or)) {
    // `or` written as something else in the JSON view: only editable there.
    return {
      path: groupPath, control: "group", label: t("script.configurator.or"),
      hint: t("script.configurator.block_only_in_json"),
      addAction: { name: "or_add", provaId }, addLabel: t("script.configurator.or.add"),
      addDisabled: true, items: [],
    };
  }
  const alternatives = result.or ?? [];
  return {
    path: groupPath, control: "group", label: t("script.configurator.or"),
    hint: hasClock ? t("script.configurator.or.with_clock") : t("script.configurator.or.hint"),
    addAction: { name: "or_add", provaId }, addLabel: t("script.configurator.or.add"),
    addDisabled: hasClock || alternatives.length >= MAX_ALTERNATIVES,
    items: alternatives.map((item, index) => alternativeItem(provaId, item, index, table, context)),
  };
}

function alternativeItem(provaId, item, index, table, context) {
  const itemPath = path(provaId, `result.or[${index}]`);
  const removeAction = { name: "or_remove", provaId, index };
  if (!isObject(item)) {
    const note = { control: "note", label: t("script.configurator.block_only_in_json") };
    return { path: itemPath, fields: [note], removeAction };
  }
  const at = (...rest) => ["provas", provaId, "result", "or", index, ...rest];
  const fields = [
    columnField(`${itemPath}.column`, at("column"), t("script.configurator.column"),
      item.column ?? "", table, context),
    unitField(`${itemPath}.unit`, at("unit"), item.unit, ""),
    decimalsField(`${itemPath}.decimals`, at("decimals"), item.decimals),
  ];
  return { path: itemPath, fields, removeAction };
}
