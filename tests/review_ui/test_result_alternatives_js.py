"""The form's "Se estiver vazio, usar:" rows, in Node (LIVESTACK-89).

What this module is for: a number result may read other columns when its
own has no value for the run (Tração: the time or, when the car stopped,
the distance; the configuration's `result.or`). On Settings, the form's
"Resultado na tarja → Número" shows them under "Se estiver vazio, usar:",
one row per alternative with its column, unit and decimals, a button to
add a row and one to remove each. The rows are described by
static/js/results_config_alternative_fields.js and written into the JSON
by static/js/results_config_changes.js.

What these tests prove, on the scripts themselves:
* Tração's configuration shows one row with its column, unit and decimals,
  each at the place the check names (so a problem lands beside it), and
  its column picker offers the table's real columns;
* a configuration with `or` goes through the form unchanged, every field
  typed again with what it shows;
* "add" appends a row with an empty column, "remove" takes one out, and
  removing the last one removes the `or` key (the check refuses an empty list);
* a value typed in a row is written into that alternative only;
* keys of an alternative the form has no field for (penalties, a corrected
  column) are kept and listed as "only in the JSON";
* "add" is switched off at three rows and in a prova with a clock, where
  the hint says why; a verdict has no such rows, and switching to one
  drops them.

What they do not cover: the check itself and the line built
(tests/orchestrator/test_result_alternatives_*.py); the sentences and the
preview against the real orchestrator (test_result_alternatives_page.py);
a real browser (the scripts are tested in Node on stand-ins).
"""

import copy

import pytest

from orchestrator.domain.results_tables_listing import columns_of
from review_ui.pass_results_configurator_view import columns_answer
from shared.models import ResultsTableColumnsResponse
from tests.orchestrator.configurator_data import EXAMPLE_50_TRACAO, as_text
from tests.orchestrator.tracao_data import tracao_table
from tests.review_ui.configurator_node import run_node

NODE_SCRIPT = """
const model = await import(`${scripts}/results_config_model.js`);
const changes = await import(`${scripts}/results_config_changes.js`);
const fields = await import(`${scripts}/results_config_fields.js`);

const read = (text) => model.readConfigText(text).document;

// The Tração card of a document, as plain data.
function cardOf(document, columnsByTable = input.columns) {
  const context = {
    provas: input.provas,
    configuredIds: new Set(model.configuredProvaIds(document)),
    tables: null,
    columnsByTable,
  };
  return fields.provaCard("TRA", document.provas.TRA, context);
}

// The "Se estiver vazio, usar:" group of a document's Tração card (undefined when not shown).
function groupOf(document, columnsByTable) {
  const result = cardOf(document, columnsByTable).sections.find((one) => one.key === "result");
  return result.fields.find((field) => field.path === "provas.TRA.result.or");
}

// A row's fields as {path, control, value}, the parts a test compares.
const shortField = (field) => ({ path: field.path, control: field.control, value: field.value });
const rowsOf = (group) => group.items.map((item) => ({
  path: item.path,
  fields: item.fields.map(shortField),
  removes: item.removeAction,
}));

const act = (document, name, value, more = {}) =>
  changes.withAction(document, { name, provaId: "TRA", ...more }, value);

// The admin types every field of the card again with what it shows.
function retypeEverything(document) {
  let result = document;
  const visit = (field) => {
    if (field.segments && field.write) {
      result = model.withFieldInput(result, field.segments, field.value, field.write);
    }
    for (const item of field.items ?? []) item.fields.forEach(visit);
  };
  for (const section of cardOf(document).sections) section.fields.forEach(visit);
  return result;
}

const tracao = read(input.tracao);
const group = groupOf(tracao);

const added = act(tracao, "or_add", null);
const addedTwice = act(added, "or_add", null);
const removedFirstOfTwo = act(added, "or_remove", null, { index: 0 });
const removedLast = act(tracao, "or_remove", null, { index: 0 });
const withoutOr = read(input.withoutOr);
const firstAdded = act(withoutOr, "or_add", null);

const unitAt = ["provas", "TRA", "result", "or", 0, "unit"];
const columnAt = ["provas", "TRA", "result", "or", 0, "column"];
const typedUnit = model.withFieldInput(tracao, unitAt, "cm", { type: "text", fallback: "" });
const typedColumn = model.withFieldInput(tracao, columnAt, "Pontos", { type: "text" });

const full = read(input.fullAlternative);
const fullAfterEdit = model.withFieldInput(full, unitAt, "cm", { type: "text", fallback: "" });

const columnPicker = group.items[0].fields[0];

console.log(JSON.stringify({
  group: { label: group.label, hint: group.hint, addLabel: group.addLabel,
           addAction: group.addAction, addDisabled: group.addDisabled },
  rows: rowsOf(group),
  columnChoices: columnPicker.columns.map((column) => column.header),
  columnNotLoaded: groupOf(tracao, {}).items[0].fields[0].columns,
  roundTrip: model.configText(retypeEverything(tracao)),
  sameFormAfterRoundTrip:
    JSON.stringify(cardOf(read(model.configText(retypeEverything(tracao))))) ===
    JSON.stringify(cardOf(tracao)),
  added: added.provas.TRA.result.or,
  addedRows: rowsOf(groupOf(added)).map((row) => row.path),
  removedFirstOfTwo: removedFirstOfTwo.provas.TRA.result.or,
  removedLast: removedLast.provas.TRA.result,
  firstAdded: firstAdded.provas.TRA.result,
  groupWithoutOr: { items: groupOf(withoutOr).items, addDisabled: groupOf(withoutOr).addDisabled },
  typedUnit: typedUnit.provas.TRA.result,
  typedColumn: typedColumn.provas.TRA.result.or,
  oldDocumentUntouched: model.configText(tracao) === input.tracao,
  fullOnlyInJson: model.provaKeysOnlyInJson(full.provas.TRA),
  fullAfterEdit: fullAfterEdit.provas.TRA.result.or[0],
  threeRowsAddDisabled: groupOf(addedTwice).addDisabled,
  twoRowsAddDisabled: groupOf(added).addDisabled,
  withClock: { addDisabled: groupOf(read(input.withClock)).addDisabled,
               hint: groupOf(read(input.withClock)).hint,
               rows: groupOf(read(input.withClock)).items.length },
  verdictGroup: groupOf(act(tracao, "result_kind", "verdict")) ?? null,
  verdictResult: act(tracao, "result_kind", "verdict").provas.TRA.result,
  backToNumber: act(act(tracao, "result_kind", "verdict"), "result_kind", "number")
    .provas.TRA.result,
  orNotAList: { addDisabled: groupOf(read(input.orNotAList)).addDisabled,
                items: groupOf(read(input.orNotAList)).items },
}));
"""


