// The pass-results configuration as the Settings form edits it (LIVESTACK-77).
//
// The configuration is one JSON document (docs/design.md §32). The form
// never rebuilds it from its fields: it keeps the document the admin
// wrote and changes only the keys a field is about, so
//   * a key the form does not know ("_comment", a future key) is kept
//     exactly where it was;
//   * a configuration opened in the form and saved without an edit is the
//     same text; one edited is the same JSON with that one value changed.
// Every function here is pure: it takes a document and returns a new one
// (the old one is left as it was), so the tests can compare before/after.
// The changes of shape (a block on or off, a mode) are in
// js/results_config_changes.js.
//
// Paths: a value's place is a list of keys, ["provas", "MAN", "result",
// "unit"], with a number for an `extra` item. pathText() writes it the way
// the orchestrator's check names a place ("provas.MAN.result.extra[0].unit"),
// which is how a problem finds its field.

// The keys the form shows, per block. Anything else is "only in the JSON".
export const KNOWN_KEYS = {
  top: ["penalties", "provas"],
  prova: ["resultado", "runs", "show_by_default", "result", "clock", "speed", "abort_text"],
  result: [
    "column", "unit", "decimals", "penalties", "corrected_column", "extra",
    "verdict", "count", "seconds_before_end", "from_mark", "or",
  ],
  extra: ["column", "unit", "decimals"],
  // An alternative of `or` (LIVESTACK-89): its other valid keys
  // (penalties, corrected_column, extra) are kept but only the JSON shows them.
  alternative: ["column", "unit", "decimals"],
  clock: ["column", "decimals", "unit"],
  speed: ["resultado", "column", "unit", "decimals", "seconds_before_end"],
  names: ["one", "other"],
};

export function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

// "_comment" and the like: notes in the JSON, ignored by the check.
export function isCommentKey(key) {
  return key.startsWith("_");
}

// --- Reading and writing the text ---

// The text of the JSON box, read for the form: {ok, document} or {ok: false, reason}.
// An empty box is a configuration with no prova (results switched off).
export function readConfigText(text) {
  if (!text.trim()) return { ok: true, document: { provas: {} }, wasEmpty: true };
  let document;
  try {
    document = JSON.parse(text);
  } catch {
    return { ok: false, reason: "not_json" };
  }
  if (!isObject(document)) return { ok: false, reason: "not_an_object" };
  if ("provas" in document && !isObject(document.provas)) {
    return { ok: false, reason: "provas_not_an_object" };
  }
  return { ok: true, document, wasEmpty: false };
}

// The document as the JSON box shows it: two-space indents, accents kept.
export function configText(document) {
  return JSON.stringify(document, null, 2);
}

// --- Paths ---

// ["provas", "MAN", "result", "extra", 0, "unit"] → "provas.MAN.result.extra[0].unit".
export function pathText(segments) {
  let text = "";
  for (const segment of segments) {
    if (typeof segment === "number") text += `[${segment}]`;
    else text += text ? `.${segment}` : segment;
  }
  return text;
}

export function valueAt(document, segments) {
  let value = document;
  for (const segment of segments) {
    if (value === null || typeof value !== "object") return undefined;
    value = value[segment];
  }
  return value;
}

export function hasKeyAt(document, segments) {
  const parent = valueAt(document, segments.slice(0, -1));
  return parent !== null && typeof parent === "object" && segments.at(-1) in parent;
}

// A copy of `document` with the value at `segments` set (missing objects on the way are made).
export function withValueAt(document, segments, value) {
  const copy = structuredClone(document);
  let parent = copy;
  for (const segment of segments.slice(0, -1)) {
    if (parent[segment] === null || typeof parent[segment] !== "object") parent[segment] = {};
    parent = parent[segment];
  }
  parent[segments.at(-1)] = value;
  return copy;
}

// A copy of `document` without the key at `segments` (nothing changes if it is not there).
export function withoutKeyAt(document, segments) {
  const copy = structuredClone(document);
  const parent = valueAt(copy, segments.slice(0, -1));
  if (parent !== null && typeof parent === "object") delete parent[segments.at(-1)];
  return copy;
}

// --- A field's value written back ---

// What a field typed by the admin becomes in the document. `write` says how:
//   {type: "text", fallback}       text; the fallback is the value when the key is absent
//   {type: "optional_text"}        text; empty removes the key (an optional column)
//   {type: "whole_number", fallback}  empty removes the key; else the number
//   {type: "seconds"}              N of "the last N s": empty is null, which the check refuses
//   {type: "bool", fallback}       a checkbox
// A value equal to the fallback is not written when the key is absent, so
// re-entering what the form shows never adds a key the admin did not write.
export function withFieldInput(document, segments, input, write) {
  const keyIsThere = hasKeyAt(document, segments);
  const value = inputValue(input, write);
  if (value === REMOVE_KEY) return withoutKeyAt(document, segments);
  if (!keyIsThere && "fallback" in write && value === write.fallback) return document;
  return withValueAt(document, segments, value);
}

