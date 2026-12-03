"""The pass-results form's Node script and its cases, shared by two test modules (LIVESTACK-77).

What this module is for: test_results_configurator_js.py (form → JSON →
form, unknown keys, changes of shape, typed values) and
test_results_configurator_offers_js.py (which fields and choices the form
offers) read the results of one Node run of the form's scripts
(static/js/results_config_model.js, _changes.js, _fields.js) on the
cases built here from the design's examples and the fixture tables.
form_script_results() runs it once per test session.
"""

import copy
from functools import cache

from tests.orchestrator.configurator_data import (
    DESIGN_EXAMPLES,
    EXAMPLE_32_NATIONAL,
    EXAMPLE_40_AVF,
    EXAMPLE_43_VERDICT,
    as_text,
)
from tests.review_ui.configurator_node import (
    SYNCED_PROVAS,
    fixture_columns,
    fixture_tables,
    run_node,
)

NODE_SCRIPT = """
const model = await import(`${scripts}/results_config_model.js`);
const changes = await import(`${scripts}/results_config_changes.js`);
const fields = await import(`${scripts}/results_config_fields.js`);

// The context the page gives the form: provas, tables, loaded columns.
function contextFor(document, columnsByTable = input.columns) {
  return {
    provas: input.provas,
    configuredIds: new Set(model.configuredProvaIds(document)),
    tables: input.tables,
    columnsByTable,
  };
}

// Every card of a document, as plain data.
function cardsOf(document, columnsByTable) {
  const context = contextFor(document, columnsByTable);
  const card = (id) => fields.provaCard(id, document.provas[id], context);
  return model.configuredProvaIds(document).map(card);
}

// Every field description, inner ones (extras) included.
function everyField(cards) {
  const found = [];
  const visit = (field) => {
    found.push(field);
    for (const item of field.items ?? []) item.fields.forEach(visit);
  };
  for (const card of cards) for (const section of card.sections) section.fields.forEach(visit);
  return found;
}

// Short names for a change of shape and a typed value.
const act = (document, name, provaId, value, more = {}) =>
  changes.withAction(document, { name, provaId, ...more }, value);
const type = (document, segments, value, write) =>
  model.withFieldInput(document, segments, value, write);
const read = (text) => model.readConfigText(text).document;
const WHOLE = { type: "whole_number", fallback: 0 };

// The admin types every field again with what it shows, rows included.
function retypeEverything(document) {
  let result = document;
  for (const field of everyField(cardsOf(document))) {
    if (field.segments && field.write) {
      result = type(result, field.segments, field.value, field.write);
    }
    if (field.control === "rows") {
      const rows = field.rows.map((row) => [row.values.key, row.values.value]);
      result = changes.withAction(result, field.rowsAction, rows);
    }
  }
  const penalties = fields.penaltiesCard(result);
  const names = (row) => ({ one: row.values.one, other: row.values.other });
  const penaltyRows = penalties.rows.map((row) => [row.values.key, names(row)]);
  return changes.withAction(result, penalties.rowsAction, penaltyRows);
}

const roundTrips = {};
for (const [name, text] of Object.entries(input.examples)) {
  const document = read(text);
  const written = model.configText(retypeEverything(document));
  const formAgain = JSON.stringify(cardsOf(read(written)));
  roundTrips[name] = { written, sameForm: formAgain === JSON.stringify(cardsOf(document)) };
}

// --- Unknown keys through edits ---
const withNotes = read(input.withNotes);
let edited = type(withNotes, ["provas", "MAN", "result", "unit"], "seg", { type: "text" });
edited = act(edited, "clock", "MAN", false);
edited = act(edited, "clock", "MAN", true);
edited = act(edited, "extra_add", "MAN", null);
edited = act(edited, "rename_prova", "MAN", "ST2");
const unknownKeys = {
  edited: JSON.parse(model.configText(edited)),
  onlyInJson: model.provaKeysOnlyInJson(withNotes.provas.MAN),
  topOnlyInJson: model.topKeysOnlyInJson(withNotes),
  provaOrder: Object.keys(edited.provas),
};

// --- Changes of shape ---
const man = read(input.national);
const st1 = read(input.verdict);
const avf = read(input.avf);
const noClock = read(input.noClock);
const shapes = {
  numberToVerdict: act(man, "result_kind", "SUS", "verdict").provas.SUS.result,
  verdictToNumber: act(st1, "result_kind", "ST1", "number").provas.ST1.result,
  resultOff: act(st1, "result_kind", "ST1", "off").provas.ST1,
  startMark: act(st1, "result_start", "ST1", "mark").provas.ST1.result,
  startEnd: act(st1, "result_start", "ST1", "end").provas.ST1.result,
  startWhole: act(act(st1, "result_start", "ST1", "end"), "result_start", "ST1", "whole")
    .provas.ST1.result,
  clockOn: act(noClock, "clock", "MAN", true).provas.MAN.clock,
  speedOn: act(man, "speed", "MAN", true).provas.MAN.speed,
  speedEnd: act(avf, "speed_mode", "AVF", "end").provas.AVF.speed,
  countOff: act(st1, "count", "ST1", false).provas.ST1.result,
  extraByCount: act(act(man, "extra_add", "MAN", null), "extra_unit_mode", "MAN", "by_count",
    { index: 0 }).provas.MAN.result.extra,
  extraRemoved: act(man, "extra_remove", "SUS", null, { index: 0 }).provas.SUS.result,
  added: changes.withProvaAdded(man, "ST3").provas.ST3,
  addedOrder: Object.keys(changes.withProvaAdded(man, "ST3").provas),
  removed: Object.keys(act(man, "remove_prova", "MAN", null).provas),
  renamedOrder: Object.keys(act(man, "rename_prova", "MAN", "ST2").provas),
  verdictRows: act(read(input.verdictWithNote), "verdict_rows", "ST1",
    [["NÃO", "Não passou"], ["SIM", "Passou"]]).provas.ST1.result.verdict,
  repeated: model.rowsWithRepeatedKeys([["SIM", "a"], ["NÃO", "b"], ["SIM", "c"]]),
  oldDocumentUntouched: model.configText(man) === input.national,
};

// --- Values typed ---
const at = ["provas", "MAN", "result", "decimals"];
const corrected = ["provas", "MAN", "result", "corrected_column"];
const seconds = ["provas", "AVF", "speed", "seconds_before_end"];
const noDecimals = model.withoutKeyAt(man, at);
const typed = {
  defaultOnAbsentKey: "decimals" in type(noDecimals, at, "0", WHOLE).provas.MAN.result,
  decimalsTwo: type(man, at, "2", WHOLE).provas.MAN.result.decimals,
  decimalsEmptied: "decimals" in type(man, at, "", WHOLE).provas.MAN.result,
  decimalsText: type(man, at, "dois", WHOLE).provas.MAN.result.decimals,
  correctedEmptied: "corrected_column" in
    type(man, corrected, " ", { type: "optional_text" }).provas.MAN.result,
  secondsEmptied: type(avf, seconds, "", { type: "seconds" }).provas.AVF.speed.seconds_before_end,
  secondsDecimal: type(avf, seconds, "2.5", { type: "seconds" })
    .provas.AVF.speed.seconds_before_end,
  pathText: model.pathText(["provas", "SUS", "result", "extra", 0, "unit", "one"]),
};

// --- What the form offers ---
function fieldAt(cards, path) {
  return everyField(cards).find((field) => field.path === path);
}
function fieldNamed(cards, actionName) {
  return everyField(cards).find((field) => field.action?.name === actionName);
}
const headers = (field) => field.columns.map((column) => column.header);
const manCards = cardsOf(man);
const st1Cards = cardsOf(st1);
const avfCards = cardsOf(avf);
const noClockCards = cardsOf(noClock);
const offers = {
  resultColumns: headers(fieldAt(manCards, "provas.MAN.result.column")),
  correctedOptional: fieldAt(manCards, "provas.MAN.result.corrected_column").optional,
  clockColumns: headers(fieldAt(manCards, "provas.MAN.clock.column")),
  speedColumns: headers(fieldAt(avfCards, "provas.AVF.speed.column")),
  verdictColumns: fieldAt(st1Cards, "provas.ST1.result.column").columns.map((one) => one.label),
  notLoaded: fieldAt(cardsOf(man, {}), "provas.MAN.result.column").columns,
  tableChoices: fieldAt(manCards, "provas.MAN.resultado").tables.map((table) => table.short_id),
  tableValueDefault: fieldAt(noClockCards, "provas.MAN.resultado").value,
  clockSwitchWithVerdict: fieldNamed(st1Cards, "clock"),
  startWithClock: fieldAt(manCards, "provas.MAN.result.from_mark").options,
  startWithoutClock: fieldAt(noClockCards, "provas.MAN.result.from_mark").options,
  speedSwitchWithoutClock: fieldNamed(st1Cards, "speed").disabled,
  speedSwitchWithClock: fieldNamed(manCards, "speed").disabled,
  provaChoices: fieldNamed(manCards, "rename_prova").options.map((option) => option.value),
  toAdd: fields.provasToAdd(man, input.provas).map((option) => option.value),
  verdictRowPaths: fieldAt(st1Cards, "provas.ST1.result.verdict").rows.map((row) => row.path),
  unsyncedTitle: cardsOf(man)[1].title,
};

console.log(JSON.stringify({ roundTrips, unknownKeys, shapes, typed, offers }));
"""


