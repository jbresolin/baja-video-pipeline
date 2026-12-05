"""The overlay of a clip as ffmpeg filter-graph steps: one after the other, in drawing order.

Each layer of a RenderedOverlay (shared.layout_engine.rendered) is a PNG
given to ffmpeg as an input. A layer without a transition is one step:

    [base][1:v]overlay=x=0:y=main_h-overlay_h                 on for the whole clip
    [overlay1][2:v]overlay=x=1562:y=54:enable='gte(…,0)'      on from a moment

followed by `drawtext` for each clock in it, enabled with the layer.

A layer with a fade or a slide is worked on in a small region of the
frame, so the cost stays small: the region is cut out, the layer is laid
onto a copy of it (at its sliding position, with its clocks), the copy is
mixed with the untouched region by the layer's alpha, and the result is
put back while the window is open:

    [overlay1]format=yuv420p,split[keep2][under2];
    [under2]crop=…,split[plain2][paint2];
    [paint2][3:v]overlay=x='…':y='…'[painted2];
    [plain2][painted2]blend=all_expr='A+(B-A)*(…)'[mixed2];
    [keep2][mixed2]overlay=x=…:y=…:enable='…'

The region covers every place a sliding layer passes through (inside the
frame), with even edges, as 4:2:0 video needs.

The last step has no output label, so the caller chains the pixel format
onto it.
"""

import math

from shared.layout_engine.ffmpeg_clock import clock_filters
from shared.layout_engine.ffmpeg_time import BLEND_TIME, enable_expression, quoted_option
from shared.layout_engine.ffmpeg_transitions import (
    alpha_expression,
    has_fade,
    offset_expression,
    slide_reach,
)
from shared.layout_engine.rendered import RenderedLayer, RenderedOverlay


def plain_layer_step(layer: RenderedLayer, overlay: RenderedOverlay, source: str, index: int):
    """The one step laying a layer without transitions onto `[source]` (input `index`)."""
    enable = enable_expression(layer.windows, overlay.clip)
    if layer.full_frame:
        # A frame-sized picture: its bottom on the video's bottom.
        step = f"[{source}][{index}:v]overlay=x=0:y=main_h-overlay_h"
    else:
        x, y = layer.position
        step = f"[{source}][{index}:v]overlay=x={x}:y={y}"
    if enable is not None:
        step += f":enable={quoted_option(enable)}"
    for digits in layer.clocks:
        for clock_filter in clock_filters(digits, overlay.clip, enable):
            step += f",{clock_filter}"
    return step


def transition_region(layer: RenderedLayer, overlay: RenderedOverlay):
    """The even box, inside the frame, a layer with transitions is ever drawn in."""
    x, y = layer.position
    width, height = layer.size
    least_x, most_x, least_y, most_y = slide_reach(layer.windows)
    frame_width, frame_height = overlay.frame_size
    left = max(math.floor(x + least_x) // 2 * 2, 0)
    top = max(math.floor(y + least_y) // 2 * 2, 0)
    right = min(math.ceil(x + width + most_x), frame_width)
    bottom = min(math.ceil(y + height + most_y), frame_height)
    return left, top, right - left - (right - left) % 2, bottom - top - (bottom - top) % 2


def transition_layer_steps(
    layer: RenderedLayer, overlay: RenderedOverlay, source: str, index: int
) -> list[str]:
    """The steps laying a layer that fades or slides onto `[source]` (input `index`)."""
    clip = overlay.clip
    left, top, width, height = transition_region(layer, overlay)
    x, y = layer.position
    shift_x = offset_expression(layer.windows, clip, "x")
    shift_y = offset_expression(layer.windows, clip, "y")
    # The layer's place inside the region, moving with its slide.
    paint = (
        f"[paint{index}][{index}:v]overlay="
        f"x={quoted_option(f'{x - left}{shift_x}')}:y={quoted_option(f'{y - top}{shift_y}')}"
    )
    for digits in layer.clocks:
        in_region = _moved(digits, -left, -top)
        for clock_filter in clock_filters(in_region, clip, None, shift_x, shift_y):
            paint += f",{clock_filter}"
    steps = [
        f"[{source}]format=yuv420p,split[keep{index}][under{index}]",
    ]
    enable = quoted_option(enable_expression(layer.windows, clip) or "1")
    if has_fade(layer.windows):
        alpha = alpha_expression(layer.windows, clip, BLEND_TIME)
        steps += [
            f"[under{index}]crop={width}:{height}:{left}:{top},split[plain{index}][paint{index}]",
            f"{paint}[painted{index}]",
            f"[plain{index}][painted{index}]blend=all_expr="
            f"{quoted_option(f'A+(B-A)*({alpha})')}[mixed{index}]",
            f"[keep{index}][mixed{index}]overlay=x={left}:y={top}:enable={enable}",
        ]
    else:
        steps += [
            f"[under{index}]crop={width}:{height}:{left}:{top}[paint{index}]",
            f"{paint}[painted{index}]",
            f"[keep{index}][painted{index}]overlay=x={left}:y={top}:enable={enable}",
        ]
    return steps


def _moved(digits, by_x: int, by_y: int):
    """A clock's digits with their place moved (from frame to region coordinates)."""
    fields = {**digits.__dict__}
    fields["text_right"] = digits.text_right + by_x
    fields["baseline"] = digits.baseline + by_y
    return type(digits)(**fields)


def overlay_inputs(overlay: RenderedOverlay) -> list[str]:
    """The ffmpeg input arguments of the overlay's pictures, in layer order."""
    arguments: list[str] = []
    for layer in overlay.layers:
        arguments += ["-i", str(layer.png)]
    return arguments


def overlay_filter_steps(overlay: RenderedOverlay, *, source: str, first_input: int) -> list[str]:
    """The filter_complex entries laying every layer onto `[source]`, in drawing order.

    `first_input` is the input index of the first layer's PNG; the others
    follow it. The last entry has no output label.
    """
    steps: list[str] = []
    for position, layer in enumerate(overlay.layers):
        index = first_input + position
        animated = any(window.has_transition() for window in layer.windows)
        if animated:
            layer_steps = transition_layer_steps(layer, overlay, source, index)
        else:
            layer_steps = [plain_layer_step(layer, overlay, source, index)]
        is_last = position == len(overlay.layers) - 1
        if not is_last:
            source = f"overlay{position + 1}"
            layer_steps[-1] += f"[{source}]"
        steps += layer_steps
    return steps
