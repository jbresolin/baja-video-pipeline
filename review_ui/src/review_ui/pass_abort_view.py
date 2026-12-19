"""A run that was not completed, "Não concluiu", on the job page (LIVESTACK-91).

The orchestrator sends `Job.pass_abort`: whether the job's prova offers
it, the box as saved, the "Abandono" mark, the prova's abort text and
where it would go (the clock's place, or the result line's when the clip
has no clock). This module turns that into the job page's "Não concluiu"
block (_pass_abort.html) and the overlay preview's abort data. Plain
functions over the API models, so they are tested without a server.
"""

from dataclasses import dataclass

from markupsafe import Markup

from review_ui.catalog import markup
from shared.models import AbortPlace, PassAbort


@dataclass(frozen=True)
class PassAbortBox:
    """What the job page shows in "Não concluiu"."""

    # The checkbox's state, as saved.
    aborted: bool
    # The mark field's value ("41.250"), "" when not marked.
    mark_value: str
    # The prova's abort text, exactly as configured ("NÃO CONCLUIU").
    text: str
    # "Na tarja: …": where the text goes, for the review as saved.
    where_line: Markup


def pass_abort_box(abort: PassAbort | None) -> PassAbortBox | None:
    """The block, or None when the prova does not offer it (or the orchestrator is too old)."""
    if abort is None or not abort.configured or abort.text is None:
        return None
    where = "clock" if abort.place == AbortPlace.CLOCK else "result_line"
    return PassAbortBox(
        aborted=abort.aborted,
        mark_value="" if abort.abort_mark_s is None else f"{abort.abort_mark_s:.3f}",
        text=abort.text,
        where_line=markup(f"pass_abort.where.{where}", text=abort.text),
    )


def overlay_preview_abort_data(abort: PassAbort | None) -> str | None:
    """The overlay preview's abort text: drawn while the box is ticked; None when not offered.

    The box, the mark and where the text goes are read live from the form
    (js/overlay_preview.js), so only the configured text comes from here.
    """
    if abort is None or not abort.configured:
        return None
    return abort.text
