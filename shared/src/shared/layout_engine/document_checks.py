"""Checks on a whole layout that one field's type cannot make: every reference is real.

read_layout() runs these after the model itself is valid. Each check
collects plain sentences naming the element and what is wrong; all of
them are reported together, so a layout is fixed in one go:

* ids are unique;
* only top-level elements are placed and timed;
* a placement points at the canvas, a safe area or an element that exists,
  and no two elements are placed on each other in a circle;
* fonts are fonts of the theme, and every text and clock has a font size;
* bindings and conditions name real fields of the data document
  (shared.layout_engine.data_document);
* windows and clocks refer to real moments;
* every override gives an element the model accepts;
* this engine runs the engine version the layout needs.
"""

from shared.layout_engine.errors import LayoutDocumentError
from shared.layout_engine.field_checks import field_problems
from shared.layout_engine.model_elements import ClockElement, StackFields, TextElement
from shared.layout_engine.model_timing import CLIP_END, CLIP_START
from shared.layout_engine.overrides import FIELDS_NEVER_OVERRIDDEN, element_with_changes
from shared.layout_engine.theme import Theme
from shared.layout_engine.versions import check_engine_version

CANVAS = "canvas"
POINTS = (
    "top-left", "top-center", "top-right",
    "center-left", "center", "center-right",
    "bottom-left", "bottom-center", "bottom-right",
)  # fmt: skip
CLOCK_MOMENTS = ("start", "freeze")
MARKS_PREFIX = "marks."


def name_of(element) -> str:
    """How an element is called in a message: its id, else its type."""
    return f"{element.type} {element.id!r}" if element.id else f"a {element.type} without id"


def every_element(elements: list, depth: int = 0, font_size_known: bool = False):
    """Every element of a tree: (element, how deep it is, whether a font size reaches it)."""
    for element in elements:
        knows_font_size = font_size_known or element.font_size is not None
        yield element, depth, knows_font_size
        if isinstance(element, StackFields):
            yield from every_element(element.children, depth + 1, knows_font_size)


def split_reference(reference: str) -> tuple[str, str]:
    """ "clock.bottom-right" → ("clock", "bottom-right")."""
    name, _, point = reference.rpartition(".")
    return name, point


def check_layout(layout, theme: Theme) -> None:
    """Raise LayoutDocumentError listing everything wrong with the layout's references."""
    check_engine_version(layout.engine)
    problems: list[str] = []
    if layout.theme != theme.name:
        problems.append(f"the layout uses theme {layout.theme!r}, not {theme.name!r}")
    for part in (layout, *layout.variants):
        problems += tree_problems(part.elements, set(part.safe_areas), theme)
    if problems:
        raise LayoutDocumentError("the layout is not valid: " + "; ".join(problems))


def tree_problems(elements: list, safe_areas: set[str], theme: Theme) -> list[str]:
    """Everything wrong with one tree of elements (the layout's, or a variant's)."""
    problems: list[str] = []
    listed = list(every_element(elements))
    ids = [element.id for element, _, _ in listed if element.id]
    problems += [
        f"the id {name!r} is used twice" for name in sorted(set(ids)) if ids.count(name) > 1
    ]
    clock_ids = {element.id for element, _, _ in listed if isinstance(element, ClockElement)}
    for element, depth, knows_font_size in listed:
        if depth > 0 and (element.place or element.windows or element.z):
            problems.append(
                f"{name_of(element)} is inside another element: only a top-level element has "
                "place, windows and z (put them on the element it is in)"
            )
        problems += font_problems(element, knows_font_size, theme)
        problems += field_problems(element)
        problems += moment_problems(element, clock_ids)
        problems += override_problems(element)
    problems += placement_problems(elements, safe_areas, set(ids))
    return problems


