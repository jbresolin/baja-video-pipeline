"""Visibility conditions and the named transforms of a binding.

What this module is for: a layout holds no expressions. What it may ask
of the data is a short list of questions (shared.layout_engine.conditions:
present, absent, true, false, equal to a value, combined with all/any),
and what it may do to a bound value is a fixed registry of named
transforms (shared.layout_engine.transforms).

What these tests prove: each question answers as documented, including
for missing fields and blank texts; each transform gives the documented
text; a missing value stays missing unless `default` replaces it; a
value of the wrong kind is refused.

What they do not cover: where conditions and bindings are used (hiding
elements and runs: test_stacks_and_placement.py, test_text_runs.py).
"""

import pytest
from pydantic import TypeAdapter

from shared.layout_engine.conditions import Condition, condition_holds
from shared.layout_engine.errors import LayoutDataError
from shared.layout_engine.transforms import apply_transforms

# What a clip of car 42 says; the passagem's number is not shown, the
# school is blank and there is no result at all.
DATA = {
    "team": {"number": 42, "name": "Baja Serra Azul", "school_short": "   "},
    "passagem": {"number": 3, "show": False},
    "video": {"general": True},
    "result": None,
    "penalties": [],
}
CONDITION = TypeAdapter(Condition)

# Each row: a condition as a layout writes it, whether it holds for DATA, and why the row exists.
CONDITION_ROWS = [
    # A field with a value is present.
    pytest.param({"field": "team.name", "is": "present"}, True, id="present"),
    # A blank text has nothing to show: it is absent.
    pytest.param({"field": "team.school_short", "is": "present"}, False, id="blank-text-is-absent"),
    # null is absent, and so is a field under it.
    pytest.param({"field": "result.text", "is": "absent"}, True, id="missing-under-null"),
    # A path that names nothing at all is absent, not an error.
    pytest.param({"field": "team.logo", "is": "absent"}, True, id="missing-field"),
    # An empty list has nothing to show.
    pytest.param({"field": "penalties", "is": "present"}, False, id="empty-list-is-absent"),
    # true and false are about booleans exactly.
    pytest.param({"field": "video.general", "is": "true"}, True, id="true"),
    pytest.param({"field": "passagem.show", "is": "false"}, True, id="false"),
    # A number is not "true", however non-zero.
    pytest.param({"field": "team.number", "is": "true"}, False, id="a-number-is-not-true"),
    # A missing field is neither true nor false.
    pytest.param({"field": "video.live", "is": "false"}, False, id="missing-is-not-false"),
    # equals compares with a literal: a number, a text, a boolean.
    pytest.param({"field": "team.number", "equals": 42}, True, id="equals-number"),
    pytest.param({"field": "team.name", "equals": "Baja Serra Azul"}, True, id="equals-text"),
    pytest.param({"field": "team.number", "equals": 7}, False, id="not-equal"),
    # all: every part must hold.
    pytest.param(
        {
            "all": [
                {"field": "team.number", "is": "present"},
                {"field": "passagem.show", "is": "true"},
            ]
        },
        False,
        id="all-fails-on-one",
    ),
    # any: one part is enough.
    pytest.param(
        {
            "any": [
                {"field": "team.number", "is": "absent"},
                {"field": "video.general", "is": "true"},
            ]
        },
        True,
        id="any-holds-on-one",
    ),
    # They nest.
    pytest.param(
        {
            "all": [
                {"field": "team.name", "is": "present"},
                {
                    "any": [
                        {"field": "result", "is": "present"},
                        {"field": "team.number", "equals": 42},
                    ]
                },
            ]
        },
        True,
        id="nested",
    ),
]


@pytest.mark.parametrize(("written", "expected"), CONDITION_ROWS)
def test_each_condition_answers_as_documented(written, expected):
    # Arrange: the condition read as a layout would have it (in the parametrize row).
    condition = CONDITION.validate_python(written)

    # Act: ask it about DATA.
    holds = condition_holds(condition, DATA)

    # Assert: the documented answer.
    assert holds is expected, f"{written} must be {expected} for the sample data"


def test_inside_a_repeat_item_names_the_entry_being_drawn():
    # Arrange: the scope a repeated run sees: the data plus one list entry as "item".
    scope = {**DATA, "item": {"kind": "value", "unit": "s"}}
    condition = CONDITION.validate_python({"field": "item.kind", "equals": "value"})

    # Act: ask whether this entry is a value.
    holds = condition_holds(condition, scope)

    # Assert: the entry's own field was read.
    assert holds, "item.kind reads the kind of the entry being drawn"


