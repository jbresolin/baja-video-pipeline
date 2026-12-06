"""The named transforms a binding may apply to its value, and nothing else.

A layout never holds an expression or a template with logic: a binding is
a path into the data plus a chain of transforms from this fixed registry,
applied in order. That keeps a layout checkable (every name and argument
is validated when the layout is read) and safe to accept from a web form.

    {"bind": "team.name", "transforms": ["upper"]}
    {"bind": "passagem.number", "transforms": [{"name": "prefix", "text": "PASSAGEM "}]}
    {"bind": "penalty.count", "transforms": [{"name": "plural", "one": "cone", "other": "cones"}]}

    upper, lower               the text in capitals / in lowercase
    number(decimals, separator)  12.345 → "12,35" (rounded half up)
    plural(one, other)         1 → "1 cone", 4 → "4 cones"
    join(separator)            ["a", "b"] → "a, b"
    default(text)              the text, when the value is missing
    prefix(text), suffix(text) the text before / after the value

A missing value stays missing through every transform except ``default``,
so "PASSAGEM " is not drawn alone when there is no number.

To add a transform: write its function here, add it to TRANSFORMS with the
arguments it needs, document it in docs/layouts.md, and bump the engine
version (an older engine does not know the name).
"""

from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal

from shared.layout_engine.data_fields import is_present
from shared.layout_engine.errors import LayoutDataError


def _upper(value: object, arguments: dict) -> str:
    return str(value).upper()


def _lower(value: object, arguments: dict) -> str:
    return str(value).lower()


def _number(value: object, arguments: dict) -> str:
    """12.345 with 2 decimals and "," → "12,35": rounded half up, as results are written."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise LayoutDataError(f"number() needs a number, got {value!r}")
    try:
        exact = Decimal(str(value))
    except ArithmeticError as not_a_number:
        raise LayoutDataError(f"number() needs a number, got {value!r}") from not_a_number
    step = Decimal(1).scaleb(-arguments["decimals"])
    rounded = exact.quantize(step, rounding=ROUND_HALF_UP)
    return f"{rounded:f}".replace(".", arguments["separator"])


def _plural(value: object, arguments: dict) -> str:
    """The count and its word: 1 → "1 cone", anything else → "4 cones"."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise LayoutDataError(f"plural() needs a whole number, got {value!r}")
    word = arguments["one"] if value == 1 else arguments["other"]
    return f"{value} {word}"


def _join(value: object, arguments: dict) -> str:
    if not isinstance(value, list):
        raise LayoutDataError(f"join() needs a list, got {value!r}")
    return arguments["separator"].join(str(entry) for entry in value)


def _prefix(value: object, arguments: dict) -> str:
    return f"{arguments['text']}{value}"


def _suffix(value: object, arguments: dict) -> str:
    return f"{value}{arguments['text']}"


DEFAULT = "default"
# Each transform: its function and the arguments it must be given.
TRANSFORMS: dict[str, tuple[Callable[[object, dict], str] | None, tuple[str, ...]]] = {
    "upper": (_upper, ()),
    "lower": (_lower, ()),
    "number": (_number, ("decimals", "separator")),
    "plural": (_plural, ("one", "other")),
    "join": (_join, ("separator",)),
    # Handled in apply_transforms: the only one that acts on a missing value.
    DEFAULT: (None, ("text",)),
    "prefix": (_prefix, ("text",)),
    "suffix": (_suffix, ("text",)),
}


def apply_transforms(value: object, chain: list[tuple[str, dict]]) -> object:
    """`value` after each (name, arguments) of the chain, in order.

    A missing value passes through untouched until a ``default`` replaces it.
    """
    for name, arguments in chain:
        if name == DEFAULT:
            if not is_present(value):
                value = arguments["text"]
            continue
        if not is_present(value):
            continue
        function, _ = TRANSFORMS[name]
        value = function(value, arguments)
    return value