def with_notes() -> dict:
    """Manobrabilidade with notes and a key the form does not know, at several levels."""
    config = copy.deepcopy(EXAMPLE_32_NATIONAL)
    del config["provas"]["SUS"]
    config["provas"]["MAN"]["_nota"] = "a hand-written note on the prova"
    config["provas"]["MAN"]["result"]["_nota"] = "and one on its result"
    config["provas"]["MAN"]["futuro"] = {"from": "a later version"}
    config["penalties"]["_nota"] = "names agreed with the judges"
    return config


def no_clock() -> dict:
    """§32's Manobrabilidade without its clock and without its `resultado` key."""
    config = copy.deepcopy(EXAMPLE_32_NATIONAL)
    del config["provas"]["SUS"]
    del config["provas"]["MAN"]["clock"]
    del config["provas"]["MAN"]["resultado"]
    return config


def verdict_with_note() -> dict:
    config = copy.deepcopy(EXAMPLE_43_VERDICT)
    config["provas"]["ST1"]["result"]["verdict"] = {"_nota": "como na súmula", "SIM": "Passou"}
    return config


@cache
def form_script_results() -> dict:
    """Everything the Node script printed (one run per test session)."""
    cases = {
        "examples": {name: as_text(config) for name, config in DESIGN_EXAMPLES.items()},
        "national": as_text(EXAMPLE_32_NATIONAL),
        "verdict": as_text(EXAMPLE_43_VERDICT),
        "avf": as_text(EXAMPLE_40_AVF),
        "withNotes": as_text(with_notes()),
        "noClock": as_text(no_clock()),
        "verdictWithNote": as_text(verdict_with_note()),
        "provas": [prova for prova in SYNCED_PROVAS if prova["id"] != "SUS"],
        "tables": fixture_tables(),
        "columns": fixture_columns(),
    }
    return run_node(NODE_SCRIPT, cases)
