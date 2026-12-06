"""Withdrawing a discarded video's clip from the studio folder (LIVESTACK-90, design §51).

A reviewer may discard a video after its clip was delivered. The
orchestrator then lists the clip in the answer to every heartbeat of the
studio (HeartbeatResponse.clips_to_withdraw) until the studio confirms:

    {"job_id": "…",
     "relative_paths": ["enduro/42/enduro-042-p3.mp4", "enduro/42/enduro-042-p3-v2.mp4"],
     "sha256s": ["<hash of version 1>", "<hash of version 2>"]}

**The safety rule.** A file is deleted, and its line taken out of
latest.m3u, only when the file's SHA-256 is one of `sha256s`. The paths
only say where to look. By the time the list arrives the same path may
hold another video's clip: the reviewer discards the wrong video, then
gives its passagem to the right one, which is delivered to the very same
name. That clip has other content, so it stays, with its playlist line.

For each clip, on each beat it is listed (StudioLibrary.withdraw_clip):

1. look at every listed name, the first version's name, and every "-vN"
   name beside it that exists (a locked file makes the studio store a
   clip under the next free "-vN", so the listed names may not be all);
2. the files whose content matches leave latest.m3u at once;
3. each of them is deleted. One that is held open (on air in OBS or VLC)
   cannot be deleted on Windows: it stays for now.

When nothing is left waiting, the studio confirms with POST
/jobs/{id}/clip-withdrawn and the orchestrator stops listing the clip.
While a file is still open nothing is sent, so the clip is listed again
15 s later and step 3 is tried again. The studio keeps no list of its own.

Not touched: the playout program itself (a clip it already loaded keeps
playing), and the master's archive.

This file holds the rules (which names to look at, what an attempt
reports). The deletion by content is ClipPlacer.delete_if_content_is_one_of,
the steps are StudioLibrary.withdraw_clip, and the part that listens to
the heartbeat and confirms is worker.studio.withdrawer.
"""

import logging
from dataclasses import dataclass, field

from shared.layout import is_safe_relative_path, unversioned_clip_relative_path
from worker.studio.placement import ClipPlacer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WithdrawalOutcome:
    """What one attempt to withdraw one clip did, by file name."""

    # Files of the clip that were deleted now.
    deleted: list[str] = field(default_factory=list)
    # Files of the clip that are still there: held open, or unreadable (so
    # nobody can tell yet whether they are the clip). Tried again later.
    still_waiting: list[str] = field(default_factory=list)
    # Files at the listed names with other content: another video's clip.
    left_alone: list[str] = field(default_factory=list)

    @property
    def is_finished(self) -> bool:
        """Nothing of the clip is left in the folder: the studio may confirm."""
        return not self.still_waiting


def names_to_look_at(placer: ClipPlacer, relative_paths: list[str]) -> list[str]:
    """Every file name that could hold a version of the clip, in a steady order.

    The listed names, the first version's name of each, and the "-vN"
    names beside it that exist on disk. A path that could leave the clip
    folder is skipped (and logged): the orchestrator never sends one.
    """
    names: list[str] = []

    def add(name: str) -> None:
        if name not in names:
            names.append(name)

    for listed in relative_paths:
        if not is_safe_relative_path(listed):
            logger.warning("not looking at the unsafe clip path %r", listed)
            continue
        first_name = unversioned_clip_relative_path(listed)
        add(listed)
        add(first_name)
        for existing in placer.versions_of(first_name):
            add(existing)
    return names
