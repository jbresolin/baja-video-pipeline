"""Where the pass-results form shows problems, and what its preview draws, in Node (LIVESTACK-77).

What this module is for: while the admin edits the form, the page asks
the orchestrator's check (the one a save runs) and shows each problem
beside the field it is about. The check names the field by a path
("provas.MAN.result.decimals"); every field, row and section of the form
carries the path it is about (static/js/results_config_fields.js), and
static/js/results_config_problems.js puts each problem at that field or,
when it has none (a misspelt key), at the nearest place that has one.
Under each prova, the live preview draws the pills a clip would show
(static/js/results_config_preview.js).

What these tests prove:
* for every rule of the check (configurator_bad_configs.py: one bad
  configuration per problem code), the problem the real check reports,
  with the sentence the page shows, lands at the field it is about, or,
  for a field the form does not show for that kind of result, at its
  block; never nowhere;
* the problems' count per prova;
* the preview's pills for a number result, a verdict, a clock with the
  speed under it, and a car with no result yet.

What they do not cover: the check itself (tests/orchestrator/
test_results_configurator_check.py), the page against the real
orchestrator (test_results_configurator_page.py), a real browser.
"""

import pytest

from orchestrator.domain.pass_results_config_check import check_response
from review_ui.pass_results_configurator_view import check_answer
from tests.orchestrator.configurator_bad_configs import BAD_CONFIGS
from tests.review_ui.configurator_node import SYNCED_PROVAS, fixture_columns, run_node

NODE_SCRIPT = """
const model = await import(`${scripts}/results_config_model.js`);
const fields = await import(`${scripts}/results_config_fields.js`);
const problems = await import(`${scripts}/results_config_problems.js`);
const preview = await import(`${scripts}/results_config_preview.js`);

// The places of the form drawn from a text: every field, row, section, prova.
function placesFor(text) {
  const read = model.readConfigText(text);
  if (!read.ok) return new Set([""]);
  const document = read.document;
  const context = {
    provas: input.provas,
    configuredIds: new Set(model.configuredProvaIds(document)),
    tables: null,
    columnsByTable: input.columns,
  };
  const card = (id) => fields.provaCard(id, document.provas[id], context);
  const cards = model.configuredProvaIds(document).map(card);
  return fields.pathsOnTheForm(cards, fields.penaltiesCard(document));
}

const placed = {};
for (const bad of input.bad) {
  const byPlace = problems.problemsByPlace(bad.problems, placesFor(bad.text));
  placed[bad.name] = Object.fromEntries([...byPlace].map(([place, messages]) => [place, messages]));
}

const counts = problems.problemCountByProva([
  { path: "provas.MAN.result.decimals" }, { path: "provas.MAN.clock.column" },
  { path: "provas.ST1.result.verdict.SIM" }, { path: "penalties.cone.one" }, { path: "" },
]);

const parents = ["provas.MAN.result.extra[2].unit.one", "provas.MAN.result.extra[2]", "provas", ""]
  .map((path) => problems.parentPath(path));

const pills = Object.fromEntries(Object.entries(input.pills).map(([name, case_]) => [
  name, preview.previewParts(case_),
]));

console.log(JSON.stringify({ placed, counts, parents, pills }));
"""

# Where each rule's problem shows, when that is not its own path: the form
# shows no field for the key in that kind of result, so its block does.
PLACE_WHEN_NOT_ITS_OWN = {
    # The text is not JSON: the form cannot be drawn, the top says it.
    "not JSON": "",
    # A misspelt key has no field: its block shows it.
    "a misspelt key": "provas.MAN.result",
    # A unit next to a verdict: a verdict's form has no unit field.
    "unit with a verdict": "provas.ST1.result",
    # A count next to a number: a number's form has no count field.
    "count without a verdict": "provas.MAN.result",
    # A verdict inside an alternative (LIVESTACK-89): an alternative's row
    # has no verdict field, so the row itself shows it.
    "a verdict in an alternative": "provas.TRA.result.or[0]",
}

# The preview's pills (as the relay sends them), one row per kind of result.
PILLS = {
    # Manobrabilidade, car 26, passagem 2: a time with penalties and a correction.
    "number": {
        "pills": {"car_number": 26, "team_name": "Serra Azul", "school_name": "FESA",
                  "result_text": "66 s · 4 cones → 86 s", "clock": {"text": "66,0", "unit": "s"},
                  "speed": None},
        "provaName": "Manobrabilidade", "passagem": 2,
    },
    # Suspensão 1, car 14: a word and a count, no clock.
    "verdict": {
        "pills": {"car_number": 14, "team_name": "Pampa", "school_name": None,
                  "result_text": "Passou · 1 cone", "clock": None, "speed": None},
        "provaName": "Suspensão 1", "passagem": 1,
    },
    # Aceleração e Velocidade, car 1: no line, the clock and the speed under it.
    "clock and speed": {
        "pills": {"car_number": 1, "team_name": "Vale do Sol", "school_name": None,
                  "result_text": None, "clock": {"text": "4,35", "unit": "s"},
                  "speed": {"text": "37,2", "unit": "km/h"}},
        "provaName": "Aceleração e Velocidade", "passagem": 1,
    },
    # Car 2's second run was never run: no line, no clock (only names).
    "missing value": {
        "pills": {"car_number": 2, "team_name": "Vento Sul", "school_name": None,
                  "result_text": None, "clock": None, "speed": None},
        "provaName": "Aceleração e Velocidade", "passagem": 2,
    },
}  # fmt: skip


