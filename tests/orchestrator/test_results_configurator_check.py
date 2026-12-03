"""Checking a pass-results configuration part by part, for the Settings form (LIVESTACK-77).

What this module is for: the Settings form shows each problem of the
configuration next to its field while the admin edits. It asks
POST /admin/pass-results/check, which runs the very check a save runs
(parse_config_document) on each part of the document: the top level, the
penalty names, then each prova. So the form and a save can never disagree.

What these tests prove:
* every example configuration of the design (§32–§45) is valid;
* every rule of the check (one bad configuration per problem code, in
  configurator_bad_configs.py) is found, at the path of its field, with the
  details a save's 422 carries, and a save refuses the same text the same way;
* several provas' problems are reported at once, one per prova;
* "valid" is true exactly when a save is accepted, and the route is for
  admins only and stores nothing.

What they do not cover: the pt-BR sentences and where the form puts them
(tests/review_ui/test_results_configurator_page.py and _js.py).
"""

import copy

import pytest

from orchestrator.domain.pass_results_config_check import config_problems
from tests.orchestrator.configurator_bad_configs import BAD_CONFIGS, EVERY_PROBLEM_CODE
from tests.orchestrator.configurator_data import (
    DESIGN_EXAMPLES,
    EXAMPLE_32_NATIONAL,
    EXAMPLE_43_VERDICT,
    as_text,
)
from tests.orchestrator.pass_results_data import save_config

CHECK = "/admin/pass-results/check"


def check(harness, text: str) -> dict:
    """POST /admin/pass-results/check as the admin; the answer as JSON."""
    response = harness.client.post(CHECK, json={"config_text": text}, auth=harness.admin_auth)
    assert response.status_code == 200, response.text
    return response.json()


# --- Good configurations ---


@pytest.mark.parametrize("name", list(DESIGN_EXAMPLES))
def test_every_example_of_the_design_is_valid(harness, name):
    # Arrange: one of the design's example configurations, as the box holds it.
    text = as_text(DESIGN_EXAMPLES[name])

    # Act: check it through the API.
    answer = check(harness, text)

    # Assert: valid, no problems.
    assert answer == {"valid": True, "problems": []}, f"{name} must be a valid configuration"


def test_an_empty_text_is_valid_because_it_means_nothing_configured(harness):
    # Arrange: the box emptied (results switched off), spaces and line ends only.
    text = "  \n"

    # Act: check it.
    answer = check(harness, text)

    # Assert: valid, as a save accepts it.
    assert answer["valid"] is True, "an empty configuration switches results off and is valid"


# --- Every rule, at its field ---


def test_the_table_of_bad_configurations_covers_every_problem_code():
    # Arrange: the problem codes the rows of the table use.
    codes_in_the_table = {bad.problem for bad in BAD_CONFIGS}

    # Act / Assert: no rule of the check is left without a row.
    assert codes_in_the_table == EVERY_PROBLEM_CODE, "one bad configuration per rule"


@pytest.mark.parametrize("bad", BAD_CONFIGS, ids=lambda bad: bad.name)
def test_each_rule_is_found_at_the_path_of_its_field(harness, bad):
    # Arrange: a configuration that breaks one rule (row comment: bad.why).
    text = bad.text

    # Act: check it.
    answer = check(harness, text)

    # Assert: not valid, and the problem names the field and the rule.
    assert answer["valid"] is False, f"{bad.name}: {bad.why}"
    found = [(problem["path"], problem["problem"]) for problem in answer["problems"]]
    assert (bad.path, bad.problem) in found, f"{bad.name} must be reported at {bad.path}"


@pytest.mark.parametrize("bad", BAD_CONFIGS, ids=lambda bad: bad.name)
def test_a_save_refuses_the_same_text_with_a_problem_the_check_listed(harness, bad):
    # Arrange: the same bad configuration.
    listed = check(harness, bad.text)["problems"]

    # Act: try to save it.
    response = save_config(harness, bad.text)

    # Assert: refused with 422, and its details are those of a listed
    # problem, so the form already showed what the save says.
    assert response.status_code == 422, f"{bad.name} must be refused by a save"
    refused_with = response.json()["error"]["details"]
    assert refused_with in [problem["details"] for problem in listed], (
        f"the save's refusal of '{bad.name}' must be one the check showed next to a field"
    )


# --- Several problems at once ---


