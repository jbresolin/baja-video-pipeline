"""The text of a run not completed, per prova, in the pass-results configuration (LIVESTACK-91).

What this module is for: from the abort mark of an abandoned run, the clip
shows a text in the clock's place (or the result line's). Each prova may
say which, at the top of its entry:

    "MAN": {"abort_text": "Não concluiu", "result": {...}, "clock": {...}}

Left out, the text is "NÃO CONCLUIU". It is drawn **exactly as typed**:
upper or lower case is kept (the lowercase rules of §47 are about units,
not about this text). It is text, not empty, at most 60 characters (one
pill), like a general video's title.

What these tests prove:

* the configured text is used verbatim, case and accents included, and
  reaches the job (Job.pass_abort.text);
* without the key the default is used;
* bad values are refused with the key's place and the problem code the
  Settings page already writes in pt-BR;
* the Settings form's check (POST /admin/pass-results/check, what the
  form calls on every change) accepts and refuses the same, and a text
  saved there comes back unchanged (the round trip of the form's JSON).

What they do not cover: the form's field itself, drawn in the browser
(tests/review_ui/test_aborted_run_js.py runs its description in Node).
"""

import pytest

from orchestrator.domain.pass_results_config import ConfigError, parse_config
from tests.orchestrator.aborted_run_data import (
    ABORT_MARK_S,
    DEFAULT_TEXT,
    man_job,
    manobrabilidade_config_text,
    suspensao_config_text,
)
from tests.orchestrator.test_render_inputs import edit_review
from tests.orchestrator.test_results_configurator_check import check

# Each row: the text typed, and why the row exists.
TEXTS_KEPT_AS_TYPED = [
    # Lowercase with an accent: Bebas Neue draws it in capitals anyway, but
    # the text itself must not be changed by anyone on the way.
    pytest.param("Não concluiu", id="lowercase-with-accent"),
    # Another wording an organiser might prefer.
    pytest.param("ABANDONOU", id="another-word"),
    # Exactly 60 characters: the longest allowed.
    pytest.param("A" * 60, id="sixty-characters"),
]


@pytest.mark.parametrize("typed", TEXTS_KEPT_AS_TYPED)
def test_the_configured_text_is_used_verbatim(typed):
    # Arrange: Manobrabilidade with this abort text.
    text = manobrabilidade_config_text(abort_text=typed)

    # Act: read the configuration, as a save does.
    config = parse_config(text)

    # Assert: the prova keeps the text exactly as typed.
    assert config.provas["MAN"].abort_text == typed, "the abort text must not be re-cased"


def test_without_the_key_the_text_is_nao_concluiu():
    # Arrange: Suspensão as on main, no abort text anywhere.
    text = suspensao_config_text()

    # Act: read the configuration.
    config = parse_config(text)

    # Assert: every prova gets the default.
    assert config.provas["ST1"].abort_text == DEFAULT_TEXT, "the default is 'NÃO CONCLUIU'"


def test_spaces_around_the_text_are_dropped():
    # Arrange: a text typed with a space before and after.
    text = manobrabilidade_config_text(abort_text="  Não concluiu  ")

    # Act: read the configuration.
    config = parse_config(text)

    # Assert: like every other text of the configuration, trimmed (but not re-cased).
    assert config.provas["MAN"].abort_text == "Não concluiu", "only the outer spaces go"


# Each row: the value typed, the problem code expected, and why the row exists.
BAD_TEXTS = [
    # Emptied in the form: nothing to draw on the clip.
    pytest.param("", "empty_text", id="empty"),
    # Only spaces is empty too.
    pytest.param("   ", "empty_text", id="only-spaces"),
    # Longer than a pill can hold.
    pytest.param("A" * 61, "too_long", id="sixty-one-characters"),
    # Not text (a JSON value of the wrong type pasted in "Avançado").
    pytest.param(True, "wrong_type", id="not-text"),
]


@pytest.mark.parametrize(("value", "problem"), BAD_TEXTS)
def test_a_bad_text_is_refused_at_its_place(value, problem):
    # Arrange: Manobrabilidade with this abort text.
    text = manobrabilidade_config_text(abort_text=value)

    # Act: try to read it, as a save does.
    with pytest.raises(ConfigError) as caught:
        parse_config(text)

    # Assert: refused, pointing at the key, with the code the page words in pt-BR.
    details = caught.value.details()
    assert details["path"] == "provas.MAN.abort_text", "the error must point at the key"
    assert details["problem"] == problem, f"the problem code must be {problem}"


def test_the_configured_text_reaches_the_job_and_its_render(harness):
    # Arrange: Manobrabilidade saying "Não concluiu" in its own words.
    job_id = man_job(harness, config_text=manobrabilidade_config_text(abort_text="Abandonou"))

    # Act: the reviewer marks car 26's run as abandoned.
    edit_review(harness, job_id, run_aborted=True, abort_mark_s=ABORT_MARK_S)

    # Assert: the job and what a render draws carry the prova's text.
    abort = harness.job(job_id)["pass_abort"]
    assert abort["text"] == "Abandonou", "the job page shows the prova's text"
    assert abort["render"]["text"] == "Abandonou", "and the clip draws it, as typed"


# --- The Settings form's check (LIVESTACK-77) ---


def test_the_forms_check_accepts_a_text_and_refuses_an_empty_one(harness):
    # Arrange: two versions of the form's JSON: with a text, and emptied.
    with_text = manobrabilidade_config_text(abort_text="Não concluiu")
    emptied = manobrabilidade_config_text(abort_text="")

    # Act: the form checks each, as it does 400 ms after the typing pauses.
    good, bad = check(harness, with_text), check(harness, emptied)

    # Assert: the first is valid; the second names the field and the problem.
    assert good == {"valid": True, "problems": []}, "a text is a valid abort_text"
    assert bad["valid"] is False, "an empty text would draw nothing"
    problem = bad["problems"][0]
    assert problem["path"] == "provas.MAN.abort_text", "shown beside the form's field"
    assert problem["problem"] == "empty_text", "with the sentence the page has for it"


def test_a_text_saved_from_the_form_comes_back_unchanged(harness):
    # Arrange: the form wrote the abort text into the JSON box.
    typed = manobrabilidade_config_text(abort_text="Não concluiu")

    # Act: "Salvar", then the Settings page loads the configuration again.
    saved = harness.client.put(
        "/admin/pass-results/config", json={"config_text": typed}, auth=harness.admin_auth
    )
    loaded = harness.client.get("/admin/pass-results", auth=harness.admin_auth)

    # Assert: stored as typed, byte for byte, so the form reads the same text back.
    assert saved.status_code == 200, saved.text
    assert loaded.json()["config_text"] == typed, "the configuration is stored as typed"
