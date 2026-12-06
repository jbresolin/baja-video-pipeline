// The pass-results form's changes of shape (LIVESTACK-77): a prova added,
// renamed or removed, a block switched on or off, a mode chosen, rows of
// a map rebuilt. Each one is named by a field's `action`
// (js/results_config_fields.js) and applied by withAction() at the end.
//
// Like js/results_config_model.js every function is pure: a new document
// comes back, the old one is left as it was. A block switched on starts
// with its required column empty, so the check (and the form, next to the
// field) asks for it rather than the form guessing one.
import {
  isCommentKey,
  isObject,
  rowsOfMap,
  valueAt,
  withValueAt,
  withoutKeyAt,
} from "./results_config_model.js";

// The `result` keys that only make sense for a number (a verdict refuses them).
const NUMBER_ONLY_KEYS = ["unit", "decimals", "penalties", "corrected_column"];
// What "the last N s" starts at when chosen (the design's examples use 3).
export const DEFAULT_SECONDS_BEFORE_END = 3;

// --- Provas and blocks ---

function provaPath(provaId, ...rest) {
  return ["provas", provaId, ...rest];
}

// A new prova with an empty result column, which the check asks to fill in.
export function withProvaAdded(document, provaId) {
  const provas = isObject(document.provas) ? document.provas : {};
  if (provaId in provas) return document;
  return withValueAt(document, ["provas"], { ...provas, [provaId]: { result: { column: "" } } });
}

export function withProvaRemoved(document, provaId) {
  return withoutKeyAt(document, ["provas", provaId]);
}

// The prova's key renamed in place (its position in the list kept).
export function withProvaRenamed(document, oldId, newId) {
  if (oldId === newId || newId in document.provas) return document;
  const provas = {};
  for (const [key, entry] of Object.entries(document.provas)) {
    provas[key === oldId ? newId : key] = entry;
  }
  return withValueAt(document, ["provas"], provas);
}

// "off" removes the result; "number" or "verdict" keeps the column, the
// extras and when it appears, and drops what the other kind refuses (for
// a verdict that includes the `or` alternatives, which are numbers).
export function withResultKind(document, provaId, kind) {
  const entry = valueAt(document, provaPath(provaId));
  if (kind === "off") return withoutKeyAt(document, provaPath(provaId, "result"));
  const result = isObject(entry.result) ? { ...entry.result } : { column: "" };
  if (kind === "verdict") {
    for (const key of NUMBER_ONLY_KEYS) delete result[key];
    delete result.or;
    if (!isObject(result.verdict)) result.verdict = {};
  } else {
    delete result.verdict;
    delete result.count;
  }
  return withValueAt(document, provaPath(provaId, "result"), result);
}

// "whole" removes both keys; "mark" sets from_mark; "end" sets N (3 s unless set).
export function withResultStart(document, provaId, mode) {
  const result = { ...valueAt(document, provaPath(provaId, "result")) };
  const seconds = result.seconds_before_end;
  delete result.seconds_before_end;
  delete result.from_mark;
  if (mode === "mark") result.from_mark = true;
  if (mode === "end") result.seconds_before_end = seconds ?? DEFAULT_SECONDS_BEFORE_END;
  return withValueAt(document, provaPath(provaId, "result"), result);
}

// A block switched on starts with an empty column (the check asks to fill it in).
export function withClock(document, provaId, isOn) {
  if (!isOn) return withoutKeyAt(document, provaPath(provaId, "clock"));
  return withValueAt(document, provaPath(provaId, "clock"), { column: "" });
}

export function withSpeed(document, provaId, isOn) {
  if (!isOn) return withoutKeyAt(document, provaPath(provaId, "speed"));
  return withValueAt(document, provaPath(provaId, "speed"), { resultado: "", column: "" });
}

export function withSpeedMode(document, provaId, mode) {
  const speed = { ...valueAt(document, provaPath(provaId, "speed")) };
  if (mode === "mark") delete speed.seconds_before_end;
  else speed.seconds_before_end ??= DEFAULT_SECONDS_BEFORE_END;
  return withValueAt(document, provaPath(provaId, "speed"), speed);
}

export function withCount(document, provaId, isOn) {
  const path = provaPath(provaId, "result", "count");
  if (!isOn) return withoutKeyAt(document, path);
  return withValueAt(document, path, { one: "", other: "" });
}

