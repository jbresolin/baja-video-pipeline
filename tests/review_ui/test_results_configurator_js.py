"""The pass-results form's fields and the JSON they write, in Node (LIVESTACK-77).

What this module is for: on Settings, "Resultados das passagens" is a form
per prova instead of a JSON box to type into. The form is drawn from the
JSON (static/js/results_config_fields.js says which fields, with which
values and choices) and writes every change back into it
(static/js/results_config_model.js for a value, _changes.js for a change of
shape). The JSON is what "Salvar" stores, as before.

What these tests prove, on the scripts themselves:
* every example configuration of the design (§32–§45) goes through the
  form unchanged: drawn, every field typed again with what it shows, and
  written back gives the very same JSON text, and the form drawn from that
  text is the same form (form → JSON → form);
* keys the form does not know ("_comment", a future key) stay where they
  were through edits, and the form lists them as "only in the JSON";
* each change of shape writes what the check expects (a verdict drops the
  number-only keys, a block switched on starts with an empty column, …);
* typed values are written as the check reads them.

What they do not cover: the choices the form offers
(test_results_configurator_offers_js.py); where problems show and the preview's pills
(test_results_configurator_problems_js.py); the page against the real
orchestrator (test_results_configurator_page.py); a real browser (the
scripts are tested in Node on stand-ins; the PR's screenshots were taken
with Chromium).
"""

import pytest

from tests.orchestrator.configurator_data import DESIGN_EXAMPLES, as_text
from tests.review_ui.configurator_form_node import form_script_results, with_notes


@pytest.fixture(scope="module")
def js() -> dict:
    """What the form's scripts did with the cases (configurator_form_node.py)."""
    return form_script_results()


# --- Form → JSON → form ---


@pytest.mark.parametrize("name", list(DESIGN_EXAMPLES))
def test_every_example_goes_through_the_form_unchanged(js, name):
    # Arrange: one example of the design, drawn as a form (done in Node).
    original = as_text(DESIGN_EXAMPLES[name])

    # Act: every field typed again with what it shows, then written back.
    trip = js["roundTrips"][name]

    # Assert: the very same JSON text, and the same form drawn from it.
    assert trip["written"] == original, f"{name}: the form must write back exactly what it read"
    assert trip["sameForm"] is True, f"{name}: form → JSON → form must give the same form"


# --- Keys the form does not know ---


def test_unknown_keys_stay_in_place_through_edits(js):
    # Arrange: Manobrabilidade with "_nota" notes and a "futuro" key (with_notes()).
    original = with_notes()

    # Act: unit changed, clock off and on, an extra added, the prova renamed ST2.
    edited = js["unknownKeys"]["edited"]

    # Assert: every unknown key is still there with its value.
    prova = edited["provas"]["ST2"]
    assert edited["_comment"] == original["_comment"], "the top-level note stays"
    assert edited["penalties"]["_nota"] == original["penalties"]["_nota"], (
        "the penalties' note stays"
    )
    assert prova["_nota"] == original["provas"]["MAN"]["_nota"], (
        "the prova's note follows the rename"
    )
    assert prova["futuro"] == {"from": "a later version"}, "a key from a later version is kept"
    assert prova["result"]["_nota"] == "and one on its result", "the result's note stays"
    # And the edits themselves happened.
    assert prova["result"]["unit"] == "seg", "the typed unit was written"
    assert prova["clock"] == {"column": ""}, "the clock switched on again starts with no column"


def test_the_form_lists_what_only_the_json_shows(js):
    # Arrange / Act: the keys the form lists for the prova and the top (done in Node).
    only_in_json = js["unknownKeys"]

    # Assert: the notes and the unknown key, by their place.
    assert only_in_json["onlyInJson"] == ["_nota", "futuro", "result._nota"], (
        "the prova's card says which of its keys only the JSON shows"
    )
    assert only_in_json["topOnlyInJson"] == ["_comment", "penalties._nota"], (
        "the top of the form says the same for the document's own keys"
    )


def test_a_rename_keeps_the_provas_place_in_the_list(js):
    # Arrange: provas MAN only (with_notes()), renamed to ST2 (done in Node).

    # Act: read the order of the provas after the edits.
    order = js["unknownKeys"]["provaOrder"]

    # Assert: still one prova, under its new id.
    assert order == ["ST2"], "a rename replaces the key where it was"


# --- Changes of shape ---


def test_switching_a_number_to_a_verdict_drops_the_number_only_keys(js):
    # Arrange: §32's SUS result (unit, decimals, an extra, the last 3 s).

    # Act: "Passou / não passou" chosen (done in Node).
    result = js["shapes"]["numberToVerdict"]

    # Assert: unit and decimals gone (a verdict refuses them even at their
    # defaults), column, extra and timing kept, and an empty word list.
    assert "unit" not in result and "decimals" not in result, "number-only keys dropped"
    assert result["column"] == "Tempo[s]", "the column is kept"
    assert result["extra"][0]["column"] == "Obstáculos", "the extra columns are kept"
    assert result["seconds_before_end"] == 3, "when it appears is kept"
    assert result["verdict"] == {}, "no words yet: the check asks for one beside the list"


