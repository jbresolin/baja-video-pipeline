"""The running clock on the job page, in words, and the overlay preview's data (LIVESTACK-48).

The orchestrator sends `Job.pass_clock`: whether the job's prova has a
clock, "Mostrar cronômetro" in force, the largada, the official time and
what a render would draw now. This module turns that into the job page's
"Cronômetro" block, and gathers what js/overlay_preview.js draws over the
player. Plain functions over the API models, tested without a server.

For "Aceleração e Velocidade" the block also holds the speed mark and its
status (LIVESTACK-67, pass_speed_view.py), and the preview's data the speed.
"""

from dataclasses import dataclass
from datetime import datetime

from review_ui.catalog import text
from review_ui.pass_abort_view import overlay_preview_abort_data
from review_ui.pass_result_view import fetch_warning, problem_sentence
from review_ui.pass_speed_view import PassSpeedBox, overlay_preview_speed_data, pass_speed_box
from shared.models import Job, PassAbort, PassClock, PassResult, PassSpeed
from shared.pass_clock import with_unit


@dataclass(frozen=True)
class PassClockBox:
    """What the job page shows in "Cronômetro"."""

    # The checkbox's state: the toggle in force.
    show: bool
    # The largada field's value ("12.345"), "" when not marked.
    largada_value: str
    # "Na tarja: da largada até 66,0 s, e para.", or what is missing.
    status: str
    # The orchestrator's English details of a problem, or None.
    detail: str | None
    # "API de resultados inacessível desde …", only when the result block
    # (which says it otherwise) is not on the page.
    fetch_warning: str | None
    fetch_error: str | None
    # Where the clock stops, in clock units, for the page's live warning
    # that the cut ends before it (LIVESTACK-53); None while unknown.
    official_units: int | None = None
    decimals: int = 0
    # The speed mark and its status, for a prova with a speed under the
    # clock (LIVESTACK-67); None otherwise.
    speed: PassSpeedBox | None = None


def clock_status(clock: PassClock) -> tuple[str, str | None]:
    """The status line and the English detail, from the clock as it is saved."""
    if clock.official_text is None:
        reason = problem_sentence(clock.problem)
        return f"{text('pass_clock.no_official')} {reason}", clock.problem_detail
    official = with_unit(clock.official_text, clock.unit)
    if clock.render is not None:
        return text("pass_clock.on_air", official=official), None
    if not clock.show:
        return text("pass_clock.not_burned", official=official), None
    return text("pass_clock.no_largada", official=official), None


def pass_clock_box(
    clock: PassClock | None,
    now: datetime,
    *,
    result_box_shown: bool,
    speed: PassSpeed | None = None,
) -> PassClockBox | None:
    """The block, or None when the prova has no clock (or the orchestrator is too old).

    `speed` (Job.pass_speed) adds the speed mark for a prova that has one.
    """
    if clock is None or not clock.configured:
        return None
    status, detail = clock_status(clock)
    warning = None if result_box_shown else fetch_warning(clock.fetch, now)
    return PassClockBox(
        show=clock.show,
        largada_value="" if clock.largada_s is None else f"{clock.largada_s:.3f}",
        status=status,
        detail=detail,
        fetch_warning=warning,
        fetch_error=clock.fetch.last_error if warning and clock.fetch is not None else None,
        official_units=clock.official_units,
        decimals=clock.decimals,
        speed=pass_speed_box(speed, now),
    )


def overlay_preview_data(job: Job) -> dict:
    """What js/overlay_preview.js draws, as JSON for the page.

    The texts come from the orchestrator as a render would get them now
    (the names after the Settings' choices, the result line, the official
    time in clock units); the page's own fields (passagem, toggles, largada,
    cuts) are read live from the form, so the preview follows unsaved edits.
    """
    return {
        "car_number": job.car_number,
        "team_name": job.clip_team_name,
        "school_name": job.clip_school_name,
        "prova": job.prova,
        **overlay_preview_pass_data(
            job.pass_result, job.pass_clock, job.pass_speed, job.pass_abort
        ),
    }


def overlay_preview_pass_data(
    result: PassResult | None,
    clock: PassClock | None,
    speed: PassSpeed | None = None,
    abort: PassAbort | None = None,
) -> dict:
    """The preview's result line, official time and speed; also sent while the
    reviewer types prova, car or passagem (LIVESTACK-53, GET …/pass-blocks).

    For "Não concluiu" (LIVESTACK-91): the prova's abort text, and the
    clock's decimals and unit even without an official time (an abandoned
    run's clock runs from the largada to the abort mark)."""
    return {
        "abort_text": overlay_preview_abort_data(abort),
        "clock_format": (
            {"decimals": clock.decimals, "unit": clock.unit}
            if clock is not None and clock.configured
            else None
        ),
        # The top speed under the clock (LIVESTACK-67): {text, unit} or None.
        "speed": overlay_preview_speed_data(speed),
        "result_text": result.text if result is not None and result.configured else None,
        "clock": (
            {
                "official_units": clock.official_units,
                "decimals": clock.decimals,
                "unit": clock.unit,
            }
            if clock is not None and clock.configured and clock.official_units is not None
            else None
        ),
    }
