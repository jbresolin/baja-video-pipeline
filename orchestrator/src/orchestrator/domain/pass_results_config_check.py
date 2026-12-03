"""Check a pass-results configuration part by part, for the Settings form (LIVESTACK-77).

A save (PUT /admin/pass-results/config) refuses a configuration with its
first problem only: parse_config stops there. The Settings form shows
each problem next to its field while the admin edits, and with several
provas it should show each prova's problem at once, not one at a time.

So the text is checked here with the very same parse_config_document a
save runs, once per part of the document:

    the top level   its own keys ("provas" required, nothing unknown)
    "penalties"     the icon names
    each prova      in the order written, "_" comment keys left out

Each part gives at most its first problem; a prova's problems never hide
another prova's. Two promises hold, and the tests check both:

* the list is empty exactly when a save of the same text is accepted;
* the problem a save would report is always in the list, so the form
  never meets a refusal it did not show next to a field.
"""

from typing import Any

from orchestrator.domain.pass_results_config import parse_config_document, read_json
from orchestrator.domain.pass_results_config_values import ConfigError, map_entries
from shared.models import PassResultsConfigCheckResponse, PassResultsConfigProblem

# The top-level keys checked as parts of their own.
PART_KEYS = ("penalties", "provas")


def config_problems(text: str) -> list[ConfigError]:
    """The first problem of every part of `text`; [] when a save would accept it."""
    if not text.strip():
        # Empty means "nothing configured", which a save accepts.
        return []
    try:
        document = read_json(text)
    except ConfigError as not_json:
        return [not_json]
    try:
        parse_config_document(document)
        return []
    except ConfigError as error:
        problem_a_save_reports = error
    if not isinstance(document, dict):
        # A list or a number at the top: there are no parts to check.
        return [problem_a_save_reports]
    problems = _problems_by_part(document)
    if not any(_same(problem, problem_a_save_reports) for problem in problems):
        # Should not happen (the parts cover the whole document), but if it
        # did, the form must still show what a save would say.
        problems.insert(0, problem_a_save_reports)
    return problems


def check_response(text: str) -> PassResultsConfigCheckResponse:
    """POST /admin/pass-results/check: the problems as the API answers them."""
    problems = [
        PassResultsConfigProblem(
            path=".".join(error.path),
            problem=error.problem,
            message=str(error),
            details=error.details(),
        )
        for error in config_problems(text)
    ]
    return PassResultsConfigCheckResponse(valid=not problems, problems=problems)


def _problems_by_part(document: dict) -> list[ConfigError]:
    """Each part checked alone, as a small document of its own."""
    problems: list[ConfigError] = []

    # The top level: every key but the two parts below (an unknown key,
    # "provas" missing). An empty "provas" stands in for the real one.
    top_level = {key: value for key, value in document.items() if key not in PART_KEYS}
    if "provas" in document:
        top_level["provas"] = {}
    _add_first_problem(problems, top_level)

    if "penalties" in document:
        _add_first_problem(problems, {"penalties": document["penalties"], "provas": {}})

    provas = document.get("provas")
    if not isinstance(provas, dict):
        # "provas" missing (reported above) or not an object (reported here).
        if "provas" in document:
            _add_first_problem(problems, {"provas": provas})
        return problems
    for prova_id, entry in map_entries(provas, ["provas"]):
        _add_first_problem(problems, {"provas": {prova_id: entry}})
    return problems


def _add_first_problem(problems: list[ConfigError], part: dict[str, Any]) -> None:
    """Check one part with the save's own function; keep its problem if it has one."""
    try:
        parse_config_document(part)
    except ConfigError as error:
        problems.append(error)


def _same(first: ConfigError, second: ConfigError) -> bool:
    return first.details() == second.details()
