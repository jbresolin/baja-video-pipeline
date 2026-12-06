"""The studio does what the heartbeat answer asks about discarded clips, and confirms.

LIVESTACK-90, design §51. The rules (what is deleted and what never is)
are in worker.studio.withdrawal; start reading there. This is the small
part that connects them to the orchestrator:

    heartbeat answer → ClipWithdrawer.handle → StudioLibrary.withdraw_clip
                     → POST /jobs/{id}/clip-withdrawn when nothing is left

It runs in the heartbeat thread. Checking a clip means reading its
SHA-256, which is remembered per file (ClipHashCache), so a beat is not
held up by reading a large clip again every 15 seconds.
"""

import logging

from shared.models import ClipToWithdraw, ClipWithdrawnRequest
from worker.api_client import ApiError, OrchestratorClient, OrchestratorUnreachableError
from worker.logging_setup import job_context
from worker.studio.library import StudioLibrary

logger = logging.getLogger(__name__)


class ClipWithdrawer:
    """Does what the heartbeat answer asks, and confirms to the orchestrator."""

    def __init__(self, api: OrchestratorClient, library: StudioLibrary) -> None:
        self._api = api
        self._library = library
        # Jobs already logged as "still open", so the log says it once and
        # not every 15 seconds for as long as the clip is on air.
        self._logged_as_waiting: set[str] = set()

    def handle(self, clips: list[ClipToWithdraw]) -> None:
        """Called by the heartbeat with the answer's list. Never raises: a
        failure here must not stop the heartbeats; the clip is listed again."""
        for clip in clips:
            with job_context(clip.job_id):
                try:
                    self._withdraw_and_confirm(clip)
                except Exception:
                    logger.exception("could not withdraw the clip of job %s", clip.job_id)

    def _withdraw_and_confirm(self, clip: ClipToWithdraw) -> None:
        outcome = self._library.withdraw_clip(clip.relative_paths, clip.sha256s)
        for name in outcome.deleted:
            logger.info("deleted %s: its video was discarded", name)
        for name in outcome.left_alone:
            logger.info("%s now holds another video's clip; left alone", name)
        if not outcome.is_finished:
            if clip.job_id not in self._logged_as_waiting:
                self._logged_as_waiting.add(clip.job_id)
                waiting = ", ".join(outcome.still_waiting)
                logger.info("%s is still open (on air?); deleting it later", waiting)
            return
        self._logged_as_waiting.discard(clip.job_id)
        request = ClipWithdrawnRequest(deleted_relative_paths=outcome.deleted)
        try:
            self._api.clip_withdrawn(clip.job_id, request)
        except (OrchestratorUnreachableError, ApiError) as error:
            # Not confirmed, so the clip is listed again on the next beat
            # and confirmed then (with nothing left to delete).
            logger.warning("withdrawal not confirmed yet (%s); will retry", error)
