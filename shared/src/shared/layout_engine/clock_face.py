"""The clock's rule: what it shows at a moment, and how the count is written.

The clock is the one element that changes every frame. It counts in
*units* of its last decimal (with 1 decimal, 66 s is 660 units), from a
start moment, in whole microseconds, rounded down:

    up     0 at the start, +1 per unit of time, never past its stop count
    down   `from_units` at the start, −1 per unit of time, never below its
           stop count (0 when none is given)

Before the start it shows what it shows at the start. For a clock
counting up to an official time this is exactly shared.pass_clock's rule,
and ffmpeg's expression of it (shared.layout_engine.ffmpeg_clock) is held
to it by the same test vectors.

How the count is written (ClockFormat): the seconds, the separator and
the decimals ("66,0"), optionally as minutes ("1:06,0") always or only
from 60 s on, with leading zeros up to `whole_digits`.

A ClockFace is a clock element with its numbers read from the data for
one clip.
"""

from dataclasses import dataclass

from shared.layout_engine.data_fields import read_field
from shared.layout_engine.errors import LayoutDataError
from shared.layout_engine.model_elements import ClockElement
from shared.layout_engine.model_text import DataNumber
from shared.layout_engine.timing import Moments
from shared.pass_clock import MICROSECONDS_PER_SECOND

SECONDS_PER_MINUTE = 60


@dataclass(frozen=True)
class ClockFace:
    """One clip's clock: where it starts, how it counts and how it is written."""

    counts: str
    decimals: int
    # Where the count starts, in microseconds of the source video.
    start_us: int
    # Counting down: the count at the start (0 when counting up).
    from_units: int
    # Where the count stops; None = a clock counting up that never stops.
    stop_units: int | None
    separator: str
    minutes: str
    whole_digits: int
    # The count the box is sized for.
    sized_for_units: int

    def units_per_second(self) -> int:
        """1 for whole seconds, 10 for tenths, 100 for hundredths."""
        return 10**self.decimals


def number_from(source: int | DataNumber | None, scope: dict, what: str) -> int | None:
    """A whole number written in the layout or read from the data; None when it is missing."""
    if source is None or isinstance(source, int):
        return source
    value = read_field(scope, source.bind)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise LayoutDataError(f"the clock's {what} ({source.bind}) must be a whole number")
    return value


def elapsed_units(face: ClockFace, source_us: int) -> int:
    """Units of time since the start, rounded down; 0 before it."""
    elapsed_us = max(source_us - face.start_us, 0)
    return elapsed_us * face.units_per_second() // MICROSECONDS_PER_SECOND


def clock_units_at(face: ClockFace, source_us: int) -> int:
    """What the clock counts at a moment of the source video."""
    elapsed = elapsed_units(face, source_us)
    if face.counts == "down":
        return max(face.from_units - elapsed, face.stop_units or 0)
    return elapsed if face.stop_units is None else min(elapsed, face.stop_units)


def freeze_moment_us(face: ClockFace) -> int | None:
    """The moment the count reaches its stop, in source microseconds; None if it never stops.

    Exact: a unit is 10^(6 − decimals) µs, a whole number for 0 to 6 decimals.
    """
    unit_us = MICROSECONDS_PER_SECOND // face.units_per_second()
    if face.counts == "down":
        return face.start_us + (face.from_units - (face.stop_units or 0)) * unit_us
    if face.stop_units is None:
        return None
    return face.start_us + face.stop_units * unit_us


def shows_minutes(face: ClockFace, units: int) -> bool:
    """Whether this count is written with minutes ("1:06,0")."""
    if face.minutes == "always":
        return True
    whole_seconds = units // face.units_per_second()
    return face.minutes == "past-60s" and whole_seconds >= SECONDS_PER_MINUTE


def clock_text(face: ClockFace, units: int) -> str:
    """The count as written: 660 with 1 decimal → "66,0"; with minutes → "1:06,0"."""
    whole_seconds, fraction = divmod(units, face.units_per_second())
    if shows_minutes(face, units):
        minutes, seconds = divmod(whole_seconds, SECONDS_PER_MINUTE)
        whole = f"{minutes:0{face.whole_digits}d}:{seconds:02d}"
    else:
        whole = f"{whole_seconds:0{face.whole_digits}d}"
    if face.decimals == 0:
        return whole
    return f"{whole}{face.separator}{fraction:0{face.decimals}d}"


def resolve_clock_face(element: ClockElement, scope: dict, moments: Moments) -> ClockFace | None:
    """The element's clock for this clip; None when the clip has no start moment or count."""
    start_us = moments.find(element.start)
    decimals = number_from(element.decimals, scope, "decimals")
    from_units = number_from(element.from_units, scope, "from_units")
    if start_us is None or decimals is None:
        return None
    if element.counts == "down" and from_units is None:
        return None
    face = ClockFace(
        counts=element.counts,
        decimals=decimals,
        start_us=start_us,
        from_units=from_units or 0,
        stop_units=None,
        separator=element.format.separator,
        minutes=element.format.minutes,
        whole_digits=element.format.whole_digits,
        sized_for_units=0,
    )
    stop_units = None
    if element.freeze is not None and element.freeze.at is not None:
        # Stopping at a moment: it stops on whatever it counts there.
        stop_us = moments.find(element.freeze.at)
        stop_units = None if stop_us is None else clock_units_at(face, stop_us)
    elif element.freeze is not None:
        stop_units = number_from(element.freeze.units, scope, "freeze units")
        if stop_units is None:
            return None
    sized_for = number_from(element.sized_for_units, scope, "sized_for_units")
    if sized_for is None:
        sized_for = from_units if element.counts == "down" else stop_units
    if sized_for is None:
        return None
    return ClockFace(**{**face.__dict__, "stop_units": stop_units, "sized_for_units": sized_for})
