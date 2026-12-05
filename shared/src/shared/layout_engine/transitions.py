"""Fades and slides as numbers: a layer's alpha and its offset at a moment.

A window may have a transition at each edge (shared.layout_engine.model_timing):

* fade   the layer's alpha goes 0 → 1 over the duration after the window
         opens (enter), or 1 → 0 over the duration before it closes (exit);
* slide  the layer travels its distance while it arrives (it starts that
         far *behind* its place and ends on it) or while it leaves (it
         starts on its place and ends that far *beyond* it).

Progress is counted in whole microseconds, like everything about time
here, and goes linearly from 0 to 1, or eased out (fast, then slowing:
1 − (1 − p)²). ffmpeg computes the very same numbers from the frame's
time (shared.layout_engine.ffmpeg_transitions); these functions are what
a still frame uses, and what the tests compare ffmpeg's frames with.
"""

from shared.layout_engine.timing import Arrival, ClipTimes, OpenWindow


def window_edges(window: OpenWindow, clip: ClipTimes) -> tuple[int, int]:
    """The window's start and end as moments (the clip's own edges put in for None)."""
    start_us = clip.cut_in_us if window.start_us is None else window.start_us
    end_us = clip.cut_out_us if window.end_us is None else window.end_us
    return start_us, end_us


def is_open(window: OpenWindow, clip: ClipTimes, source_us: int) -> bool:
    """Whether the window is open at a moment: from its start, up to but not at its end."""
    start_us, end_us = window_edges(window, clip)
    return start_us <= source_us < end_us


def progress(since_us: int, duration_us: int) -> float:
    """How far a transition is, 0 to 1, `since_us` microseconds after it began."""
    return min(max(since_us / duration_us, 0.0), 1.0)


def eased(amount: float, easing: str) -> float:
    """Progress as the layer moves: as it is (linear), or fast then slowing (ease-out)."""
    if easing == "ease-out":
        return 1 - (1 - amount) ** 2
    return amount


def enter_progress(window: OpenWindow, clip: ClipTimes, source_us: int) -> float:
    """How far the window's arrival is at a moment (1 = arrived)."""
    start_us, _ = window_edges(window, clip)
    return progress(source_us - start_us, window.enter.duration_us)


def exit_progress(window: OpenWindow, clip: ClipTimes, source_us: int) -> float:
    """How far the window's leaving is at a moment (0 = not started, 1 = gone)."""
    _, end_us = window_edges(window, clip)
    return progress(source_us - (end_us - window.exit.duration_us), window.exit.duration_us)


def alpha_at(windows: list[OpenWindow], clip: ClipTimes, source_us: int) -> float:
    """The layer's alpha at a moment: 0 outside its windows, 1 inside, between during a fade."""
    for window in windows:
        if not is_open(window, clip, source_us):
            continue
        alpha = 1.0
        if window.enter.kind == "fade":
            alpha *= enter_progress(window, clip, source_us)
        if window.exit.kind == "fade":
            alpha *= 1 - exit_progress(window, clip, source_us)
        return alpha
    return 0.0


def slide_offset(arrival: Arrival, amount: float, arriving: bool) -> tuple[float, float]:
    """Where a sliding layer is, relative to its place, at `amount` of the slide."""
    moved = eased(amount, arrival.easing)
    # Arriving: from one whole travel behind its place to its place.
    # Leaving: from its place to one whole travel beyond it.
    factor = moved - 1 if arriving else moved
    return arrival.travel_x * factor, arrival.travel_y * factor


def offset_at(windows: list[OpenWindow], clip: ClipTimes, source_us: int) -> tuple[float, float]:
    """The layer's offset from its place at a moment, in pixels (0, 0 unless it is sliding)."""
    for window in windows:
        if not is_open(window, clip, source_us):
            continue
        x = y = 0.0
        if window.enter.kind == "slide":
            amount = enter_progress(window, clip, source_us)
            slide_x, slide_y = slide_offset(window.enter, amount, arriving=True)
            x, y = x + slide_x, y + slide_y
        if window.exit.kind == "slide":
            amount = exit_progress(window, clip, source_us)
            slide_x, slide_y = slide_offset(window.exit, amount, arriving=False)
            x, y = x + slide_x, y + slide_y
        return x, y
    return 0.0, 0.0
