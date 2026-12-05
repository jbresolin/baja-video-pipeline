"""The layout model of time: when an element is on, and how it comes and goes.

A top-level element has one or more *windows*; outside them it is not
drawn. A window runs from a start to an end, each a *time reference*: a
named moment plus an offset in seconds.

    "clip.start", "clip.end"     the clip's first frame / its end
    "marks.largada"              a named moment of the data document
    "clock.freeze", "clock.start"  a moment of the clock element with id "clock"

    {"at": "clip.end", "offset": -5}                  the last 5 s
    {"at": ["clock.freeze", "marks.result", "clip.start"]}

A list means "the first of these that exists": the result line appears
when the clock stops, else at its mark, else it is on from the start. A
window whose moment does not exist is never open.

Each edge of a window may have a transition: ``fade`` (the layer's alpha
goes from 0 to 1 over the duration) or ``slide`` (it travels `distance`
in `direction` while it arrives, or while it leaves). They are ffmpeg
expressions of the frame's time: frame-exact, no per-frame images
(shared.layout_engine.ffmpeg_transitions).
"""

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, model_validator

from shared.layout_engine.model_values import LayoutModel, LengthText

CLIP_START = "clip.start"
CLIP_END = "clip.end"


class TimeReference(LayoutModel):
    """A moment: a named reference (or the first that exists of a list), plus seconds."""

    at: str | list[str]
    offset: float = 0.0

    def candidates(self) -> list[str]:
        """The references to try, in order."""
        return [self.at] if isinstance(self.at, str) else list(self.at)


def _name_as_reference(value: object) -> object:
    """A reference without an offset may be written as just its name: "clip.end"."""
    return {"at": value} if isinstance(value, str | list) else value


Moment = Annotated[TimeReference, BeforeValidator(_name_as_reference)]


class Transition(LayoutModel):
    """How a layer arrives at a window's start, or leaves at its end."""

    type: Literal["none", "fade", "slide"] = "none"
    # Seconds; needed by fade and slide.
    duration: float = Field(0.0, ge=0.0, le=60.0)
    # Slide only: which way the layer travels, how far, and how it slows down.
    direction: Literal["up", "down", "left", "right"] | None = None
    distance: LengthText | None = None
    easing: Literal["linear", "ease-out"] = "linear"

    @model_validator(mode="after")
    def has_what_its_type_needs(self) -> "Transition":
        if self.type != "none" and self.duration <= 0.0:
            raise ValueError(f"a {self.type} transition needs a duration above 0 seconds")
        if self.type == "slide" and (self.direction is None or self.distance is None):
            raise ValueError("a slide transition needs a direction and a distance")
        return self


NO_TRANSITION = Transition()


class Window(LayoutModel):
    """One stretch of the clip an element is on for."""

    start: Moment = TimeReference(at=CLIP_START)
    end: Moment = TimeReference(at=CLIP_END)
    enter: Transition = NO_TRANSITION
    exit: Transition = NO_TRANSITION


WHOLE_CLIP = Window()
