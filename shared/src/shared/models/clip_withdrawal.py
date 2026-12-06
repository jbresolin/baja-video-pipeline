"""Withdrawing a discarded video's clip from the studio (LIVESTACK-90, design §51).

A reviewer may discard a video whose clip was already delivered. The clip
must then leave the studio PC too: its line in latest.m3u and its file.
Three messages carry that:

* the heartbeat answer lists, for the studio only, every clip still to be
  withdrawn (`HeartbeatResponse.clips_to_withdraw`, a `ClipToWithdraw` each);
* the studio answers with POST /jobs/{id}/clip-withdrawn
  (`ClipWithdrawnRequest`) once nothing of the clip is left in its folder;
* GET /jobs/{id} says how far that got (`Job.studio_withdrawal`).
"""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from shared.models.common import ReadByClients, ReceivedByServer, Sha256Hex

# More names than one job's clip could ever have in the studio folder.
MAX_WITHDRAWN_PATHS = 500


class ClipToWithdraw(ReadByClients):
    """One discarded job's clip the studio must remove from its folder.

    The studio deletes a file only when its SHA-256 is one of `sha256s`:
    by now the same path may hold the clip of another video (a reviewer
    discards the wrong video, then gives its passagem to the right one).

    Read by clients: unknown fields are ignored.
    """

    job_id: str
    # Where versions of this clip were delivered ("enduro/42/enduro-042-p3.mp4",
    # its "-v2" names, a "geral/…" name). Only places to look: a path alone
    # never gets a file deleted.
    relative_paths: list[str] = Field(default_factory=list)
    # The SHA-256 of every version of this job's clip. Never one that is
    # also the clip of a video that is not discarded.
    sha256s: list[Sha256Hex] = Field(default_factory=list)


class ClipWithdrawnRequest(ReceivedByServer):
    """POST /jobs/{id}/clip-withdrawn: "nothing of this clip is left in my folder".

    Sent by the studio only when every file it found was deleted (or none
    was there). While a file is still held open (on air), it sends nothing
    and tries again on a later heartbeat.

    Received by the orchestrator: unknown fields are refused.
    """

    # The files it deleted, for the job's event log. May be empty: the clip
    # never arrived, or an earlier attempt already deleted it.
    deleted_relative_paths: list[str] = Field(default_factory=list, max_length=MAX_WITHDRAWN_PATHS)


class StudioWithdrawalState(StrEnum):
    # The studio has not confirmed yet (offline, not updated, or the file
    # is still held open by the playout).
    PENDING = "pending"
    # The studio confirmed: the clip is out of latest.m3u and its folder.
    WITHDRAWN = "withdrawn"


class StudioWithdrawal(ReadByClients):
    """How far the withdrawal of a discarded job's clip got (Job.studio_withdrawal).

    Read by clients: unknown fields are ignored.
    """

    state: StudioWithdrawalState
    requested_at: datetime
    # When the studio confirmed; None while pending.
    withdrawn_at: datetime | None = None
    # True while pending and no studio PC runs a worker that understands
    # withdrawals (the render feature "withdraw_clip"): the clip stays in
    # the studio until that PC is updated.
    studio_needs_update: bool = False
