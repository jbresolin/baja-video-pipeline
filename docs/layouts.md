# Layouts: how a clip's overlay is described

This is the reference for writing a layout: the file that says what a clip's
overlay draws, where, how and when. The engine that reads it is
`shared/src/shared/layout_engine/` (its README says where to start reading the
code); the decisions behind the format are in [design.md](design.md) §49.

    render video X, with cuts Y, drawing overlays with the data Z, in the layout A

* **X** and **Y** are the picture and the cut: the render's business.
* **Z** is the *data document*: what this clip says (team, result, clock, marks).
* **A** is the *layout*, with its *theme*: how that is shown. Everything about
  the look is here, none of it in code.

The first layout is today's look: `worker/src/worker/overlay_theme/ardosia-v1.layout.json`
with `ardosia.theme.json`. Read it next to this page: it uses most of what follows.

Contents: [the file](#the-file) · [theme and tokens](#theme-and-tokens) ·
[lengths](#lengths) · [placing an element](#placing-an-element) ·
[building blocks](#building-blocks) · [stacks](#stacks-rows-and-columns) ·
[text](#text) · [conditions](#conditions-when-something-shows) ·
[overrides](#overrides) · [timing](#timing-windows-and-transitions) ·
[the clock](#the-clock) · [the data document](#the-data-document) ·
[assets](#assets) · [checking a layout](#checking-a-layout) ·
[limits](#limits-worth-knowing)

## The file

A layout is one JSON object. Unknown keys are refused, so a misspelt field is
an error, not something silently ignored.

```json
{
  "name": "ardosia",
  "version": 1,
  "engine": 1,
  "data_version": 1,
  "theme": "ardosia",
  "canvas": {"width": 1920, "height": 1080},
  "safe_areas": {
    "title-safe": {"left": "96px", "right": "96px", "top": "54px", "bottom": "140px"}
  },
  "elements": [ ]
}
```

* `name` — lowercase letters, digits and dashes.
* `version` — the layout's own version. Every saved change is a new one.
* `engine` — the engine version the layout needs (today: 1). A PC whose engine
  does not run that version never gets the layout.
* `data_version` — the data document version it needs (today: 1; optional).
* `theme` — the name of the theme its tokens and fonts come from.
* `canvas` — the *design size*: the size "px" lengths are written for. The
  engine draws at the real output size by scaling everything (text is drawn at
  its real size, never a scaled bitmap). The scale is output height ÷ canvas height.
* `safe_areas` — named rectangles, each a distance from every edge of the
  frame, that elements can be placed on.
* `elements` — the top-level elements, in drawing order (the first is drawn
  first, so later ones are on top).
* `variants` (optional) — a list of `{"aspect": "9:16", "canvas": …,
  "safe_areas": …, "elements": …}`. For an output of exactly that shape the
  variant's canvas, safe areas and elements are used instead of the layout's own.

## Theme and tokens

A layout does not repeat a colour or a size: it names a *token* of its theme,
and the theme gives the value. Changing the theme changes every layout using it.

```json
{
  "name": "ardosia",
  "version": 1,
  "fonts": {
    "display": {"asset": "sha256:c924…082e", "name": "BebasNeue-Regular.ttf",
                "licence": "SIL Open Font License 1.1"}
  },
  "tokens": {"text": "#e8ecf4", "size-name": "44px", "unit-ratio": 0.7}
}
```

Anywhere a layout has a value, it may have `"token:<name>"` instead:
`"color": "token:text"`, `"font_size": "token:size-name"`,
`"size_ratio": "token:unit-ratio"`. A token's value is whatever that field
takes (a length, a colour, a number). A token the theme does not have is an error.

Fonts are named in the theme (`"display"`, `"units"`) and referred to by that
name: `"font": "display"`. The file behind a name is an [asset](#assets).

Colours are written `"#rrggbb"`, `"#rrggbbaa"` or `"rgb(20 25 48 / 0.84)"`.

## Lengths

Every position, size, padding, gap, radius and font size is a length with a unit:

* `"20px"` — design pixels (pixels of the canvas; scaled to the output).
* `"10%w"`, `"5%h"` — per cent of the parent's width / height. For a top-level
  element the parent is the canvas, or the safe area it is placed on.
* `"0.4em"` — a fraction of the element's own font size. A letter spacing of
  `"0.02em"` follows the text when it shrinks.

A plain `0` needs no unit. Anything else without a unit is refused.

`font_size` is inherited: an element without one uses its parent's, and its
"em" lengths are of that size. A box may set `font_size` only so that its
children and its own "em" lengths have one.

## Placing an element

Only top-level elements are placed. `place` puts an **anchor point of the
element** on a **reference point**, plus an offset:

```json
{"anchor": "top-left", "to": "canvas.top-left", "x": "10%w", "y": "20px"}
```

That is "10% from the left and 20 px from the top". The nine points are
`top-left`, `top-center`, `top-right`, `center-left`, `center`, `center-right`,
`bottom-left`, `bottom-center`, `bottom-right`. `to` is `<what>.<point>`, where
`<what>` is:

* `canvas` — the whole frame;
* a safe area by name — `"title-safe.bottom-left"`;
* another element by `id` (top-level or inside one) — `"clock.bottom-right"`.

More examples:

* Bottom-left of the title-safe area (the lower third):
  `{"anchor": "bottom-left", "to": "title-safe.bottom-left"}`
* "The speed under the clock, 3 px gap, right edges aligned":
  `{"anchor": "top-right", "to": "clock.bottom-right", "y": "3px"}`
* Centred on the frame: `{"anchor": "center", "to": "canvas.center"}`
* 40 px in from the bottom-right corner:
  `{"anchor": "bottom-right", "to": "canvas.bottom-right", "x": "-40px", "y": "-40px"}`

Without `place` an element sits at the canvas's top-left corner.

An element placed on the canvas or on a safe area may be as wide as that
rectangle: text in it shrinks or is cut to stay inside (see overflow). **An
element placed on another element is hidden when that element is hidden**:
the speed under the clock needs the clock.

`z` (a whole number, default 0) changes the drawing order: higher is drawn
later (on top); equal `z` keeps the order of the file.

## Building blocks

Every element has a `type` and may have:

* `id` — needed to refer to it (placement, windows of a clock) and used to
  name its layer's file. Lowercase letters, digits, dashes; not `canvas`,
  `clip`, `marks` or `item`.
* `show` — a [condition](#conditions-when-something-shows); when it fails the
  element is hidden.
* `width`, `height` — a length, or `"auto"` (as big as the content; the default).
* `min_width`, `max_width`, `min_height`, `max_height` — lengths.
* `font_size` — see lengths.
* `overrides` — see [overrides](#overrides).
* top-level only: `place`, `z`, `windows`.

**An element with nothing to show is hidden without a condition having to say
so:** a text with no runs left, an image whose data names no picture, a clock
whose start moment the clip does not have, and a box or group whose children
are all hidden. (A box written with no children at all is a plain shape and
always shows.)

### box

A background with children laid out in a [stack](#stacks-rows-and-columns).

* `background` — a colour, or a gradient
  `{"start": "#141930", "end": "#283060", "direction": "vertical"}`
  (`vertical`: top to bottom; `horizontal`: left to right). None = no fill.
* `opacity` — 0 to 1, multiplies the colours' own alpha.
* `radius` — one length, or one per corner:
  `{"top_left": "8px", "top_right": "8px", "bottom_right": "0px", "bottom_left": "0px"}`.
* `border` — `{"width": "2px", "color": "#ffffff"}`.
* `shadow` — `{"x": "0px", "y": "4px", "blur": "6px", "color": "#00000080"}`.
* `padding` — one length, or `{"top": …, "right": …, "bottom": …, "left": …}`
  (sides left out are 0).
* `direction`, `gap`, `align`, `justify`, `children` — the stack.

### group

The same stack without any drawing: for placing several things together and
giving them the same windows. Same fields as a box, minus the drawing ones.

### text

Runs of letters on a common baseline; see [text](#text).

### image

A picture from an asset or from the data.

```json
{"type": "image", "source": {"bind": "team.logo"},
 "width": "64px", "height": "64px", "fit": "contain"}
```

* `source` — `{"asset": "sha256:…"}` for a fixed picture (a sponsor's mark), or
  `{"bind": "event.logo"}` / `{"bind": "team.logo"}` for one named by the data.
  When the data names none, the image is hidden.
* `width`, `height` — required: the box the picture is fitted into.
* `fit` — `contain` (the whole picture inside the box, centred; the default)
  or `cover` (the box filled, what does not fit cut away).
* `opacity` — 0 to 1.

### clock

The only element that changes every frame; see [the clock](#the-clock).

## Stacks: rows and columns

A box or group lays its children one after the other.

* `direction` — `row` (left to right; the default) or `column` (top to bottom).
* `gap` — the space between two children.
* `padding` — the space between the box's edges and its children.
* `align` — where each child sits *across* the stack: `start` (the default),
  `center`, `end`, or `baseline` (in a row: texts and clocks share one baseline).
* `justify` — where the children sit *along* the stack when it is larger than
  they need (a fixed or minimum size): `start` (the default), `center`, `end`.

**A hidden child takes no room and no gap**: the stack closes up. That is how
the role pill sits right under the name pill whether or not other parts exist.

A line of text is centred the way a browser centres it: by its font's line
(ascent plus descent), the baseline then snapped to a whole pixel.

When a row is wider than the room it has (its `max_width`, or the area it is
placed on), the children that can give way — texts with an overflow rule, and
stacks — are fitted into what the others leave.

## Text

```json
{
  "type": "text",
  "font": "display",
  "font_size": "22px",
  "color": "token:text",
  "letter_spacing": "0.06em",
  "case": "upper",
  "overflow": {"mode": "shrink"},
  "between": {"text": "·", "color": "token:text-muted", "letter_spacing": "0px",
              "gap_before": "12px", "gap_after": "12px"},
  "runs": [
    {"text": {"bind": "prova.name"}},
    {"text": {"bind": "passagem.number",
              "transforms": [{"name": "prefix", "text": "PASSAGEM "}]},
     "show": {"field": "passagem.show", "is": "true"}},
    {"text": {"bind": "team.school_short"}, "color": "token:text-muted",
     "letter_spacing": "0px"}
  ]
}
```

That is the role line: "ENDURO · PASSAGEM 3 · UFMG", each part only when it
exists, a muted "·" between the parts that do.

Element fields: `font` (a font of the theme), `color`, `opacity`,
`letter_spacing`, `case` (`as-is`, `upper`, `lower`, `title`), `runs`,
`between`, `overflow`. The text's size is its `font_size`.

### Runs

A text is a list of runs, drawn one after the other. A run is one of:

* **letters** — `{"text": "ao vivo"}` (a literal) or `{"text": {"bind": "team.name"}}`
  (a value of the data, see bindings). A run whose value is missing or blank
  is left out.
* **an arrow** — `{"arrow": {}}`: a "→" drawn as a shape, for fonts without
  that glyph (Bebas Neue has none). Its proportions can be set, as fractions
  of the font size: `{"arrow": {"length_em": 0.6, "shaft_em": 0.1,
  "head_length_em": 0.26, "head_height_em": 0.36}}`.
* **a repeat** — runs drawn once per entry of a list in the data:

  ```json
  {"each": "result.parts",
   "separator": {"text": ", "},
   "runs": [
     {"show": {"field": "item.kind", "equals": "text"},
      "text": {"bind": "item.text"}, "case": "upper"}
   ]}
  ```

  Inside, `item.…` names the entry's fields. `separator` (optional) is drawn
  between two entries.

Every run may have: `color`, `opacity`, `gap_before`, `gap_after` (space
around it), `show`, and `separator: true` (never left at the end when the
text is cut; the `between` run, a repeat's separator and arrows already are).
A run of letters may also have:

* `font` — another font of the theme (a unit in the units' font);
* `size_ratio` — its size as a fraction of the text's (0.75 for a unit);
* `letter_spacing`, `case` — its own instead of the text's;
* `baseline_shift` — raised above the baseline by this much (a superscript:
  `"0.5em"`, of the run's own size); negative lowers it;
* `stroke` — an outline: `{"width": "2px", "color": "#000000"}`.

`between` is a run drawn between every two *visible* entries of `runs` (a
repeat counts as one entry).

### Bindings and transforms

A binding is a path into the data plus named transforms, applied in order:

```json
{"bind": "team.name", "transforms": ["upper"]}
{"bind": "speed.value", "transforms": [{"name": "number", "decimals": 1, "separator": ","},
                                         {"name": "suffix", "text": " km/h"}]}
```

There are no expressions and no templates with logic: only these.

* `upper`, `lower` — capitals / lowercase.
* `number` (`decimals`, `separator`) — 37.18 → "37,2" (rounded half up).
* `plural` (`one`, `other`) — 1 → "1 cone", 4 → "4 cones".
* `join` (`separator`) — a list → "a, b".
* `default` (`text`) — the text, when the value is missing.
* `prefix` (`text`), `suffix` (`text`) — fixed words before / after.

A missing value stays missing through every transform except `default`, so
"PASSAGEM " is never drawn alone.

### Overflow: when the text does not fit

`overflow` says what happens when the text is wider than its room (its own
`max_width`, its box's, or the area the box is placed on):

* `{"mode": "shrink"}` — the font is tried at 100, 95, 90, 85, 80 and 75 % until
  the text fits; at the last step it is cut with "…". Other steps:
  `{"mode": "shrink", "steps": [1.0, 0.9, 0.8]}`.
* `{"mode": "ellipsis"}` — cut with "…" at full size.
* `{"mode": "wrap", "max_lines": 2}` — broken at spaces into at most that many
  lines; the last is cut if it must be.
* `{"mode": "none"}` — left as it is (the default).

A cut removes letters from the end and never ends on a separator or an arrow.
`"ellipsis": "..."` changes the mark.

## Conditions: when something shows

`show` (on an element or a run) and `when` (on an override) ask simple
questions about the data:

```json
{"field": "result.text", "is": "present"}
{"field": "video.general", "is": "true"}
{"field": "item.kind", "equals": "value"}
{"all": [{"field": "passagem.show", "is": "true"},
         {"field": "passagem.number", "is": "present"}]}
{"any": [{"field": "team.logo", "is": "present"},
         {"field": "event.logo", "is": "present"}]}
```

* `is` — `present` (not null, not blank, not an empty list), `absent`, `true`,
  `false` (booleans exactly).
* `equals` — equal to a text, a number or a boolean.
* `all` / `any` — every one / at least one of a list of conditions; they nest.

## Overrides

Fields that take another value while a condition holds:

```json
{
  "type": "box",
  "padding": {"left": "8px", "right": "20px"},
  "overrides": [
    {"when": {"field": "team.number", "is": "absent"},
     "set": {"padding": {"left": "20px", "right": "20px"}}}
  ]
}
```

The overrides that hold are applied in the order written (a later one wins),
and the element is checked again as a whole. `id`, `type`, `children`, `runs`,
`windows`, `z` and `overrides` cannot be overridden.

## Timing: windows and transitions

A top-level element is on for one or more **windows**; outside them it is not
drawn. Without `windows` it is on for the whole clip.

```json
"windows": [
  {"start": "marks.largada"},
  {"start": {"at": "clip.end", "offset": -5}},
  {"start": "clip.start", "end": {"at": "clip.start", "offset": 8}}
]
```

A window runs from `start` (default: the clip's start) to `end` (default: the
clip's end). Each is a **moment**: a name, or `{"at": <name>, "offset": <seconds>}`.

* `clip.start`, `clip.end` — the clip's first frame and its end.
* `marks.<name>` — a named moment of the data document: `marks.largada`,
  `marks.speed`, `marks.result`, `marks.abort`, or any other name the data carries.
* `<clock id>.start`, `<clock id>.freeze` — when the clock element with that id
  starts, and when it reaches its stop.

`"at"` may be a list, meaning **the first of these that exists**:

```json
{"start": {"at": ["clock-digits.freeze", "marks.result", "clip.start"]}}
```

The result line appears when the clock stops; without a clock, at its mark;
without a mark, it is on from the start. **A window whose moment the clip does
not have never opens.**

"The last 5 s" is `{"start": {"at": "clip.end", "offset": -5}}`. "Out after
8 s and back for the last 5" is two windows:
`[{"end": {"at": "clip.start", "offset": 8}}, {"start": {"at": "clip.end", "offset": -5}}]`.

A window is open from its start (the frame at the start shows the element) up
to its end (the frame at the end no longer does). Times are compared in whole
microseconds, so this is exact to the frame.

### Transitions

Each edge of a window may have one:

```json
{"start": "marks.largada",
 "enter": {"type": "fade", "duration": 0.3},
 "exit": {"type": "slide", "duration": 0.4, "direction": "down",
          "distance": "60px", "easing": "ease-out"}}
```

* `fade` — the alpha goes from 0 to 1 over `duration` seconds after the window
  opens (`enter`), or from 1 to 0 over the `duration` before it closes (`exit`).
* `slide` — the element travels `distance` in `direction` (`up`, `down`,
  `left`, `right`: the way it moves) while it arrives, ending on its place; or
  while it leaves, starting from its place. `easing`: `linear` (the default)
  or `ease-out` (fast, then slowing).

They are ffmpeg expressions of the frame's time: exact to the frame, with no
per-frame images.

### Layers

Everything that does not change is drawn once, as PNGs. Top-level elements
next to each other in drawing order that are on for the same windows, with no
transition, are merged into one picture (fewer inputs for ffmpeg, the order
kept). A picture that is on for the whole clip is frame-sized; any other is
cut to the smallest box with even edges around what it draws. Each is saved as
`<job id>.<id of its first element>.png`.

## The clock

```json
{
  "type": "clock",
  "id": "clock-digits",
  "font": "display",
  "color": "token:text",
  "letter_spacing": "0.02em",
  "counts": "up",
  "start": "marks.largada",
  "freeze": {"units": {"bind": "clock.official_units"}},
  "decimals": {"bind": "clock.decimals"}
}
```

It counts in **units** of its last decimal (with 1 decimal, 66 s is 660 units),
from its `start` moment, rounded down.

* `counts` — `up` (0 at the start; the default) or `down` (from `from_units`
  at the start, to 0 or to its freeze).
* `start` — a moment (`clip.…` or `marks.…`). A clip without it has no clock.
* `freeze` — where it stops: `{"units": 660}` or `{"units": {"bind": …}}` (a
  count), or `{"at": "marks.result"}` (a moment: it stops on what it shows
  there). Without one, a clock counting up runs on.
* `from_units` — counting down: the count at the start (a number or a binding).
* `decimals` — digits after the separator (a number or a binding).
* `format` — `{"separator": ",", "minutes": "never", "whole_digits": 1}`:
  * `separator` — one character;
  * `minutes` — `never` ("75,3"), `always` ("1:15,3"), or `past-60s` (seconds
    up to 59, minutes from 60 on);
  * `whole_digits` — the least digits before the separator (2: "09,9").
* `sized_for_units` — the count the box is sized for. Left out, it is the
  freeze count (up) or the starting count (down).

The box is sized **once**, for its widest count: every digit takes the width of
a "0" plus the letter spacing, so the clock never changes width while it runs.
The digits are written by ffmpeg, right-aligned (so "9,9" becomes "10,0"
without anything shifting), ending before the last digit's spacing. A unit
after the digits is a text element beside the clock in the same row.

Before its start the clock shows what it shows at the start; give its box a
window from the same moment if it should not be there before.

## The data document

What the layout binds to. Built by whoever asks for the render (today the
worker, from the process task: `worker/overlay_data.py`). Version 1:

```json
{
  "version": 1,
  "event": {"name": "…", "logo": "sha256:…"},
  "video": {"general": false, "title": null, "second_line": null, "lower_third": true},
  "team": {"number": 26, "name": "Saci Baja", "school_short": "UNIFEI", "logo": null},
  "prova": {"code": null, "name": "Manobrabilidade"},
  "passagem": {"number": 2, "show": true},
  "result": {
    "text": "66 s · 4 cones → 86 s",
    "parts": [
      {"kind": "value", "number": "66", "unit": "s"},
      {"kind": "separator"},
      {"kind": "text", "text": "4 cones"},
      {"kind": "arrow"},
      {"kind": "value", "number": "86", "unit": "s"}
    ]
  },
  "clock": {"official_units": 660, "decimals": 1, "unit": "s"},
  "speed": {"text": "37,2", "unit": "km/h"},
  "abort": null,
  "marks": {"largada": 12.345, "speed": 20.5}
}
```

* Every part is optional; a missing part reads as absent.
* **Formatting is the layout's**: the document carries "Saci Baja" and "s"; the
  layout decides capitals, "PASSAGEM 2", the separators.
* `marks` are named moments in **seconds of the source video** (like the cuts).
  The names are free: a layout may use any name the data carries.
* `event.logo` and `team.logo` name image assets; shown only when present.
* `abort` (LIVESTACK-91) is set for a run that was not completed:
  `{"text": "NÃO CONCLUIU", "place": "clock"}`, with the mark `marks.abort`.
  `text` is as configured (draw it with `"case": "as-is"`); `place` is
  `clock` when the clip has a clock (which then stops at the mark) or
  `result_line`. Such a run never has `result`. The first layout ends the
  clock box's window at `{"at": ["marks.abort", "clip.end"]}` and has two
  boxes from `marks.abort`, one in the clock's place and style, one in the
  result line's, each shown by an `equals` on `abort.place`.
* The document is versioned and **new fields are additive**: a field this
  engine does not know is ignored.

A layout naming a field the document does not have (`team.nmae`) is refused
when it is read.

## Assets

Fonts and images are **assets**: files named by the SHA-256 of their bytes,
`"sha256:<64 hex digits>"`. The same reference is the same file on every PC,
and a changed file is a different asset. Until assets are served by the VPS
(LIVESTACK-81) they are read from the worker's theme folder,
`worker/src/worker/overlay_theme/`, each font with its licence beside it. To
get a file's reference:

    uv run python -c "from pathlib import Path; from shared.layout_engine.assets import asset_reference; print(asset_reference(Path('logo.png')))"

## Checking a layout

Reading a layout checks all of it and reports every problem at once:

    uv run python - <<'EOF'
    import json
    from pathlib import Path
    from shared.layout_engine.model_document import read_layout, read_theme

    folder = Path("worker/src/worker/overlay_theme")
    theme = read_theme(json.loads((folder / "ardosia.theme.json").read_text(encoding="utf-8")))
    read_layout(json.loads((folder / "ardosia-v1.layout.json").read_text(encoding="utf-8")), theme)
    print("valid")
    EOF

What is checked: unknown keys; every length and colour; ids unique; placements
point at something real and not at each other in a circle; fonts are in the
theme; every text and clock has a font size; bindings and conditions name real
fields of the data document; windows and clocks name real moments; overrides
give a valid element; the engine version is one this code runs.

To see a layout drawn, `tests/worker/overlay_golden.py` has `frame_at()`: the
frame at a moment, as a Pillow image.

## Limits worth knowing

* Only top-level elements have `place`, `windows` and `z`. Something that
  appears at its own time is its own top-level element, placed on a safe area
  or on another element (as the result line is).
* A child with a different window than its parent is not possible: split it out.
* A slide moves in steps of 2 pixels (colour in the video is kept per 2×2 pixels).
* A fade starts from alpha 0 on the first frame of its window.
* A clock's own `start` and `freeze` moments are the clip's or the data's
  marks, not another clock's.
* The clock is the only per-frame element. Another one (a live trace, a lap
  counter) is a new engine version, not a new layout field.

## When the engine changes

The engine has a version (`shared/layout_engine/versions.py`). It goes up when
a layout could ask for something an older engine does not know: a new element,
field, transform or per-frame element. A worker declares the versions it runs
as render features (`layout_engine_1`), and a layout that needs a newer one
waits for a PC that has it.
