"""Checking when the result line appears, in a prova's `result` block (LIVESTACK-75).

What this module is for: a prova without a clock showed its result for
the whole clip, which on a Suspensão clip tells the audience the outcome
before the car reaches the obstacle. Its `result` block may now say when
the result appears:

    "result": {..., "from_mark": true}          # from the "Resultado" mark
    "result": {..., "seconds_before_end": 3}    # for the last 3 s of the clip

Neither key: the whole clip, exactly as before. Both keys: refused. Either
key in a prova that has a `clock` block: refused, because with a clock the
result already appears when the clock stops. It works for a number result
(Manobrabilidade's time) and for a verdict (Suspensão's "Passou").

What these tests prove: a table of good and bad combinations, each row
saying why it is there; a good one is read into the result's `start`, a
bad one is refused with the place of the bad key and a problem code the
Settings page writes in pt-BR.

What they do not cover: where the result then starts in a clip
(test_result_from_time_job.py), and the pt-BR sentences
(tests/review_ui/test_result_from_time_page.py).
"""

import copy
import json

import pytest

from orchestrator.domain.pass_results_config import ConfigError, parse_config
from tests.orchestrator.pass_results_data import MANOBRABILIDADE_CONFIG
from tests.orchestrator.suspensao_data import SUSPENSAO_CONFIG


def st1_with(**result_keys) -> str:
    """Suspensão 1 (a verdict result, no clock) with these keys in its result block."""
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    config["provas"]["ST1"]["result"].update(result_keys)
    return json.dumps(config, ensure_ascii=False)


def manobrabilidade_with(*, keep_clock: bool, **result_keys) -> str:
    """Manobrabilidade (a time result) with these keys in its result block.

    `keep_clock=False` takes its `clock` block out, as a prova without a
    stopwatch on screen would be configured.
    """
    config = copy.deepcopy(MANOBRABILIDADE_CONFIG)
    prova = config["provas"]["MAN"]
    prova["result"].update(result_keys)
    if not keep_clock:
        del prova["clock"]
    return json.dumps(config, ensure_ascii=False)


