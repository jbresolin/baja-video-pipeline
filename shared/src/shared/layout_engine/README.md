# shared.layout_engine

Draws a clip's overlay from a **layout** (a JSON file: what is drawn, where,
how, when) and a **data document** (what the clip says: team, result, clock,
marks). Nothing about the look is in code: a new pill, a moved element or a
different timing is a change to a layout file. The format is described for
people who write layouts in [docs/layouts.md](../../../../docs/layouts.md);
the decisions behind it are in docs/design.md §49.

    render video X, with cuts Y, drawing overlays with the data Z, in the layout A

## Where to start reading

1. `engine.py` — the front door: `arrange_overlay()` (what goes where and
   when), `draw_overlay()` (the layers as pictures), `render_overlay()` (the
   layers saved as PNGs for ffmpeg).
2. `nodes.py` — the four steps every element goes through, and the tree of
   nodes they fill in: **resolve → measure → place → draw**.
3. Then whichever part you need, below.

## What lives where

Reading a layout (no Pillow needed):

* `model_document.py` — the layout file's root and `read_layout()`
* `model_elements.py` — box, group, text, image, clock; placement; overrides
* `model_text.py` — runs, bindings, transforms, overflow
* `model_timing.py` — windows, moments, transitions
* `model_values.py` — lengths, colours and ids as checked text
* `theme.py` — tokens and fonts; `conditions.py` — visibility conditions
* `transforms.py` — the registry of named transforms
* `document_checks.py`, `field_checks.py` — every reference is real
* `data_document.py`, `data_fields.py` — the data document and reading it
* `versions.py` — engine versions; `errors.py` — what can go wrong
* `lengths.py`, `colours.py` — "20px", "10%w", "#e8ecf4" as numbers

Arranging (measuring needs the fonts, so Pillow):

* `resolve.py` — which elements show for this data, with what content
* `overrides.py` — fields that change while a condition holds
* `text_runs.py`, `text_fit.py` — the runs of a text; shrink, cut, wrap
* `clock_face.py` — the clock's rule and formats
* `measure.py`, `place.py` — sizes, then positions, of a tree of nodes
* `arrange.py` — top-level placement by anchors; the `Arrangement`
* `timing.py`, `transitions.py` — moments and windows in microseconds; fades and slides
* `assets.py`, `fonts.py` — files by content hash; fonts by file and size

Drawing:

* `draw.py`, `draw_shapes.py` — pixels with Pillow
* `layers.py` — merging elements into layers, cutting them to even boxes
* `still.py` — the frame at one moment (golden images, previews)

For ffmpeg (no Pillow needed; `shared.ffmpeg` imports these):

* `rendered.py` — the saved layers handed to the render
* `ffmpeg_graph.py` — layers as filter-graph steps
* `ffmpeg_time.py`, `ffmpeg_clock.py`, `ffmpeg_transitions.py` — the
  expressions of the frame's time: windows, the clock's digits, fades and slides

`__init__.py` imports nothing, so the command-building modules stay
importable where Pillow is not installed (the orchestrator, the review UI).

## Tests

`tests/shared/layout_engine/` (each file says what it proves), and for the
first layout `tests/worker/test_first_layout_goldens.py`: every golden image,
pixel for pixel.
