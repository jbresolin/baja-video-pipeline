"""Which fields and choices the pass-results form offers, in Node (LIVESTACK-77).

What this module is for: the form per prova on Settings is drawn from the
configuration's JSON by static/js/results_config_fields.js (which fields,
their values and choices, what is switched off and why). These tests read
what it offers for the design's examples, with the fixture tables'
columns loaded.

What these tests prove:
* the column pickers offer the chosen table's real columns (the fixture
  tables), with their kind in pt-BR, the speed's its own table's, and a
  text field before the table is loaded;
* the table picker offers the event's tables and defaults to the prova's id;
* the choices follow the check's rules: no clock next to a verdict, the
  result's timing only without a clock, the speed only with a clock;
* the prova pickers skip provas already configured.

What they do not cover: what a change writes (test_results_configurator_js.py),
where problems show (test_results_configurator_problems_js.py), a real browser.
"""

import pytest

from tests.review_ui.configurator_form_node import form_script_results


@pytest.fixture(scope="module")
def js() -> dict:
    """What the form's scripts did with the cases (configurator_form_node.py)."""
    return form_script_results()


def test_the_column_pickers_offer_the_tables_real_columns(js):
    # Arrange: the fixture tables' columns loaded (Manobrabilidade, Velocidade, Suspensão).
    offers = js["offers"]

    # Act / Assert: every column of the prova's table, in the table's order.
    every_man_column = ["Pos", "#", "Equipe", "Tempo", "Tempo Corrigido", "Pontos"]
    assert offers["resultColumns"] == every_man_column, "the result's column picker"
    assert offers["clockColumns"] == every_man_column, "the clock's column picker, same table"
    assert offers["speedColumns"] == ["Pos", "#", "Equipe", "Velocidade", "Pontos"], (
        "the speed's column picker offers its own table's (VEL) columns"
    )
    assert offers["correctedOptional"] is True, "the corrected column may be left empty"
    # The kind is said next to each header, in pt-BR.
    assert "Passou Obstáculo 1 (lista, um valor por passagem)" in offers["verdictColumns"]


def test_before_a_table_is_loaded_a_column_is_a_text_field(js):
    # Arrange / Act: the same card with no table loaded.
    columns = js["offers"]["notLoaded"]

    # Assert: no list (the page shows a text field and the table's status).
    assert columns is None, "no columns to offer until the table is loaded"


def test_the_table_picker_offers_the_events_tables_and_defaults_to_the_provas_id(js):
    # Arrange / Act: the table field of Manobrabilidade, with and without `resultado`.
    offers = js["offers"]

    # Assert: the four tables; without the key, the prova's own id.
    assert offers["tableChoices"] == ["MAN", "ACE", "VEL", "SUS"], "the event's tables"
    assert offers["tableValueDefault"] == "MAN", "no `resultado`: the table with the prova's id"


def test_a_verdict_cannot_switch_a_clock_on(js):
    # Arrange: §43's Suspensão 1 (a verdict, no clock).

    # Act: read its clock switch.
    switch = js["offers"]["clockSwitchWithVerdict"]

    # Assert: off and disabled, saying why (the check refuses a clock next to a verdict).
    assert (switch["value"], switch["disabled"]) == (False, True), "no clock with a verdict"
    assert "não tem tempo" in switch["hint"], "the reason is said under the switch"


def test_the_results_timing_is_offered_only_without_a_clock(js):
    # Arrange: Manobrabilidade with a clock, and without one.
    offers = js["offers"]

    # Act: which timing options are disabled.
    with_clock = {
        option["value"]: option.get("disabled", False) for option in offers["startWithClock"]
    }
    without = {
        option["value"]: option.get("disabled", False) for option in offers["startWithoutClock"]
    }

    # Assert: with a clock only "the whole clip" (it appears when the clock
    # stops, design §36); without one all three.
    assert with_clock == {"whole": False, "mark": True, "end": True}, "with a clock"
    assert without == {"whole": False, "mark": False, "end": False}, "without a clock"


def test_the_speed_is_offered_only_with_a_clock(js):
    # Arrange / Act: the speed switch of a prova without and with a clock.
    offers = js["offers"]

    # Assert: disabled without a clock (the speed is drawn under it), free with one.
    assert offers["speedSwitchWithoutClock"] is True, "no clock: no speed"
    assert offers["speedSwitchWithClock"] is False, "with a clock the speed can be switched on"


def test_the_prova_pickers_skip_provas_already_configured(js):
    # Arrange: §32's example configures MAN and SUS; ST1, ST2, ST3 and AVF are free.
    offers = js["offers"]

    # Act / Assert: MAN's own picker offers itself and the free ones; "Adicionar
    # prova" only the free ones; SUS (not synced) is titled so.
    assert offers["provaChoices"] == ["MAN", "AVF", "ST1", "ST2", "ST3"], "the rename choices"
    assert offers["toAdd"] == ["AVF", "ST1", "ST2", "ST3"], "what can be added"
    assert offers["unsyncedTitle"] == "SUS (não sincronizada)", "an id no synced prova has"


def test_each_verdict_word_is_a_row_with_its_own_problem_place(js):
    # Arrange / Act: the rows of §43's verdict.
    paths = js["offers"]["verdictRowPaths"]

    # Assert: one per word, named as the check names a word's problem.
    assert paths == ["provas.ST1.result.verdict.SIM", "provas.ST1.result.verdict.NÃO"]