def font_problems(element, knows_font_size: bool, theme: Theme) -> list[str]:
    """Fonts that are not in the theme; a text or clock with no font size anywhere above it."""
    problems = []
    if isinstance(element, TextElement | ClockElement):
        if element.font not in theme.fonts:
            problems.append(f"{name_of(element)}: the theme has no font {element.font!r}")
        if not knows_font_size:
            problems.append(f"{name_of(element)} has no font_size (its own or an ancestor's)")
    if isinstance(element, TextElement):
        runs = [*element.runs, *([element.between] if element.between else [])]
        for run in runs:
            inner = [*getattr(run, "runs", []), getattr(run, "separator", None), run]
            for single in inner:
                font = getattr(single, "font", None)
                if font is not None and font not in theme.fonts:
                    problems.append(f"{name_of(element)}: the theme has no font {font!r}")
    return problems


def moment_names(element) -> list[tuple[str, bool]]:
    """Every time reference the element uses, and whether it may name a clock's moment.

    Its windows may ("clock.freeze"); a clock's own start and freeze may
    not: a clock runs from the clip's and the data's moments only.
    """
    names: list[tuple[str, bool]] = []
    for window in element.windows or []:
        for name in window.start.candidates() + window.end.candidates():
            names.append((name, True))
    if isinstance(element, ClockElement):
        own = element.start.candidates()
        if element.freeze is not None and element.freeze.at is not None:
            own += element.freeze.at.candidates()
        names += [(name, False) for name in own]
    return names


def moment_problems(element, clock_ids: set[str]) -> list[str]:
    """Time references that name no moment: not the clip's, not a mark, not a clock's."""
    problems = []
    for reference, may_be_a_clocks in moment_names(element):
        if reference in (CLIP_START, CLIP_END):
            continue
        if reference.startswith(MARKS_PREFIX) and len(reference) > len(MARKS_PREFIX):
            continue
        clock_id, moment = split_reference(reference)
        if may_be_a_clocks and clock_id in clock_ids and moment in CLOCK_MOMENTS:
            continue
        allowed = "clip.start, clip.end or marks.<name>"
        if may_be_a_clocks:
            allowed += ", or <clock id>.start / <clock id>.freeze"
        problems.append(f"{name_of(element)}: {reference!r} is not a moment ({allowed})")
    return problems


def override_problems(element) -> list[str]:
    """Overrides that change what cannot be changed, or give an element the model refuses."""
    problems = []
    for override in element.overrides:
        fixed = sorted(set(override.set) & set(FIELDS_NEVER_OVERRIDDEN))
        if fixed:
            problems.append(f"{name_of(element)}: an override cannot set {', '.join(fixed)}")
            continue
        try:
            element_with_changes(element, override.set)
        except LayoutDocumentError as error:
            problems.append(str(error))
    return problems


def placement_problems(elements: list, safe_areas: set[str], ids: set[str]) -> list[str]:
    """Placements that point at nothing, and elements placed on each other in a circle."""
    problems = []
    placed_on: dict[str, str] = {}
    for element in elements:
        if element.place is None:
            continue
        target, point = split_reference(element.place.to)
        if point not in POINTS or target not in {CANVAS, *safe_areas, *ids}:
            problems.append(
                f"{name_of(element)}: {element.place.to!r} is not a place (the canvas, a safe "
                f"area or an element's id, then one of: {', '.join(POINTS)})"
            )
        elif target in ids and element.id:
            placed_on[element.id] = target
    owner = owner_of_every_id(elements)
    for start in placed_on:
        seen, current = set(), start
        while current in placed_on and current not in seen:
            seen.add(current)
            current = owner.get(placed_on[current], placed_on[current])
        if current in seen:
            problems.append(f"the element {start!r} is placed on itself through other elements")
    return problems


def owner_of_every_id(elements: list) -> dict[str, str]:
    """For every id: the id of the top-level element it is (in)."""
    owner: dict[str, str] = {}
    for top in elements:
        if not top.id:
            continue
        for element, _, _ in every_element([top]):
            if element.id:
                owner[element.id] = top.id
    return owner