def tracao_with(**result_changes) -> dict:
    """§50's Tração example with keys of its `result` block changed (None removes a key)."""
    config = copy.deepcopy(EXAMPLE_50_TRACAO)
    result = config["provas"]["TRA"]["result"]
    for key, value in result_changes.items():
        if value is None:
            del result[key]
        else:
            result[key] = value
    return config


def tracao_with_a_clock() -> dict:
    """Tração with a clock next to its alternatives (which the check refuses)."""
    config = copy.deepcopy(EXAMPLE_50_TRACAO)
    config["provas"]["TRA"]["clock"] = {"column": "Tempo", "decimals": 2}
    return config


def full_alternative() -> dict:
    """An alternative with keys the form has no field for: penalties and a corrected column."""
    alternative = {
        "column": "Distância",
        "unit": "m",
        "decimals": 2,
        "penalties": True,
        "corrected_column": "Distância Corrigida",
        "_nota": "quando o carro para",
    }
    return tracao_with(**{"or": [alternative]})


def tracao_columns() -> list[dict]:
    """The column picker's list for the Tração fixture table, as the page receives it."""
    body = tracao_table()
    answer = ResultsTableColumnsResponse(
        resultado_id="26SU_TRA", name=body.get("name"), columns=columns_of(body)
    )
    return columns_answer(answer)["columns"]


@pytest.fixture(scope="module")
def js() -> dict:
    """Everything the Node script printed (one run for the module)."""
    cases = {
        "tracao": as_text(EXAMPLE_50_TRACAO),
        "withoutOr": as_text(tracao_with(**{"or": None})),
        "withClock": as_text(tracao_with_a_clock()),
        "fullAlternative": as_text(full_alternative()),
        "orNotAList": as_text(tracao_with(**{"or": "Distância"})),
        "provas": [{"id": "TRA", "name": "Tração"}],
        "columns": {"TRA": tracao_columns()},
    }
    return run_node(NODE_SCRIPT, cases)


# --- What the form shows ---


def test_the_number_result_has_the_rows_under_their_pt_br_title(js):
    # Arrange: §50's Tração (Tempo, or else Distância), drawn as a form (done in Node).

    # Act: read the group of rows.
    group = js["group"]

    # Assert: the brief's title, a hint saying what it is for, and the add button.
    assert group["label"] == "Se estiver vazio, usar:", "the title the brief asks for"
    assert "a primeira que tiver valor" in group["hint"], "the hint says how the rows are used"
    assert group["addLabel"] == "Adicionar coluna alternativa", "the button that adds a row"
    assert group["addAction"] == {"name": "or_add", "provaId": "TRA"}, "what the button does"
    assert group["addDisabled"] is False, "one row of three: another may be added"