@pytest.fixture(scope="module")
def js() -> dict:
    """Everything the Node script printed; the problems come from the real check."""
    bad = [
        {
            "name": config.name,
            "text": config.text,
            "problems": check_answer(check_response(config.text))["problems"],
        }
        for config in BAD_CONFIGS
    ]
    cases = {
        "bad": bad,
        "provas": SYNCED_PROVAS,
        "columns": fixture_columns(),
        "pills": PILLS,
    }
    return run_node(NODE_SCRIPT, cases)


@pytest.mark.parametrize("bad", BAD_CONFIGS, ids=lambda bad: bad.name)
def test_each_rules_problem_shows_beside_its_field(js, bad):
    # Arrange: a configuration that breaks one rule (row comment: bad.why),
    # checked by the real check; its form drawn in Node.
    expected_place = PLACE_WHEN_NOT_ITS_OWN.get(bad.name, bad.path)

    # Act: where the form puts the problems.
    placed = js["placed"][bad.name]

    # Assert: the rule's sentence is at its field (or its block), in pt-BR.
    assert expected_place in placed, f"{bad.name}: must show at '{expected_place}', not {placed}"
    sentences = " ".join(placed[expected_place])
    assert sentences and "configuração não é válida" not in sentences, (
        f"{bad.name}: the rule's own pt-BR sentence, not the generic one"
    )


def test_every_problem_of_a_configuration_finds_a_place(js):
    # Arrange: all the bad configurations' problems.

    # Act: count those placed.
    placed_count = sum(
        len(messages) for name in js["placed"] for messages in js["placed"][name].values()
    )

    # Assert: as many as the check reported: none is ever dropped.
    reported = sum(len(check_response(bad.text).problems) for bad in BAD_CONFIGS)
    assert placed_count == reported, "every problem shows somewhere on the form"


def test_problems_are_counted_per_prova_for_the_cards_title(js):
    # Arrange / Act: five problems, two of MAN, one of ST1, two outside the provas.
    counts = js["counts"]

    # Assert: only the provas' own.
    assert counts == {"MAN": 2, "ST1": 1}, "each card says how many of its problems there are"


def test_a_path_climbs_to_its_parent_one_step_at_a_time(js):
    # Arrange / Act: parents of an extra's name, an extra, "provas" and the top.
    parents = js["parents"]

    # Assert: the item first, then the list, …, and the top stays the top.
    assert parents == ["provas.MAN.result.extra[2].unit", "provas.MAN.result.extra", "", ""]


# --- The preview's pills ---


def test_a_number_results_pills(js):
    # Arrange: Manobrabilidade's answer for car 26, passagem 2 (PILLS above).

    # Act: the parts the preview draws.
    parts = js["pills"]["number"]

    # Assert: the car chip and team, the role pill with the passagem, the
    # line split as the clip splits it (times with their small unit, as
    # typed: LIVESTACK-78), the clock.
    assert parts["name"] == [{"text": "26", "kind": "chip"}, {"text": "SERRA AZUL", "kind": "team"}]
    assert [part["text"] for part in parts["role"]] == ["MANOBRABILIDADE", "PASSAGEM 2", "FESA"]
    assert parts["result"] == [
        {"text": "66", "kind": "words", "unit": "s"},
        {"text": "·", "kind": "separator"},
        {"text": "4 CONES", "kind": "words"},
        {"text": "→", "kind": "arrow"},
        {"text": "86", "kind": "words", "unit": "s"},
    ], "the result pill as the worker draws it"
    # The clock's unit is drawn as typed, in lowercase Roboto Condensed
    # (LIVESTACK-76, design §47), like the result line's units above.
    assert parts["clock"] == {"digits": "66,0", "unit": "s"}, (
        "the clock stopped on the official time"
    )
    assert parts["speed"] is None, "no speed in Manobrabilidade"


def test_a_verdicts_pills(js):
    # Arrange / Act: Suspensão 1, car 14.
    parts = js["pills"]["verdict"]

    # Assert: the word and its count, no clock.
    assert [part["text"] for part in parts["result"]] == ["PASSOU", "·", "1 CONE"]
    assert parts["clock"] is None, "a verdict has no clock"


def test_a_clock_with_the_speed_under_it(js):
    # Arrange / Act: AVF, car 1.
    parts = js["pills"]["clock and speed"]

    # Assert: no line, the clock and the speed with their units as typed
    # (lowercase Roboto Condensed since LIVESTACK-76, design §47).
    assert parts["result"] == [], "AVF has no result line"
    assert parts["clock"] == {"digits": "4,35", "unit": "s"}, "the clock's unit as configured"
    assert parts["speed"] == {"digits": "37,2", "unit": "km/h"}, "the speed's unit as configured"


def test_a_missing_value_draws_only_the_names(js):
    # Arrange / Act: AVF, car 2, passagem 2 (not run).
    parts = js["pills"]["missing value"]

    # Assert: the lower third only; nothing that would show a value not published.
    assert (parts["result"], parts["clock"], parts["speed"]) == ([], None, None)
    assert parts["name"][0] == {"text": "2", "kind": "chip"}, "the car is still named"