# Each row: a value, a transform chain, the text it gives, and why the row exists.
TRANSFORM_ROWS = [
    # Capitals, accents included (Bebas Neue has no lowercase).
    pytest.param("Suspensão", [("upper", {})], "SUSPENSÃO", id="upper"),
    # And the way back.
    pytest.param("KM/H", [("lower", {})], "km/h", id="lower"),
    # A measured value written the Brazilian way, rounded half up.
    pytest.param(
        37.18, [("number", {"decimals": 1, "separator": ","})], "37,2", id="number-half-up"
    ),
    # Exactly half goes up (a float alone would give 0,12).
    pytest.param(
        0.125, [("number", {"decimals": 2, "separator": ","})], "0,13", id="number-exact-half"
    ),
    # Zero decimals leaves no separator.
    pytest.param(66, [("number", {"decimals": 0, "separator": ","})], "66", id="number-whole"),
    # One cone, several cones.
    pytest.param(1, [("plural", {"one": "cone", "other": "cones"})], "1 cone", id="plural-one"),
    pytest.param(4, [("plural", {"one": "cone", "other": "cones"})], "4 cones", id="plural-other"),
    # None of something is plural too.
    pytest.param(0, [("plural", {"one": "cone", "other": "cones"})], "0 cones", id="plural-zero"),
    # A list as one text.
    pytest.param(
        ["4 cones", "1 saída"], [("join", {"separator": ", "})], "4 cones, 1 saída", id="join"
    ),
    # Fixed words around the value.
    pytest.param(3, [("prefix", {"text": "PASSAGEM "})], "PASSAGEM 3", id="prefix"),
    pytest.param("66", [("suffix", {"text": " s"})], "66 s", id="suffix"),
    # A chain is applied in the order written.
    pytest.param(
        "enduro",
        [("upper", {}), ("prefix", {"text": "PROVA: "})],
        "PROVA: ENDURO",
        id="chain-in-order",
    ),
    # default gives a missing value a text...
    pytest.param(None, [("default", {"text": "—"})], "—", id="default-for-missing"),
    # ...and leaves a present one alone.
    pytest.param("UFSA", [("default", {"text": "—"})], "UFSA", id="default-not-needed"),
    # A blank text counts as missing.
    pytest.param("  ", [("default", {"text": "sem nome"})], "sem nome", id="default-for-blank"),
]


@pytest.mark.parametrize(("value", "chain", "expected"), TRANSFORM_ROWS)
def test_each_transform_gives_the_documented_text(value, chain, expected):
    # Arrange: the value and the chain (in the parametrize row).

    # Act: apply the chain.
    text = apply_transforms(value, chain)

    # Assert: the documented text.
    assert text == expected, f"{value!r} through {chain} must give {expected!r}"


def test_a_missing_value_stays_missing_so_nothing_is_drawn_alone():
    # Arrange: no passagem number, and the chain that would write "PASSAGEM 3".
    chain = [("prefix", {"text": "PASSAGEM "}), ("upper", {})]

    # Act: apply it to the missing value.
    text = apply_transforms(None, chain)

    # Assert: still missing: "PASSAGEM " alone must never be drawn.
    assert text is None, "a missing value passes through every transform but default"


# Each row: a value of the wrong kind for a transform, and why it must be refused.
WRONG_KIND_ROWS = [
    # Words are not a number.
    pytest.param("rápido", ("number", {"decimals": 1, "separator": ","}), id="number-of-words"),
    # A count is a whole number, not "4" or 4.5.
    pytest.param(4.5, ("plural", {"one": "cone", "other": "cones"}), id="plural-of-a-fraction"),
    # join needs a list.
    pytest.param("4 cones", ("join", {"separator": ", "}), id="join-of-a-text"),
]


@pytest.mark.parametrize(("value", "transform"), WRONG_KIND_ROWS)
def test_a_value_of_the_wrong_kind_is_refused(value, transform):
    # Arrange: the value and the transform (in the parametrize row).

    # Act and assert: it is a data error, said plainly, not a crash or a guess.
    with pytest.raises(LayoutDataError):
        apply_transforms(value, [transform])