// What an emptied field means when its key should go (see inputValue).
const REMOVE_KEY = Symbol("remove_key");

function inputValue(input, write) {
  if (write.type === "bool") return Boolean(input);
  const typed = String(input);
  if (write.type === "text") return typed;
  if (write.type === "optional_text") return typed.trim() === "" ? REMOVE_KEY : typed;
  if (write.type === "whole_number" || write.type === "seconds") {
    if (typed.trim() === "") return write.type === "seconds" ? null : REMOVE_KEY;
    const number = Number(typed);
    // Not a number: written as typed, so the check says "deve ser um número" beside it.
    return Number.isFinite(number) ? number : typed;
  }
  // A programming mistake (a field description with a new type), never the admin's.
  throw new Error(`results_config_model.inputValue:${write.type}`);
}

// --- What a prova shows ---

// "off" (no result block), "number", "verdict", or "json_only" (not an object).
export function resultKind(entry) {
  if (!("result" in entry)) return "off";
  if (!isObject(entry.result)) return "json_only";
  return "verdict" in entry.result ? "verdict" : "number";
}

// When the result appears: "whole" clip, from the "mark", or the last N s ("end").
// Both keys (refused by the check) show as "end", whose N field the problem names.
export function resultStartMode(result) {
  if (!isObject(result)) return "whole";
  if ("seconds_before_end" in result) return "end";
  if (result.from_mark === true) return "mark";
  return "whole";
}

// The speed from its "mark", or the last N s ("end").
export function speedMode(speed) {
  return isObject(speed) && "seconds_before_end" in speed ? "end" : "mark";
}

// The configuration's table for a prova: its `resultado`, or the prova's own id.
export function provaTable(provaId, entry) {
  return typeof entry.resultado === "string" ? entry.resultado : provaId;
}

// --- Maps shown as rows (verdict words, penalty names) ---

// The rows of a map: its entries without the "_" comments.
export function rowsOfMap(map) {
  return Object.entries(isObject(map) ? map : {}).filter(([key]) => !isCommentKey(key));
}

// Positions of the rows whose key is exactly the same as an earlier row's.
export function rowsWithRepeatedKeys(rows) {
  const seen = new Set();
  const repeated = [];
  rows.forEach(([key], index) => {
    if (seen.has(key)) repeated.push(index);
    seen.add(key);
  });
  return repeated;
}

// --- What the form does not show ---

// Keys of a block that the form has no field for ("_comment" included),
// written as paths from the prova ("result._nota") or the top ("_comment").
function unknownIn(block, known, prefix) {
  if (!isObject(block)) return [];
  return Object.keys(block)
    .filter((key) => !known.includes(key))
    .map((key) => (prefix ? `${prefix}.${key}` : key));
}

function namesBlockUnknown(block, prefix) {
  return isObject(block) ? unknownIn(block, KNOWN_KEYS.names, prefix) : [];
}

// The keys of one prova that only the JSON view shows.
export function provaKeysOnlyInJson(entry) {
  if (!isObject(entry)) return ["(prova)"];
  const found = unknownIn(entry, KNOWN_KEYS.prova, "");
  for (const block of ["result", "clock", "speed"]) {
    if (block in entry && !isObject(entry[block])) found.push(block);
  }
  const result = entry.result;
  found.push(...unknownIn(result, KNOWN_KEYS.result, "result"));
  found.push(...namesBlockUnknown(result?.count, "result.count"));
  if (isObject(result) && isObject(result.verdict)) {
    found.push(...Object.keys(result.verdict).filter(isCommentKey).map((key) => `result.verdict.${key}`));
  }
  if (isObject(result) && Array.isArray(result.extra)) {
    result.extra.forEach((item, index) => {
      found.push(...unknownIn(item, KNOWN_KEYS.extra, `result.extra[${index}]`));
      found.push(...namesBlockUnknown(item?.unit, `result.extra[${index}].unit`));
    });
  }
  if (isObject(result) && Array.isArray(result.or)) {
    result.or.forEach((item, index) => {
      found.push(...unknownIn(item, KNOWN_KEYS.alternative, `result.or[${index}]`));
    });
  }
  found.push(...unknownIn(entry.clock, KNOWN_KEYS.clock, "clock"));
  found.push(...unknownIn(entry.speed, KNOWN_KEYS.speed, "speed"));
  return found;
}

// The keys outside the provas that only the JSON view shows.
export function topKeysOnlyInJson(document) {
  const found = unknownIn(document, KNOWN_KEYS.top, "");
  const penalties = document.penalties;
  if (isObject(penalties)) {
    found.push(...Object.keys(penalties).filter(isCommentKey).map((key) => `penalties.${key}`));
  }
  if (isObject(document.provas)) {
    found.push(...Object.keys(document.provas).filter(isCommentKey).map((key) => `provas.${key}`));
  }
  return found;
}

// The provas the form lists, in the document's order ("_" notes left out).
export function configuredProvaIds(document) {
  return Object.keys(isObject(document.provas) ? document.provas : {}).filter(
    (key) => !isCommentKey(key),
  );
}