def test_switching_a_verdict_to_a_number_drops_the_words_and_their_count(js):
    # Arrange: §43's Suspensão 1.

    # Act: "Número" chosen.
    result = js["shapes"]["verdictToNumber"]

    # Assert: only the column is left.
    assert result == {"column": "Passou Obstáculo 1"}, "verdict and count dropped, column kept"


def test_nothing_on_the_line_removes_the_result_block(js):
    # Arrange / Act: "Nada" chosen for Suspensão 1.
    prova = js["shapes"]["resultOff"]

    # Assert: no result block (the check then asks for a result or a clock).
    assert "result" not in prova, "'Nada' means no result block"


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        # From the mark: from_mark true.
        pytest.param("startMark", {"from_mark": True}, id="from-the-mark"),
        # The last N s: N starts at 3, the design's example.
        pytest.param("startEnd", {"seconds_before_end": 3}, id="the-last-n-seconds"),
        # Back to the whole clip: neither key, exactly as before LIVESTACK-75.
        pytest.param("startWhole", {}, id="the-whole-clip"),
    ],
)
def test_when_the_result_appears_writes_one_key_or_none(js, change, expected):
    # Arrange: §43's Suspensão 1, which has neither key.

    # Act: the choice made (done in Node).
    result = js["shapes"][change]

    # Assert: only the chosen key, the rest of the block as it was.
    timing = {key: result[key] for key in ("from_mark", "seconds_before_end") if key in result}
    assert timing == expected, f"'{change}' must write {expected}"
    assert result["verdict"] == {"SIM": "Passou", "NÃO": "Não passou"}, "the words are untouched"


def test_blocks_switched_on_start_with_their_required_keys_empty(js):
    # Arrange / Act: the clock switched on, the speed switched on (done in Node).
    shapes = js["shapes"]

    # Assert: empty required values, which the check asks to fill in beside them.
    assert shapes["clockOn"] == {"column": ""}, "a new clock has an empty column"
    assert shapes["speedOn"] == {"resultado": "", "column": ""}, (
        "a new speed needs its table and column"
    )


def test_the_speed_for_the_last_seconds_starts_at_three(js):
    # Arrange / Act: §40's AVF speed switched to "the last N s".
    speed = js["shapes"]["speedEnd"]

    # Assert: N = 3, the rest unchanged.
    assert speed["seconds_before_end"] == 3, "N starts at the design's 3 s"
    assert speed["column"] == "Velocidade", "the rest of the speed block stays"


def test_rows_and_items_are_added_removed_and_rebuilt(js):
    # Arrange: the edits made in Node (see each line).
    shapes = js["shapes"]

    # Act / Assert: the count off removes it; an extra switched to names by
    # count keeps nothing typed; removing SUS's only extra removes the list.
    assert "count" not in shapes["countOff"], "the count switched off is removed"
    assert shapes["extraByCount"] == [{"column": "", "unit": {"one": "", "other": ""}}], (
        "an extra whose unit is names by count gets both names"
    )
    assert "extra" not in shapes["extraRemoved"], "no extras left: no empty list"
    # Rows of a map keep its "_" note first, then the rows in their new order.
    assert list(shapes["verdictRows"].items()) == [
        ("_nota", "como na súmula"),
        ("NÃO", "Não passou"),
        ("SIM", "Passou"),
    ], "the words are written in the order shown, notes kept"
    assert shapes["repeated"] == [2], "the third row repeats the first word and is pointed out"


def test_adding_and_removing_provas(js):
    # Arrange: §32's example (MAN, SUS).
    shapes = js["shapes"]

    # Act / Assert: an added prova goes last, with an empty column to fill in.
    assert shapes["added"] == {"result": {"column": ""}}, "a new prova starts with an empty column"
    assert shapes["addedOrder"] == ["MAN", "SUS", "ST3"], "added at the end"
    assert shapes["removed"] == ["SUS"], "removed from the list"
    assert shapes["renamedOrder"] == ["ST2", "SUS"], "renamed in place"
    assert shapes["oldDocumentUntouched"] is True, "each change gives a new document"


# --- Values typed ---


def test_typed_values_are_written_as_the_check_reads_them(js):
    # Arrange / Act: values typed in Node (see the names).
    typed = js["typed"]

    # Assert: each as the configuration means it.
    assert typed["defaultOnAbsentKey"] is False, "retyping a default never adds a key"
    assert typed["decimalsTwo"] == 2, "a whole number is written as a number"
    assert typed["decimalsEmptied"] is False, "an emptied number field removes its key (default)"
    assert typed["decimalsText"] == "dois", "text is kept as typed, so the check says why beside it"
    assert typed["correctedEmptied"] is False, "an emptied optional column removes its key"
    assert typed["secondsEmptied"] is None, "an emptied N is null, which the check refuses"
    assert typed["secondsDecimal"] == 2.5, "N may have decimals"
    assert typed["pathText"] == "provas.SUS.result.extra[0].unit.one", (
        "paths as the check writes them"
    )