def test_each_provas_problem_is_reported_at_once_not_only_the_first(harness):
    # Arrange: the §32 example with two broken provas and a broken penalty
    # name, three problems a save would report one at a time.
    config = copy.deepcopy(EXAMPLE_32_NATIONAL)
    config["provas"]["MAN"]["result"]["decimals"] = 9
    config["provas"]["SUS"]["result"]["unit"] = "unidade longa demais"
    config["penalties"]["gate"]["other"] = ""

    # Act: check it.
    answer = check(harness, as_text(config))

    # Assert: all three, the shared part first, then the provas in order.
    found = [(problem["path"], problem["problem"]) for problem in answer["problems"]]
    assert found == [
        ("penalties.gate.other", "empty_text"),
        ("provas.MAN.result.decimals", "out_of_range"),
        ("provas.SUS.result.unit", "too_long"),
    ], "one problem per part, in the order of the document"


def test_a_prova_reports_only_its_first_problem(harness):
    # Arrange: Suspensão 1 with two problems in the same prova: a unit
    # (refused next to a verdict) and an empty count name.
    config = copy.deepcopy(EXAMPLE_43_VERDICT)
    config["provas"]["ST1"]["result"]["unit"] = "s"
    config["provas"]["ST1"]["result"]["count"]["one"] = ""

    # Act: check it.
    problems = config_problems(as_text(config))

    # Assert: one problem for the prova, the one a save reports.
    assert [problem.problem for problem in problems] == ["not_with_verdict"], (
        "a prova gives its first problem, as a save does"
    )


def test_an_unknown_top_level_key_is_reported_with_the_provas_problems(harness):
    # Arrange: a typo at the top ("penaltys") and a broken prova.
    config = copy.deepcopy(EXAMPLE_43_VERDICT)
    config["penaltys"] = {}
    config["provas"]["ST1"]["result"]["verdict"] = {}

    # Act: check it.
    found = [(error.path, error.problem) for error in config_problems(as_text(config))]

    # Assert: both, the top level first.
    assert found == [
        (["penaltys"], "unknown_key"),
        (["provas", "ST1", "result", "verdict"], "empty_verdict"),
    ], "the top level and the prova are separate parts"


@pytest.mark.parametrize(
    ("text", "path", "problem"),
    [
        # A list at the top: there are no parts, the one problem is the save's.
        pytest.param("[1, 2]", "", "wrong_type", id="a-list-at-the-top"),
        # No "provas" at all: the top level says it is missing.
        pytest.param('{"penalties": {}}', "provas", "missing_key", id="no-provas"),
        # "provas" is not an object: reported on its own.
        pytest.param('{"provas": []}', "provas", "wrong_type", id="provas-not-an-object"),
    ],
)
def test_a_document_without_parts_gives_the_saves_own_problem(harness, text, path, problem):
    # Arrange: a document the form cannot split (row ids say how).

    # Act: check it.
    answer = check(harness, text)

    # Assert: exactly the problem a save reports.
    found = [(item["path"], item["problem"]) for item in answer["problems"]]
    assert found == [(path, problem)], "the save's problem, alone"


def test_not_json_carries_the_line_and_column_like_a_save(harness):
    # Arrange: a text cut on its second line.
    text = '{\n  "provas": {'

    # Act: check it.
    problem = check(harness, text)["problems"][0]

    # Assert: the place in the text, which the page writes in pt-BR.
    assert problem["problem"] == "not_json", "text that is not JSON"
    assert problem["details"]["line"] == 2, "the line where the JSON stops"


# --- The route ---


def test_the_check_stores_nothing_and_writes_no_history(harness):
    # Arrange: a valid configuration saved, and the history's length now.
    save_config(harness, as_text(EXAMPLE_43_VERDICT))
    before = harness.client.get("/admin/audit", auth=harness.admin_auth).json()["events"]

    # Act: check another configuration.
    check(harness, as_text(EXAMPLE_32_NATIONAL))

    # Assert: the saved text did not change and no admin change was recorded.
    saved = harness.client.get("/admin/pass-results", auth=harness.admin_auth).json()
    assert saved["config_text"] == as_text(EXAMPLE_43_VERDICT), "a check never saves"
    after = harness.client.get("/admin/audit", auth=harness.admin_auth).json()["events"]
    assert after == before, "a check is not an admin change"


def test_a_reviewer_cannot_use_the_check(harness):
    # Arrange: a reviewer's session (not an admin).

    # Act: ask for a check.
    response = harness.client.post(CHECK, json={"config_text": "{}"}, auth=harness.reviewer_auth)

    # Assert: forbidden, like every admin route.
    assert response.status_code == 403, "the configuration is the admins' business"