def test_tracaos_alternative_is_one_row_with_column_unit_and_decimals(js):
    # Arrange: §50's Tração, whose `or` has "Distância" in metres with 2 decimals.

    # Act: read the rows.
    rows = js["rows"]

    # Assert: one row; its three fields show the JSON's values, each at the
    # place the check names, so a problem about one lands beside it.
    assert len(rows) == 1, "one alternative, one row"
    [row] = rows
    assert row["path"] == "provas.TRA.result.or[0]", "the row's own place"
    assert row["fields"] == [
        {"path": "provas.TRA.result.or[0].column", "control": "column", "value": "Distância"},
        {"path": "provas.TRA.result.or[0].unit", "control": "text", "value": "m"},
        {"path": "provas.TRA.result.or[0].decimals", "control": "number", "value": "2"},
    ], "column, unit and decimals, with the values from the JSON"
    assert row["removes"] == {"name": "or_remove", "provaId": "TRA", "index": 0}, (
        "each row has its own remove button"
    )


def test_the_rows_column_picker_offers_the_tables_real_columns(js):
    # Arrange: the Tração fixture table's columns loaded.

    # Act: read the choices of the row's column picker.
    choices = js["columnChoices"]

    # Assert: every column of the prova's table, in the table's order.
    every_column = ["Pos", "#", "Equipe", "Distância", "Tempo", "Pontos"]
    assert choices == every_column, "the alternative is picked from the table's real columns"


def test_before_the_table_is_loaded_the_rows_column_is_a_text_field(js):
    # Arrange / Act: the same row with no table loaded.
    columns = js["columnNotLoaded"]

    # Assert: no list (the page shows a text field), as for the main column.
    assert columns is None, "no columns to offer until the table is loaded"


def test_a_result_without_alternatives_shows_no_row_and_offers_to_add_one(js):
    # Arrange: Tração with "Tempo" alone (no `or` key).

    # Act: read the group.
    group = js["groupWithoutOr"]

    # Assert: the group is there, empty, with its add button on.
    assert group["items"] == [], "no alternative, no row"
    assert group["addDisabled"] is False, "the first one may be added"


# --- Form → JSON → form ---


def test_a_configuration_with_or_goes_through_the_form_unchanged(js):
    # Arrange: §50's Tração as the JSON box holds it.
    original = as_text(EXAMPLE_50_TRACAO)

    # Act: every field typed again with what it shows, then written back (done in Node).
    written = js["roundTrip"]

    # Assert: the very same text, and the same form drawn from it.
    assert written == original, "the form must write back exactly what it read"
    assert js["sameFormAfterRoundTrip"] is True, "form → JSON → form gives the same form"


# --- Adding and removing rows ---


def test_adding_a_row_appends_an_alternative_with_an_empty_column(js):
    # Arrange: Tração with its one alternative.

    # Act: "Adicionar coluna alternativa" (done in Node).
    alternatives = js["added"]

    # Assert: the old one untouched, a new one after it whose column the check asks for.
    assert alternatives == [
        {"column": "Distância", "unit": "m", "decimals": 2},
        {"column": ""},
    ], "the new row comes last, with nothing guessed"
    assert js["addedRows"] == ["provas.TRA.result.or[0]", "provas.TRA.result.or[1]"], (
        "and the form now shows two rows"
    )


def test_the_first_row_added_creates_the_or_list(js):
    # Arrange: Tração with "Tempo" alone.

    # Act: "Adicionar coluna alternativa".
    result = js["firstAdded"]

    # Assert: the `or` key appears with one empty alternative; the rest is as it was.
    assert result["or"] == [{"column": ""}], "the list starts with one row"
    assert (result["column"], result["unit"], result["decimals"]) == ("Tempo", "s", 2), (
        "the main column is not touched"
    )


def test_removing_a_row_takes_out_that_alternative_only(js):
    # Arrange: Tração with two alternatives: "Distância" and a new empty one.

    # Act: "Remover" on the first row.
    alternatives = js["removedFirstOfTwo"]

    # Assert: the other one is what is left.
    assert alternatives == [{"column": ""}], "only the removed row is gone"


def test_removing_the_last_row_removes_the_or_key(js):
    # Arrange: Tração with its one alternative.

    # Act: "Remover" on it.
    result = js["removedLast"]

    # Assert: no `or` at all: an empty list would be refused by the check.
    assert "or" not in result, "no rows means no `or` key"
    assert result == {"column": "Tempo", "unit": "s", "decimals": 2}, "the main block stays"


