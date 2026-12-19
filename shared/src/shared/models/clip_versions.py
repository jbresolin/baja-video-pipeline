"""Clip versions held for review, published, dropped and rolled back (LIVESTACK-92).

Design §55. Two things a reviewer can now do with a job's clip versions:

* **hold a version for review**: "Marcar para revisão antes de publicar"
  on the job page (`ReviewUpdate.hold_for_review`). The job is rendered as
  usual, but the clip is only kept (VPS outbox, master's archive), never
  offered to the studio, until a reviewer clicks "Publicar"
  (POST /jobs/{id}/publish-held-version) or "Descartar esta versão"
  (POST /jobs/{id}/drop-held-version);
* **roll back**: "Voltar para a versão anterior"
  (POST /jobs/{id}/roll-back-version) removes the current version (the
  studio withdraws it by content hash, as for a discard, design §51) and
  delivers the previous one again from a kept copy, never a new render.

Every version says where it stands (`ClipVersion.state`), and the job page
lists them all.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from shared.models.common import ReadByClients, ReceivedByServer


class ClipVersionState(StrEnum):
    """Where one clip version stands (ClipVersion.state)."""

    # Rendered and kept, waiting for a reviewer's "Publicar": never offered
    # to the studio yet.
    HELD = "held"
    # Offered to the studio: delivered, or on its way there. Every version
    # rendered before LIVESTACK-92 is "published".
    PUBLISHED = "published"
    # Taken off: dropped while held, or removed by "Voltar para a versão
    # anterior". It stays in the history (and in the master's archive).
    REMOVED = "removed"


class VersionRemoval(StrEnum):
    """How a removed version left (ClipVersion.removal)."""

    # "Descartar esta versão" on a held version, or a reprocess or discard
    # of a job whose current version was held: it never reached the studio.
    DROPPED = "dropped"
    # "Voltar para a versão anterior": it was published, and the studio is
    # asked to withdraw it.
    ROLLED_BACK = "rolled_back"


class VersionActionRequest(ReceivedByServer):
    """POST /jobs/{id}/publish-held-version, …/drop-held-version, …/roll-back-version.

    Received by the orchestrator: unknown fields are refused.
    """

    # The Job.version the reviewer was looking at; 409 version_conflict if
    # somebody else changed the job in between, as for PATCH …/review.
    expected_version: int = Field(ge=1)
    # Read by roll-back-version only. The version being removed was
    # delivered to the studio (or is on its way): the roll back is refused
    # with 422 unless this is true, because what playout already loaded or
    # aired cannot be undone. The job page asks the reviewer first.
    acknowledge_delivered_clip: bool | None = None


class KeptCopyReturn(ReadByClients):
    """The current version's kept copy is on its way back to the VPS (Job.kept_copy_return).

    After a roll back (or the publication of a held version whose VPS copy
    is gone), the version to deliver is fetched from where it is kept: the
    master's archive first, then any worker that still keeps it. It goes to
    the VPS outbox, and the studio pulls it from there as usual.

    Read by clients: unknown fields are ignored.
    """

    # The clip version being brought back.
    version: int = Field(ge=1)
    requested_at: datetime
    # True while no PC that keeps it is online (and updated to 0.7.0 or
    # later): the job page says it waits for one.
    no_source_online: bool = False
