"""A run that was not completed (LIVESTACK-91): what a render draws, and the job page's view.

Some runs are abandoned: the car breaks down, gets stuck or leaves the
track, and the results API never gets an official time for them. The
reviewer ticks "Não concluiu" on the job page and marks the moment the
run was abandoned. The clip then shows:

* in a clip with a running clock: the clock from the largada as usual,
  and from the abort mark on, in the clock's place and in its style, the
  prova's abort text ("NÃO CONCLUIU" unless the pass-results
  configuration says otherwise, `abort_text`);
* in a clip without a clock: the abort text in the result line's place,
  from the mark on.

No official time and no result line are needed or drawn for such a run
(docs/design.md §54).
"""

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from shared.models.common import ReadByClients, ReceivedByServer, Seconds

# What the configuration's `abort_text` defaults to.
DEFAULT_ABORT_TEXT = "NÃO CONCLUIU"
# As long as a general video's title: it must fit one pill.
ABORT_TEXT_MAX_LENGTH = 60
# The text drawn at the abort mark, exactly as configured (never re-cased).
AbortText = Annotated[str, Field(min_length=1, max_length=ABORT_TEXT_MAX_LENGTH)]


class AbortPlace(StrEnum):
    """Where the abort text goes in the clip."""

    # In the running clock's place (top right), in its style.
    CLOCK = "clock"
    # In the result line's place (under the lower third): a clip without a clock.
    RESULT_LINE = "result_line"


class RenderAbort(ReadByClients):
    """The abort text a render draws (ProcessTask.pass_abort, RenderInputs.pass_abort).

    Where it goes is not sent: in the clock's place when the task also
    carries a clock (which then stops at the mark), else in the result
    line's place. Read by clients: unknown fields are ignored.
    """

    # From this moment of the raw video (like the cuts and the other marks)
    # to the end of the clip.
    mark_s: Seconds
    # Drawn as configured, upper or lower case kept.
    text: AbortText


class ReportedAbort(ReceivedByServer):
    """The abort text as a worker drew it, in RenderInputsReport.pass_abort.

    Received by the orchestrator: unknown fields are refused.
    """

    mark_s: Seconds
    text: AbortText


class PassAbort(ReadByClients):
    """Job.pass_abort: the job page's "Não concluiu" block.

    Read by clients: unknown fields are ignored.
    """

    # The job's prova is in the pass-results configuration (a result line or
    # a clock), so the job page offers "Não concluiu". False for any other
    # prova and for a general video.
    configured: bool = False
    # The box as saved (Job.run_aborted).
    aborted: bool = False
    # The reviewer's mark (Job.abort_mark_s), repeated here for the page.
    abort_mark_s: Seconds | None = None
    # The prova's abort text (its `abort_text`, else DEFAULT_ABORT_TEXT);
    # None when not configured.
    text: AbortText | None = None
    # Where it would go now: the clock's place when the clip has a clock
    # (the prova has one, "Mostrar cronômetro" is on and the largada is
    # marked), else the result line's. None when not configured.
    place: AbortPlace | None = None
    # What a render draws now: set when configured, aborted and marked.
    render: RenderAbort | None = None
