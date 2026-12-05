"""Overrides: an element's fields that take another value while a condition holds.

    {"type": "box", "padding": {"left": "8px", "right": "20px"},
     "overrides": [{"when": {"field": "team.number", "is": "absent"},
                    "set": {"padding": {"left": "20px", "right": "20px"}}}]}

The overrides whose condition holds are applied in the order written (a
later one wins), and the element is checked again as a whole, so an
override can never produce an element the model would refuse. What an
element *is* cannot be overridden: its id, type, children, timing and
z-order stay as written.
"""

from pydantic import ValidationError

from shared.layout_engine.conditions import condition_holds
from shared.layout_engine.errors import LayoutDocumentError

FIELDS_NEVER_OVERRIDDEN = ("id", "type", "overrides", "children", "runs", "windows", "z")


def element_with_changes(element, changes: dict):
    """A copy of the element with `changes` put over its fields, checked by the model."""
    as_written = element.model_dump(by_alias=True, exclude_unset=True, exclude={"overrides"})
    try:
        return type(element).model_validate({**as_written, **changes})
    except ValidationError as error:
        name = element.id or element.type
        raise LayoutDocumentError(f"an override of {name!r} is not valid: {error}") from error


def apply_overrides(element, scope: dict):
    """The element as it is for this data: every override that holds applied, in order."""
    changes: dict = {}
    for override in element.overrides:
        if condition_holds(override.when, scope):
            changes.update(override.set)
    if not changes:
        return element
    return element_with_changes(element, changes)