def test_the_document_is_not_changed_in_place(js):
    # Arrange / Act: all the edits above were made from the same document.

    # Assert: it still reads as it did (each edit gives a new document).
    assert js["oldDocumentUntouched"] is True, "an edit never changes the document it started from"


# --- Typing in a row ---


def test_a_unit_typed_in_a_row_is_written_into_that_alternative(js):
    # Arrange: Tração's alternative in metres.

    # Act: "cm" typed in the row's unit.
    result = js["typedUnit"]

    # Assert: the alternative's unit changed; the main block's did not.
    assert result["or"][0]["unit"] == "cm", "the typed unit is the alternative's"
    assert result["unit"] == "s", "the main column keeps its own unit"


def test_a_column_picked_in_a_row_is_written_into_that_alternative(js):
    # Arrange: Tração's alternative reading "Distância".

    # Act: "Pontos" picked in the row's column.
    alternatives = js["typedColumn"]

    # Assert: the column changed, its unit and decimals kept.
    assert alternatives == [{"column": "Pontos", "unit": "m", "decimals": 2}], (
        "only the column is rewritten"
    )


# --- Keys the form has no field for ---


def test_an_alternatives_other_keys_are_listed_as_only_in_the_json(js):
    # Arrange: an alternative with penalties, a corrected column and a note (full_alternative()).

    # Act: read what the card lists as "only in the JSON".
    only_in_json = js["fullOnlyInJson"]

    # Assert: each one by its place, so the admin knows the form keeps but does not show them.
    assert only_in_json == [
        "result.or[0].penalties",
        "result.or[0].corrected_column",
        "result.or[0]._nota",
    ], "valid keys without a field are named, never hidden"


def test_an_alternatives_other_keys_survive_an_edit_of_the_row(js):
    # Arrange: the same alternative.

    # Act: its unit is retyped as "cm".
    alternative = js["fullAfterEdit"]

    # Assert: the keys the form does not show are still there, in place.
    assert alternative == {
        "column": "Distância",
        "unit": "cm",
        "decimals": 2,
        "penalties": True,
        "corrected_column": "Distância Corrigida",
        "_nota": "quando o carro para",
    }, "an edit changes one value and keeps everything else"


# --- When rows are not offered ---


def test_add_is_switched_off_at_three_rows(js):
    # Arrange: Tração with two rows, and with three.

    # Act: read the add button's state for each.
    with_two = js["twoRowsAddDisabled"]
    with_three = js["threeRowsAddDisabled"]

    # Assert: a third may be added, a fourth may not (the check accepts at most 3).
    assert with_two is False, "two rows: one more is allowed"
    assert with_three is True, "three rows: the check would refuse a fourth"


def test_with_a_clock_add_is_off_and_the_hint_says_why(js):
    # Arrange: Tração with a clock next to its alternative (which the check refuses).

    # Act: read the group.
    group = js["withClock"]

    # Assert: no more rows can be added, the reason is said, and the row
    # already there still shows so the admin can remove it.
    assert group["addDisabled"] is True, "no alternatives in a prova with a clock"
    assert "Não vale com cronômetro" in group["hint"], "the reason is said under the title"
    assert group["rows"] == 1, "the existing row stays visible"


def test_a_verdict_has_no_such_rows_and_switching_to_one_drops_them(js):
    # Arrange: Tração's number result with its alternative.

    # Act: "Passou / não passou" chosen.
    result = js["verdictResult"]

    # Assert: the rows are not offered, and the `or` key is gone with the
    # other number-only keys (the check refuses `or` next to a verdict).
    assert js["verdictGroup"] is None, "a verdict's form has no alternatives"
    assert "or" not in result, "the alternatives are dropped with the unit and decimals"
    assert result == {"column": "Tempo", "verdict": {}}, "the column stays; words are asked for"


def test_switching_back_to_a_number_does_not_bring_the_rows_back(js):
    # Arrange: the result switched to a verdict, which dropped the alternatives.

    # Act: "Número" chosen again.
    result = js["backToNumber"]

    # Assert: a plain number result: nothing is remembered behind the admin's back.
    assert result == {"column": "Tempo"}, "what was dropped stays dropped"


def test_an_or_that_is_not_a_list_is_left_to_the_json_view(js):
    # Arrange: `"or": "Distância"` typed in the JSON view (the check refuses it).

    # Act: read the group and the card's "only in the JSON" list.
    group = js["orNotAList"]

    # Assert: no rows, and no add button to overwrite it with.
    assert group["items"] == [], "nothing the form can show as rows"
    assert group["addDisabled"] is True, "the form does not write over what it cannot read"
