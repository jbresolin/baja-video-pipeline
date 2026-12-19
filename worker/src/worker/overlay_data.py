"""What a clip's overlay says: from the process task to the engine's data document.

The layout engine (shared.layout_engine) draws an overlay from a layout
(how it looks) and a data document (what it says). This module builds
the second from what the orchestrator sends today:

    ProcessTask  →  OverlayText  →  OverlayData (the data document, "Z")

OverlayText is the task's overlay fields as they arrive. overlay_data()
turns them into structured data and applies the rules that are about
*what is shown*, not how:

* blank texts are no text at all (the layout hides what is missing);
* a general video (LIVESTACK-74) has no car: only its title, its second
  line and the prova go in, never a team, passagem, result, clock or speed;
* "Sem tarja" is ``video.lower_third`` false;
* the result line becomes parts (worker.overlay_result_parts);
* the marks are named: ``largada`` (the clock's start), ``speed`` and
  ``result`` (where that pill appears; with a clock the result follows
  the clock instead, so no mark is given), and ``abort``;
* a run that was not completed (LIVESTACK-91) has its abort text from
  the ``abort`` mark on, in the clock's place when the clip has a clock
  (the task's clock then stops at the mark), else in the result line's
  place; it never has a result line.

Everything about the look (capitals, "PASSAGEM 3", the separators, sizes
and colours) is the layout's.
"""

from dataclasses import dataclass

from shared.layout_engine.data_document import (
    AbortData,
    ClockData,
    OverlayData,
    PassagemData,
    ProvaData,
    ResultData,
    SpeedData,
    TeamData,
    VideoData,
)
from shared.models import RenderAbort, RenderClock, RenderSpeed
from worker.overlay_result_parts import result_parts


@dataclass(frozen=True)
class OverlayText:
    """What the overlay says about one clip (from the process task)."""

    prova: str | None
    car_number: int | None
    team_name: str | None
    passagem: int | None
    show_pass: bool
    school_short: str | None = None
    # The passagem's official result, ready to read (LIVESTACK-47); None or
    # blank = no result pill.
    pass_result: str | None = None
    # Where the result appears, in raw-video seconds (LIVESTACK-75); None =
    # on the whole clip. Never sent with a clock.
    result_start_s: float | None = None
    # The running clock (LIVESTACK-48); None = no clock.
    clock: RenderClock | None = None
    # The top speed under the clock (LIVESTACK-67); None = no speed pill.
    speed: RenderSpeed | None = None
    # A run that was not completed (LIVESTACK-91): its abort text from its
    # mark on. None = a run like any other.
    abort: RenderAbort | None = None
    # A general video (LIVESTACK-74): its title in the name pill, with no
    # car chip, and its second line in the role pill (else the prova).
    general_video: bool = False
    general_title: str | None = None
    general_second_line: str | None = None
    # False = "Sem tarja": no lower third at all (general videos only).
    lower_third: bool = True

    def result_line(self) -> str | None:
        """The result pill's text as sent, or None when there is none to draw.

        None for an abandoned run (LIVESTACK-91), whatever was sent.
        """
        if self.abort is not None:
            return None
        return stripped(self.pass_result)


def stripped(text: str | None) -> str | None:
    """The text without the spaces around it; None for no text or only spaces."""
    if text and text.strip():
        return text.strip()
    return None


def overlay_data(text: OverlayText) -> OverlayData:
    """The data document for one clip's overlay."""
    if text.general_video:
        return OverlayData(
            video=VideoData(
                general=True,
                title=stripped(text.general_title),
                second_line=stripped(text.general_second_line),
                lower_third=text.lower_third,
            ),
            prova=ProvaData(name=stripped(text.prova)),
        )
    marks: dict[str, float] = {}
    clock = speed = result = None
    if text.clock is not None:
        clock = ClockData(
            official_units=text.clock.official_units,
            decimals=text.clock.decimals,
            unit=stripped(text.clock.unit),
        )
        marks["largada"] = text.clock.largada_s
    if text.speed is not None:
        speed = SpeedData(text=text.speed.text, unit=stripped(text.speed.unit))
        marks["speed"] = text.speed.speed_mark_s
    line = text.result_line()
    abort = None
    if text.abort is not None:
        place = "clock" if text.clock is not None else "result_line"
        abort = AbortData(text=text.abort.text, place=place)
        marks["abort"] = text.abort.mark_s
    if line is not None:
        result = ResultData(text=line, parts=result_parts(line))
        if text.result_start_s is not None and text.clock is None:
            marks["result"] = text.result_start_s
    return OverlayData(
        video=VideoData(lower_third=text.lower_third),
        team=TeamData(
            number=text.car_number,
            name=stripped(text.team_name),
            school_short=stripped(text.school_short),
        ),
        prova=ProvaData(name=stripped(text.prova)),
        passagem=PassagemData(number=text.passagem, show=text.show_pass),
        result=result,
        clock=clock,
        speed=speed,
        abort=abort,
        marks=marks,
    )
