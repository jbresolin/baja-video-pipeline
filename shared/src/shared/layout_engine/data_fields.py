"""Reading one field of the data document by its path ("team.name", "marks.largada").

The engine works on the data document as plain nested dictionaries (what
OverlayData.model_dump() gives). A path is the keys joined by dots. A
field that is missing anywhere along the path reads as None: the layout
decides what a missing value means (hide the element, show a default).

Inside a repeated run the scope also holds ``item``: the list entry being
drawn, so "item.kind" reads that entry's ``kind``.
"""

ITEM = "item"


def read_field(scope: dict, path: str) -> object:
    """The value at `path` in `scope`, or None when any step of it is missing."""
    value: object = scope
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def is_present(value: object) -> bool:
    """Whether there is something to show: not None, not blank text, not an empty list."""
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() != ""
    if isinstance(value, list | dict):
        return len(value) > 0
    return True


def with_item(scope: dict, item: object) -> dict:
    """The scope a repeated run is resolved in: the data, plus the list entry as ``item``."""
    return {**scope, ITEM: item}
