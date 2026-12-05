"""Visibility conditions: when an element, a run or an override applies.

Simple questions about the data document, and nothing more (no
expressions): is a field present, absent, true, false, or equal to a
value; combined with ``all`` (every one holds) or ``any`` (at least one).

    {"field": "result.text", "is": "present"}
    {"field": "video.general", "is": "true"}
    {"field": "item.kind", "equals": "value"}
    {"all": [{"field": "passagem.show", "is": "true"},
             {"field": "passagem.number", "is": "present"}]}

"Present" means there is something to show: not null, not a blank text,
not an empty list. ``item.…`` names a field of the list entry a repeated
run is being drawn for (shared.layout_engine.text_runs).
"""

from typing import Annotated, Literal

from pydantic import Discriminator, Field, Tag, model_validator

from shared.layout_engine.data_fields import is_present, read_field
from shared.layout_engine.model_values import LayoutModel


class FieldCondition(LayoutModel):
    """One question about one field: give `is`, or `equals`, not both."""

    field: str
    state: Literal["present", "absent", "true", "false"] | None = Field(None, alias="is")
    equals: str | int | float | bool | None = None

    @model_validator(mode="after")
    def exactly_one_question(self) -> "FieldCondition":
        asked = {"state", "equals"} & self.model_fields_set
        if len(asked) != 1:
            raise ValueError(
                f'the condition on {self.field!r} needs exactly one of "is" and "equals"'
            )
        return self


class AllCondition(LayoutModel):
    """Holds when every condition in the list holds."""

    all: list["Condition"] = Field(min_length=1)


class AnyCondition(LayoutModel):
    """Holds when at least one condition in the list holds."""

    any: list["Condition"] = Field(min_length=1)


def _condition_kind(value: object) -> str:
    """Which of the three a condition is, by the key it has."""
    keys = value if isinstance(value, dict) else getattr(value, "model_fields_set", set())
    if "all" in keys:
        return "all"
    if "any" in keys:
        return "any"
    return "field"


Condition = Annotated[
    Annotated[FieldCondition, Tag("field")]
    | Annotated[AllCondition, Tag("all")]
    | Annotated[AnyCondition, Tag("any")],
    Discriminator(_condition_kind),
]
AllCondition.model_rebuild()
AnyCondition.model_rebuild()


def condition_holds(condition: FieldCondition | AllCondition | AnyCondition, scope: dict) -> bool:
    """Whether the condition holds for the data in `scope`."""
    if isinstance(condition, AllCondition):
        return all(condition_holds(part, scope) for part in condition.all)
    if isinstance(condition, AnyCondition):
        return any(condition_holds(part, scope) for part in condition.any)
    value = read_field(scope, condition.field)
    if condition.state == "present":
        return is_present(value)
    if condition.state == "absent":
        return not is_present(value)
    if condition.state == "true":
        return value is True
    if condition.state == "false":
        return value is False
    return value == condition.equals


def fields_asked(condition: FieldCondition | AllCondition | AnyCondition) -> list[str]:
    """Every field path the condition reads (for checking they are real fields)."""
    if isinstance(condition, AllCondition):
        return [path for part in condition.all for path in fields_asked(part)]
    if isinstance(condition, AnyCondition):
        return [path for part in condition.any for path in fields_asked(part)]
    return [condition.field]