export function withExtraAdded(document, provaId) {
  const path = provaPath(provaId, "result", "extra");
  const extras = valueAt(document, path);
  return withValueAt(document, path, [...(Array.isArray(extras) ? extras : []), { column: "" }]);
}

export function withExtraRemoved(document, provaId, index) {
  const path = provaPath(provaId, "result", "extra");
  const extras = valueAt(document, path).filter((_, position) => position !== index);
  return extras.length ? withValueAt(document, path, extras) : withoutKeyAt(document, path);
}

// An alternative ("Se estiver vazio, usar:", LIVESTACK-89) starts with an
// empty column, which the check asks to fill in.
export function withAlternativeAdded(document, provaId) {
  const path = provaPath(provaId, "result", "or");
  const alternatives = valueAt(document, path);
  const kept = Array.isArray(alternatives) ? alternatives : [];
  return withValueAt(document, path, [...kept, { column: "" }]);
}

// The last one removed takes the `or` key with it: the check refuses an empty list.
export function withAlternativeRemoved(document, provaId, index) {
  const path = provaPath(provaId, "result", "or");
  const alternatives = valueAt(document, path).filter((_, position) => position !== index);
  if (alternatives.length) return withValueAt(document, path, alternatives);
  return withoutKeyAt(document, path);
}

// An extra's unit as fixed text ("text") or names by count ("by_count").
export function withExtraUnitMode(document, provaId, index, mode) {
  const path = provaPath(provaId, "result", "extra", index, "unit");
  const unit = valueAt(document, path);
  if (mode === "by_count") {
    const word = typeof unit === "string" ? unit : "";
    return withValueAt(document, path, { one: word, other: word });
  }
  const word = isObject(unit) && typeof unit.other === "string" ? unit.other : "";
  return withValueAt(document, path, word);
}

// --- Maps edited as rows: verdict words, penalty names ---

// A map rebuilt from its rows ([[key, value], …]) in the order shown, its
// "_" comment keys kept first. Two rows with the very same key keep the
// last one; rowsWithRepeatedKeys() lets the form say so beside them.
export function mapFromRows(oldMap, rows) {
  const map = {};
  for (const [key, value] of Object.entries(isObject(oldMap) ? oldMap : {})) {
    if (isCommentKey(key)) map[key] = value;
  }
  for (const [key, value] of rows) map[key] = value;
  return map;
}

// A verdict's words, rows of [word as the judges write it, text shown].
export function withVerdictRows(document, provaId, rows) {
  const path = provaPath(provaId, "result", "verdict");
  return withValueAt(document, path, mapFromRows(valueAt(document, path), rows));
}

// Penalty names (shared by every prova): rows of [icon class, {one, other}].
export function withPenaltyRows(document, rows) {
  const map = mapFromRows(document.penalties, rows);
  if (!rowsOfMap(map).length && !("penalties" in document)) return document;
  return withValueAt(document, ["penalties"], map);
}

// --- A change of shape, by name (the fields' `action`, js/results_config_fields.js) ---

// `action` = {name, provaId, index}; `value` = what the control now says.
export function withAction(document, action, value) {
  const { provaId, index } = action;
  switch (action.name) {
    case "rename_prova":
      return withProvaRenamed(document, provaId, value);
    case "remove_prova":
      return withProvaRemoved(document, provaId);
    case "result_kind":
      return withResultKind(document, provaId, value);
    case "result_start":
      return withResultStart(document, provaId, value);
    case "clock":
      return withClock(document, provaId, value);
    case "speed":
      return withSpeed(document, provaId, value);
    case "speed_mode":
      return withSpeedMode(document, provaId, value);
    case "count":
      return withCount(document, provaId, value);
    case "extra_add":
      return withExtraAdded(document, provaId);
    case "extra_remove":
      return withExtraRemoved(document, provaId, index);
    case "or_add":
      return withAlternativeAdded(document, provaId);
    case "or_remove":
      return withAlternativeRemoved(document, provaId, index);
    case "extra_unit_mode":
      return withExtraUnitMode(document, provaId, index, value);
    case "verdict_rows":
      return withVerdictRows(document, provaId, value);
    case "penalty_rows":
      return withPenaltyRows(document, value);
    default:
      // A programming mistake (an action no field has), never the admin's.
      throw new Error(`results_config_changes.withAction:${action.name}`);
  }
}
