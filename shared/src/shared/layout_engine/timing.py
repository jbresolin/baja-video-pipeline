"""Moments and windows in whole microseconds: when a layer is on.

Everything is counted in whole microseconds of the *source video*, each
time rounded half up on its own (shared.pass_clock.microseconds), so the
same moment gives the same answer here, in ffmpeg's expressions
(shared.layout_engine.ffmpeg_time) and in the browser's preview. The
clip's own time starts at the cut-in: a frame at clip time t is at source
time cut-in + t.

Moments finds what a time reference of the layout means for one clip:
"clip.start", "clip.end", a mark of the data document, or a moment of a
clock element ("clock.freeze"). A reference that names nothing this clip
has gives None, and a window with such an edge is never open.

An OpenWindow is a window with its edges as numbers. An edge that is
simply the clip's start or end is None ("no test needed"), which is also
how the engine knows a layer is on for the whole clip.
"""

from dataclasses import dataclass, field

from shared.layout_engine.lengths import LengthContext, parse_length, to_pixels
from shared.layout_engine.model_timing import (
    CLIP_END,
    CLIP_START,
    TimeReference,
    Transition,
    Window,
)
from shared.pass_clock import MICROSECONDS_PER_SECOND, microseconds

MARKS_PREFIX = "marks."
# Which way a slide travels, as (x, y) steps; y grows downwards.
TRAVEL = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


@dataclass(frozen=True)
class ClipTimes:
    """The cut, in whole microseconds of the source video."""

    cut_in_us: int
    cut_out_us: int

    @classmethod
    def from_seconds(cls, cut_in_s: float, cut_out_s: float) -> "ClipTimes":
        """The cut as the task gives it, each end rounded on its own."""
        return cls(microseconds(cut_in_s), microseconds(cut_out_s))


@dataclass
class Moments:
    """Every named moment of one clip, in microseconds of the source video."""

    clip: ClipTimes
    # The data document's marks, by name ("largada").
    marks: dict[str, int] = field(default_factory=dict)
    # The clock elements' moments, by reference ("clock.freeze").
    clocks: dict[str, int] = field(default_factory=dict)

    def named(self, name: str) -> int | None:
        """The moment a reference name stands for, or None when this clip has none."""
        if name == CLIP_START:
            return self.clip.cut_in_us
        if name == CLIP_END:
            return self.clip.cut_out_us
        if name.startswith(MARKS_PREFIX):
            return self.marks.get(name[len(MARKS_PREFIX) :])
        return self.clocks.get(name)

    def find(self, reference: TimeReference) -> int | None:
        """The first of the reference's names that exists, plus its offset; None if none does."""
        for name in reference.candidates():
            moment = self.named(name)
            if moment is not None:
                return moment + round(reference.offset * MICROSECONDS_PER_SECOND)
        return None

    def is_clip_edge(self, reference: TimeReference, edge: str) -> bool:
        """Whether the reference resolves to exactly the clip's start (or end) itself."""
        for name in reference.candidates():
            if self.named(name) is not None:
                return name == edge and reference.offset == 0.0
        return False


@dataclass(frozen=True)
class Arrival:
    """A transition with its numbers: how long, and how far the layer travels (slide)."""

    kind: str = "none"
    duration_us: int = 0
    # The whole travel in real pixels, along x and y.
    travel_x: float = 0.0
    travel_y: float = 0.0
    easing: str = "linear"


NO_ARRIVAL = Arrival()


@dataclass(frozen=True)
class OpenWindow:
    """A stretch the layer is on: from start (included) to end (not included).

    None = the clip's own start or end, which needs no test.
    """

    start_us: int | None = None
    end_us: int | None = None
    enter: Arrival = NO_ARRIVAL
    exit: Arrival = NO_ARRIVAL

    def has_transition(self) -> bool:
        return self.enter.kind != "none" or self.exit.kind != "none"


WHOLE_CLIP_WINDOW = OpenWindow()


def arrival(transition: Transition, lengths: LengthContext) -> Arrival:
    """A layout transition with its duration in microseconds and its travel in pixels."""
    if transition.type == "none":
        return NO_ARRIVAL
    travel_x = travel_y = 0.0
    if transition.type == "slide":
        distance = to_pixels(parse_length(transition.distance), lengths)
        step_x, step_y = TRAVEL[transition.direction]
        travel_x, travel_y = step_x * distance, step_y * distance
    duration_us = round(transition.duration * MICROSECONDS_PER_SECOND)
    return Arrival(transition.type, duration_us, travel_x, travel_y, transition.easing)


def open_windows(
    windows: list[Window] | None, moments: Moments, lengths: LengthContext
) -> list[OpenWindow]:
    """The element's windows for this clip; a window whose moment is missing is left out."""
    if windows is None:
        return [WHOLE_CLIP_WINDOW]
    opened: list[OpenWindow] = []
    for window in windows:
        start_us, end_us = moments.find(window.start), moments.find(window.end)
        if start_us is None or end_us is None:
            continue
        opened.append(
            OpenWindow(
                start_us=None if moments.is_clip_edge(window.start, CLIP_START) else start_us,
                end_us=None if moments.is_clip_edge(window.end, CLIP_END) else end_us,
                enter=arrival(window.enter, lengths),
                exit=arrival(window.exit, lengths),
            )
        )
    return opened


def is_whole_clip(windows: list[OpenWindow]) -> bool:
    """Whether the windows are simply "on for the whole clip, no transition"."""
    return windows == [WHOLE_CLIP_WINDOW]
