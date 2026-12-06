"""Fades and slides as ffmpeg expressions of the frame's time.

The same numbers as shared.layout_engine.transitions, written for
ffmpeg: a layer's alpha (0 to 1) and its offset from its place (pixels),
each one expression evaluated on every frame. No per-frame images, and
frame-exact: progress is counted from whole microseconds.

    clip((round(T*1000000)-2000000)/500000,0,1)     a 0.5 s fade from 2 s

A layer with several windows adds one term per window; each term is
multiplied by "is this window open", so only one is ever non-zero.
"""

from shared.layout_engine.ffmpeg_time import FRAME_TIME, microseconds_since
from shared.layout_engine.timing import Arrival, ClipTimes, OpenWindow
from shared.layout_engine.transitions import window_edges


def has_fade(windows: list[OpenWindow]) -> bool:
    """Whether any window fades in or out."""
    return any("fade" in (window.enter.kind, window.exit.kind) for window in windows)


def has_slide(windows: list[OpenWindow]) -> bool:
    """Whether any window slides in or out."""
    return any("slide" in (window.enter.kind, window.exit.kind) for window in windows)


def open_expression(window: OpenWindow, clip: ClipTimes, time: str) -> str:
    """1 while the window is open, with both edges written out."""
    start_us, end_us = window_edges(window, clip)
    since_start = microseconds_since(start_us, clip, time)
    since_end = microseconds_since(end_us, clip, time)
    return f"gte({since_start},0)*lt({since_end},0)"


def progress_expression(began_us: int, duration_us: int, clip: ClipTimes, time: str) -> str:
    """How far a transition that began at a moment is, from 0 to 1."""
    return f"clip(({microseconds_since(began_us, clip, time)})/{duration_us},0,1)"


def eased_expression(amount: str, easing: str) -> str:
    """Progress as the layer moves: linear, or fast then slowing (1 − (1 − p)²)."""
    return f"(1-pow(1-{amount},2))" if easing == "ease-out" else amount


def enter_expression(window: OpenWindow, clip: ClipTimes, time: str) -> str:
    """How far the window's arrival is (1 = arrived)."""
    start_us, _ = window_edges(window, clip)
    return progress_expression(start_us, window.enter.duration_us, clip, time)


def exit_expression(window: OpenWindow, clip: ClipTimes, time: str) -> str:
    """How far the window's leaving is (1 = gone)."""
    _, end_us = window_edges(window, clip)
    began_us = end_us - window.exit.duration_us
    return progress_expression(began_us, window.exit.duration_us, clip, time)


def alpha_expression(windows: list[OpenWindow], clip: ClipTimes, time: str) -> str:
    """The layer's alpha at the frame's time: 0 outside its windows, 0..1 during a fade."""
    terms = []
    for window in windows:
        factors = [open_expression(window, clip, time)]
        if window.enter.kind == "fade":
            factors.append(enter_expression(window, clip, time))
        if window.exit.kind == "fade":
            factors.append(f"(1-{exit_expression(window, clip, time)})")
        terms.append("*".join(factors))
    return "+".join(terms)


def travel_term(arrival: Arrival, travel: float, amount: str, arriving: bool) -> str:
    """One slide's offset along one axis: from −travel to 0 arriving, from 0 to travel leaving."""
    moved = eased_expression(amount, arrival.easing)
    factor = f"({moved}-1)" if arriving else moved
    return f"{travel:.3f}*{factor}"


def offset_expression(
    windows: list[OpenWindow], clip: ClipTimes, axis: str, time: str = FRAME_TIME
) -> str:
    """The layer's offset along "x" or "y" as a signed term to add to its position.

    "" when nothing slides along that axis, else "+(…)".
    """
    terms = []
    for window in windows:
        slides = []
        for arrival, amount, arriving in (
            (window.enter, enter_expression(window, clip, time), True),
            (window.exit, exit_expression(window, clip, time), False),
        ):
            travel = arrival.travel_x if axis == "x" else arrival.travel_y
            if arrival.kind == "slide" and travel != 0.0:
                slides.append(travel_term(arrival, travel, amount, arriving))
        if slides:
            terms.append(f"{open_expression(window, clip, time)}*({'+'.join(slides)})")
    return f"+({'+'.join(terms)})" if terms else ""


def slide_reach(windows: list[OpenWindow]) -> tuple[float, float, float, float]:
    """How far the layer ever is from its place: (least x, most x, least y, most y)."""
    least_x = most_x = least_y = most_y = 0.0
    for window in windows:
        # Arriving it starts one travel behind its place; leaving it ends one travel beyond.
        reaches = []
        if window.enter.kind == "slide":
            reaches.append((-window.enter.travel_x, -window.enter.travel_y))
        if window.exit.kind == "slide":
            reaches.append((window.exit.travel_x, window.exit.travel_y))
        for reach_x, reach_y in reaches:
            least_x, most_x = min(least_x, reach_x), max(most_x, reach_x)
            least_y, most_y = min(least_y, reach_y), max(most_y, reach_y)
    return least_x, most_x, least_y, most_y