# Each row: the configuration, the prova, the N and the mark mode it must
# mean, and why the row exists.
GOOD_COMBINATIONS = [
    # The brief's "Suspensão with a mark": a verdict shown from the mark.
    pytest.param(st1_with(from_mark=True), "ST1", None, True, id="verdict-from-the-mark"),
    # The brief's "the last 3 s": a verdict shown 3 s before the end.
    pytest.param(st1_with(seconds_before_end=3), "ST1", 3.0, False, id="verdict-last-3-s"),
    # Decimals are allowed, as for the speed: two and a half seconds.
    pytest.param(st1_with(seconds_before_end=2.5), "ST1", 2.5, False, id="decimal-seconds"),
    # Neither key: the whole clip, exactly as on main.
    pytest.param(st1_with(), "ST1", None, False, id="neither-the-whole-clip"),
    # `from_mark: false` says "not from a mark": the whole clip too.
    pytest.param(st1_with(from_mark=False), "ST1", None, False, id="from-mark-false"),
    # A time result without a clock may use it too, not only a verdict.
    pytest.param(
        manobrabilidade_with(keep_clock=False, seconds_before_end=3),
        "MAN", 3.0, False, id="time-result-last-3-s",
    ),
    # A time result without a clock, from the mark.
    pytest.param(
        manobrabilidade_with(keep_clock=False, from_mark=True),
        "MAN", None, True, id="time-result-from-the-mark",
    ),
    # A prova with a clock and no key keeps its result at the clock's stop.
    pytest.param(
        manobrabilidade_with(keep_clock=True), "MAN", None, False, id="clock-without-the-keys",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("text", "prova_id", "seconds", "from_mark"), GOOD_COMBINATIONS)
def test_a_good_combination_is_read_into_the_results_start(text, prova_id, seconds, from_mark):
    # Arrange: the configuration as the admin typed it (in the table above).

    # Act: check and read it, as a save does.
    result = parse_config(text).provas[prova_id].result

    # Assert: the start says the mode the row expects, and the line is unchanged.
    assert result.start.seconds_before_end == seconds, "N must be read as typed, else None"
    assert result.start.from_mark is from_mark, "the mark mode must be read as typed"


# Each row: the configuration, where the error must point, the problem code,
# its details for the page, and why the row exists.
BAD_COMBINATIONS = [
    # Both keys: a result has one start, so the admin must choose.
    pytest.param(
        st1_with(from_mark=True, seconds_before_end=3),
        "provas.ST1.result.from_mark", "not_both",
        {"refused_key": "from_mark", "other_key": "seconds_before_end"}, id="both-keys",
    ),
    # Both keys even when from_mark is false: the key is refused by being there.
    pytest.param(
        st1_with(from_mark=False, seconds_before_end=3),
        "provas.ST1.result.from_mark", "not_both", {"refused_key": "from_mark"},
        id="both-keys-from-mark-false",
    ),
    # With a clock the result appears when it stops: N would contradict it.
    pytest.param(
        manobrabilidade_with(keep_clock=True, seconds_before_end=3),
        "provas.MAN.result.seconds_before_end", "not_with_clock",
        {"refused_key": "seconds_before_end"}, id="seconds-with-a-clock",
    ),
    # The same for the mark mode.
    pytest.param(
        manobrabilidade_with(keep_clock=True, from_mark=True),
        "provas.MAN.result.from_mark", "not_with_clock", {"refused_key": "from_mark"},
        id="mark-with-a-clock",
    ),
    # Even `from_mark: false` next to a clock: it would say something the line will not do.
    pytest.param(
        manobrabilidade_with(keep_clock=True, from_mark=False),
        "provas.MAN.result.from_mark", "not_with_clock", {"refused_key": "from_mark"},
        id="mark-false-with-a-clock",
    ),
    # 0 seconds before the end would never show the result: the speed's limits.
    pytest.param(
        st1_with(seconds_before_end=0),
        "provas.ST1.result.seconds_before_end", "more_than_and_at_most",
        {"more_than": 0, "maximum": 30}, id="zero-seconds",
    ),
    # More than 30 seconds is more likely a typo than a wish.
    pytest.param(
        st1_with(seconds_before_end=31),
        "provas.ST1.result.seconds_before_end", "more_than_and_at_most",
        {"more_than": 0, "maximum": 30}, id="over-30-seconds",
    ),
    # A number in quotes is text.
    pytest.param(
        st1_with(seconds_before_end="3"),
        "provas.ST1.result.seconds_before_end", "wrong_type", {"expected": "number"},
        id="seconds-as-text",
    ),
    # from_mark is true or false, not "sim".
    pytest.param(
        st1_with(from_mark="sim"),
        "provas.ST1.result.from_mark", "wrong_type", {"expected": "boolean"},
        id="from-mark-as-text",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("text", "path", "problem", "params"), BAD_COMBINATIONS)
def test_a_bad_combination_is_refused_with_its_place_and_problem(text, path, problem, params):
    # Arrange: the configuration as the admin typed it (in the table above).

    # Act: try to read it, as a save does.
    with pytest.raises(ConfigError) as caught:
        parse_config(text)

    # Assert: refused, pointing at the key, with the code and details the page writes.
    details = caught.value.details()
    assert details["path"] == path, f"the error must point at {path}"
    assert details["problem"] == problem, f"the problem code must be {problem}"
    for name, value in params.items():
        assert details[name] == value, f"the details must carry {name}={value!r} for the page"


def test_the_keys_belong_to_the_result_block_only():
    # Arrange: from_mark typed in the speed-less prova's top level by mistake.
    config = copy.deepcopy(SUSPENSAO_CONFIG)
    config["provas"]["ST1"]["from_mark"] = True

    # Act: try to read it.
    with pytest.raises(ConfigError) as caught:
        parse_config(json.dumps(config, ensure_ascii=False))

    # Assert: an unknown key there, so the typo is never silently ignored.
    details = caught.value.details()
    assert details["path"] == "provas.ST1.from_mark", "pointing at the misplaced key"
    assert details["problem"] == "unknown_key", "a prova entry has no such key"
