"""From a text element and the data to the runs that are drawn.

The layout model says what a text *may* show (shared.layout_engine.model_text);
this module works out what it shows for one data document: bindings read
and transformed, runs whose condition fails or whose value is missing
left out, repeats unrolled per list entry, the ``between`` run put
between the visible ones.

A Run is one drawn piece: its letters (or the arrow shape), its font
file, colour and spacing. Lengths stay as written ("0.04em") because the
font size they depend on is only known once the text has been fitted
(shared.layout_engine.text_fit).
"""

from dataclasses import dataclass
from pathlib import Path

from shared.layout_engine.assets import AssetStore
from shared.layout_engine.colours import Rgba, parse_colour, with_opacity
from shared.layout_engine.conditions import condition_holds
from shared.layout_engine.data_fields import is_present, read_field, with_item
from shared.layout_engine.lengths import Length, parse_length
from shared.layout_engine.model_elements import TextElement
from shared.layout_engine.model_text import (
    ArrowRunSpec,
    ArrowShape,
    Binding,
    RepeatRunsSpec,
    TextRunSpec,
)
from shared.layout_engine.theme import Theme
from shared.layout_engine.transforms import apply_transforms


@dataclass(frozen=True)
class Run:
    """One piece of a line of text, ready to measure and draw."""

    # The letters; "" for an arrow.
    text: str
    font_path: Path
    # Its size as a fraction of the element's font size.
    size_ratio: float
    colour: Rgba
    # After every letter; "em" is of the run's own size.
    letter_spacing: Length
    # Before and after the run; "em" is of the element's font size.
    gap_before: Length
    gap_after: Length
    # Never left at the end when the text is cut to fit.
    separator: bool
    baseline_shift: Length
    stroke_width: Length | None = None
    stroke_colour: Rgba | None = None
    # Set for a run drawn as the arrow shape instead of letters.
    arrow: ArrowShape | None = None


def font_file(theme: Theme, assets: AssetStore, font_name: str) -> Path:
    """The file of a font of the theme, from the asset store."""
    return assets.path_of(theme.fonts[font_name].asset)


def in_case(text: str, case: str) -> str:
    """The text as the layout wants its letters: capitals, lowercase, Title Case, or as it is."""
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    if case == "title":
        return text.title()
    return text


def bound_text(binding: Binding, scope: dict) -> str | None:
    """The binding's value as text after its transforms; None when there is nothing to show."""
    chain = [(transform.name, transform.arguments()) for transform in binding.transforms]
    value = apply_transforms(read_field(scope, binding.bind), chain)
    return str(value) if is_present(value) else None


def text_run(
    spec: TextRunSpec, element: TextElement, scope: dict, theme: Theme, assets: AssetStore
) -> Run | None:
    """The drawn run for a text run of the layout; None when it has nothing to show."""
    text = bound_text(spec.text, scope) if isinstance(spec.text, Binding) else spec.text
    if text is None or text == "":
        return None
    colour = parse_colour(spec.color or element.color)
    stroke = spec.stroke
    return Run(
        text=in_case(text, spec.case or element.case),
        font_path=font_file(theme, assets, spec.font or element.font),
        size_ratio=spec.size_ratio,
        colour=with_opacity(colour, spec.opacity * element.opacity),
        letter_spacing=parse_length(spec.letter_spacing or element.letter_spacing),
        gap_before=parse_length(spec.gap_before),
        gap_after=parse_length(spec.gap_after),
        separator=spec.separator,
        baseline_shift=parse_length(spec.baseline_shift),
        stroke_width=parse_length(stroke.width) if stroke else None,
        stroke_colour=parse_colour(stroke.color) if stroke else None,
    )


def arrow_run(spec: ArrowRunSpec, element: TextElement, theme: Theme, assets: AssetStore) -> Run:
    """The drawn run for an arrow of the layout."""
    colour = parse_colour(spec.color or element.color)
    return Run(
        text="",
        font_path=font_file(theme, assets, element.font),
        size_ratio=1.0,
        colour=with_opacity(colour, spec.opacity * element.opacity),
        letter_spacing=parse_length(0),
        gap_before=parse_length(spec.gap_before),
        gap_after=parse_length(spec.gap_after),
        separator=spec.separator,
        baseline_shift=parse_length(0),
        arrow=spec.arrow,
    )


def single_run(
    spec, element: TextElement, scope: dict, theme: Theme, assets: AssetStore
) -> Run | None:
    """One text or arrow run of the layout as drawn; None when hidden or empty."""
    if spec.show is not None and not condition_holds(spec.show, scope):
        return None
    if isinstance(spec, ArrowRunSpec):
        return arrow_run(spec, element, theme, assets)
    return text_run(spec, element, scope, theme, assets)


def as_separator(run: Run) -> Run:
    """The run marked as a separator (a `between` run, a repeat's separator)."""
    return Run(**{**run.__dict__, "separator": True})


def repeated_runs(
    spec: RepeatRunsSpec, element: TextElement, scope: dict, theme: Theme, assets: AssetStore
) -> list[Run]:
    """The repeat's runs for every entry of its list, its separator between entries."""
    if spec.show is not None and not condition_holds(spec.show, scope):
        return []
    entries = read_field(scope, spec.each)
    runs: list[Run] = []
    for entry in entries if isinstance(entries, list) else []:
        entry_scope = with_item(scope, entry)
        entry_runs = [single_run(inner, element, entry_scope, theme, assets) for inner in spec.runs]
        entry_runs = [run for run in entry_runs if run is not None]
        if not entry_runs:
            continue
        if runs and spec.separator is not None:
            separator = single_run(spec.separator, element, entry_scope, theme, assets)
            runs += [as_separator(separator)] if separator else []
        runs += entry_runs
    return runs


def resolve_runs(element: TextElement, scope: dict, theme: Theme, assets: AssetStore) -> list[Run]:
    """Every run the text element draws for this data, in order ([] = nothing to show)."""
    groups: list[list[Run]] = []
    for spec in element.runs:
        if isinstance(spec, RepeatRunsSpec):
            group = repeated_runs(spec, element, scope, theme, assets)
        else:
            run = single_run(spec, element, scope, theme, assets)
            group = [run] if run is not None else []
        if group:
            groups.append(group)
    runs: list[Run] = []
    for position, group in enumerate(groups):
        if position and element.between is not None:
            between = single_run(element.between, element, scope, theme, assets)
            runs += [as_separator(between)] if between else []
        runs += group
    return runs


def plain_run(element: TextElement, text: str, theme: Theme, assets: AssetStore) -> Run:
    """A run of the element's own font and colour with no extras (the lone ellipsis)."""
    return Run(
        text=text,
        font_path=font_file(theme, assets, element.font),
        size_ratio=1.0,
        colour=with_opacity(parse_colour(element.color), element.opacity),
        letter_spacing=parse_length(0),
        gap_before=parse_length(0),
        gap_after=parse_length(0),
        separator=False,
        baseline_shift=parse_length(0),
    )
