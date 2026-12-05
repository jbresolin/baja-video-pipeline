"""Checks that every data field a layout names is a real field of the data document.

A binding to "team.nmae", a condition on "resutl.text" or a repeat over
something that is not a list would silently draw nothing. These checks
find them when the layout is read. Inside a repeat, "item.…" is checked
against the kind of entry the list holds ("result.parts" → ResultPart).
"""

from shared.layout_engine.conditions import fields_asked
from shared.layout_engine.data_document import known_field, list_item_model
from shared.layout_engine.model_elements import ClockElement, ImageElement, TextElement
from shared.layout_engine.model_text import Binding, DataNumber, RepeatRunsSpec


def field_problems(element) -> list[str]:
    """Every data field the element names that the data document does not have."""
    name = f"{element.type} {element.id!r}" if element.id else f"a {element.type} without id"
    paths = [(path, None) for path in paths_of_conditions(element)]
    if isinstance(element, TextElement):
        runs = [*element.runs, *([element.between] if element.between else [])]
        for run in runs:
            paths += paths_of_run(run)
    if isinstance(element, ImageElement) and isinstance(element.source, Binding):
        paths.append((element.source.bind, None))
    if isinstance(element, ClockElement):
        freeze_units = element.freeze.units if element.freeze else None
        numbers = (element.decimals, element.from_units, element.sized_for_units, freeze_units)
        paths += [(number.bind, None) for number in numbers if isinstance(number, DataNumber)]
    problems = []
    for path, item_model in paths:
        if path == NOT_A_LIST:
            problems.append(f"{name}: a repeat's `each` must name a list of the data document")
        elif not known_field(path, item_model):
            problems.append(f"{name}: the data document has no field {path!r}")
    return problems


NOT_A_LIST = "(not a list)"


def paths_of_conditions(element) -> list[str]:
    """The fields read by the element's `show` and by its overrides' `when`."""
    paths: list[str] = []
    if element.show is not None:
        paths += fields_asked(element.show)
    for override in element.overrides:
        paths += fields_asked(override.when)
    return paths


def paths_of_run(run, item_model=None) -> list[tuple[str, object]]:
    """The fields one run reads, each with the entry model its "item.…" paths are checked on."""
    paths: list[tuple[str, object]] = []
    if run.show is not None:
        paths += [(path, item_model) for path in fields_asked(run.show)]
    if isinstance(run, RepeatRunsSpec):
        entry_model = list_item_model(run.each)
        if entry_model is None:
            return [*paths, (NOT_A_LIST, None)]
        inner = [*run.runs, *([run.separator] if run.separator else [])]
        for single in inner:
            paths += paths_of_run(single, entry_model)
        return paths
    text = getattr(run, "text", None)
    if isinstance(text, Binding):
        paths.append((text.bind, item_model))
    return paths
