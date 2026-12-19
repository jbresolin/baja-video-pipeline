"""Which workers may render which jobs: render features (LIVESTACK-50).

A worker version that learns to render something new declares it as a
*render feature* (shared.models.RenderFeature): in its capabilities at
enrollment and in every heartbeat. A process task lists the features its
job needs, and the orchestrator offers the render only to a worker that
declared all of them. A job that needs nothing new goes to any worker, as
before. Without this, a 0.3.0 worker would take a vertical video and render
the old narrow clip with its sound, ignoring task fields it does not know.

To add a feature (LIVESTACK-47 did, for pass results in the overlay,
LIVESTACK-48 for the running clock, LIVESTACK-53 for its new look,
LIVESTACK-67 for the top speed under the clock, LIVESTACK-74 for general
videos, LIVESTACK-75 for the result line from a moment of the clip,
LIVESTACK-91 for the abort text of a run that was not completed):

1. add it to RenderFeature and to the list the worker declares
   (worker/render_features.py);
2. say here, in required_render_features(), when a job needs it;
3. bump the installer version; deploy the VPS first, then the workers.

Feature names travel as plain strings, so a worker may declare one this
orchestrator has never heard of; it is simply never required.
"""

import json
import sqlite3
from datetime import datetime

from orchestrator.domain.fleet_snapshot import FleetSnapshot
from orchestrator.domain.music_removal import NO_HOLDER_HAS_MUSIC_PACK, needs_music_pack
from orchestrator.domain.pass_abort import abort_for_render
from orchestrator.domain.pass_clock import clock_for_render
from orchestrator.domain.pass_results import pass_result_for_job, render_start, render_text
from orchestrator.domain.pass_speed import speed_for_render
from orchestrator.domain.review_queue import NO_HOLDER_ONLINE
from orchestrator.repositories import leases as leases_repo
from shared.framing import needs_framing
from shared.models import HolderStatus, RenderAbort, RenderClock, RenderFeature, RenderSpeed

# Job.waiting_reason when holders are online but none runs a version that
# can render the job's options. The review UI shows it in pt-BR.
NO_HOLDER_CAN_RENDER = (
    "waiting for a holder of the raw that can render these options"
    " (a worker updated to 0.4.0 or later)"
)
# The same when the job needs the result pill (LIVESTACK-47): 0.5.0 draws it.
NO_HOLDER_CAN_RENDER_PASS_RESULT = (
    "waiting for a holder of the raw that can draw the pass result"
    " (a worker updated to 0.5.0 or later)"
)
# The same when the job needs the running clock (LIVESTACK-48): 0.6.0 draws it.
NO_HOLDER_CAN_RENDER_CLOCK = (
    "waiting for a holder of the raw that can draw the running clock"
    " (a worker updated to 0.6.0 or later)"
)
# The same when holders draw only the old result and clock (LIVESTACK-53):
# 0.7.0 draws the clock top right with its unit, the result from the
# freeze, and the units small.
NO_HOLDER_CAN_RENDER_CLOCK_TOP_RIGHT = (
    "waiting for a holder of the raw that can draw the new result and clock look"
    " (a worker updated to 0.7.0 or later)"
)
# The same when the job needs the top speed under the clock (LIVESTACK-67):
# 0.8.0 draws it.
NO_HOLDER_CAN_RENDER_SPEED = (
    "waiting for a holder of the raw that can draw the top speed"
    " (a worker updated to 0.8.0 or later)"
)
# The same when the job is a general video (LIVESTACK-74): 0.9.0 renders it.
NO_HOLDER_CAN_RENDER_GENERAL_VIDEO = (
    "waiting for a holder of the raw that can render a general video"
    " (a worker updated to 0.9.0 or later)"
)
# The same when the job's result line starts at a moment of the clip
# (LIVESTACK-75): 0.10.0 draws it from there.
NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME = (
    "waiting for a holder of the raw that can draw the result from a moment of the clip"
    " (a worker updated to 0.10.0 or later)"
)
# The same when the job is an abandoned run (LIVESTACK-91): 0.14.0 draws
# its abort text (the installer number is set when the release is tagged;
# keep this sentence and the review UI's copy in step with it).
NO_HOLDER_CAN_RENDER_ABORTED_RUN = (
    "waiting for a holder of the raw that can draw the text of a run that was not completed"
    " (a worker updated to 0.14.0 or later)"
)
# The features newer than LIVESTACK-50's, newest first, with the sentence
# that says a worker is missing exactly that one (process_waiting_reason).
NEWER_FEATURE_REASONS = [
    # Not a version but an optional pack (LIVESTACK-87): first in the list,
    # so a job whose only obstacle is the missing pack says exactly that.
    (RenderFeature.MUSIC_REMOVAL, NO_HOLDER_HAS_MUSIC_PACK),
    (RenderFeature.ABORTED_RUN, NO_HOLDER_CAN_RENDER_ABORTED_RUN),
    (RenderFeature.RESULT_FROM_TIME, NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME),
    (RenderFeature.GENERAL_VIDEO, NO_HOLDER_CAN_RENDER_GENERAL_VIDEO),
    (RenderFeature.SPEED, NO_HOLDER_CAN_RENDER_SPEED),
    (RenderFeature.CLOCK_TOP_RIGHT, NO_HOLDER_CAN_RENDER_CLOCK_TOP_RIGHT),
    (RenderFeature.CLOCK, NO_HOLDER_CAN_RENDER_CLOCK),
    (RenderFeature.PASS_RESULT, NO_HOLDER_CAN_RENDER_PASS_RESULT),
]


def required_render_features(
    job_row,
    pass_result_text: str | None = None,
    pass_clock: RenderClock | None = None,
    pass_speed: RenderSpeed | None = None,
    pass_result_start_s: float | None = None,
    pass_abort: RenderAbort | None = None,
) -> list[str]:
    """The features a render of this job needs now, in a fixed order.

    framing:     the reviewer turned the picture ("Girar"), or the picture
                 is not 16:9 (an upright phone, 4:3, ultra-wide);
    no_audio:    "Sem áudio" on a raw that has sound (a raw without sound
                 already renders silent everywhere);
    pass_result: the render carries a result line (ProcessTask.
                 pass_result_text; pass it here). A worker before 0.5.0
                 would ignore it and render the clip without the pill.
    clock:       the render carries a running clock (ProcessTask.pass_clock;
                 pass it here). A worker before 0.6.0 would leave it out.
    clock_top_right: the render carries a result line or a running clock
                 (LIVESTACK-53): a worker before 0.7.0 would draw the old
                 look (the clock beside the result, no unit, the result
                 from the start, a full-size "S"). João's call: every
                 clip with a result gets the new look, not only those
                 with a clock. Renders with neither go to any worker.
    speed:       the render carries the top speed under the clock
                 (ProcessTask.pass_speed, LIVESTACK-67; pass it here). A
                 worker before 0.8.0 would leave it out.
    general_video: the job is a general video (LIVESTACK-74): no car and
                 no passagem, which a worker before 0.9.0 cannot read.
    result_from_time: the render's result line starts at a moment of the
                 clip (ProcessTask.pass_result_start_s, LIVESTACK-75; pass
                 it here). A worker before 0.10.0 would ignore the start
                 and show the result on the whole clip. A result on the
                 whole clip needs nothing new.
    music_removal: "Música" is "reduzir" or "remover" on a clip that has
                 sound (LIVESTACK-87, domain/music_removal.py). Only a
                 worker with the optional music pack declares it.
    aborted_run: the render carries the abort text of a run that was not
                 completed (ProcessTask.pass_abort, LIVESTACK-91; pass it
                 here). An older worker would draw the clock frozen at the
                 abort mark, as if it were the official time, and no text.
    """
    needed = []
    if needs_framing(job_row["display_width"], job_row["display_height"], job_row["rotation"]):
        needed.append(RenderFeature.FRAMING.value)
    if job_row["no_audio"] and job_row["has_audio"] != 0:
        needed.append(RenderFeature.NO_AUDIO.value)
    if pass_result_text is not None:
        needed.append(RenderFeature.PASS_RESULT.value)
    if pass_clock is not None:
        needed.append(RenderFeature.CLOCK.value)
    if pass_result_text is not None or pass_clock is not None:
        needed.append(RenderFeature.CLOCK_TOP_RIGHT.value)
    if pass_speed is not None:
        needed.append(RenderFeature.SPEED.value)
    if job_row["general_video"]:
        needed.append(RenderFeature.GENERAL_VIDEO.value)
    if pass_result_text is not None and pass_result_start_s is not None:
        needed.append(RenderFeature.RESULT_FROM_TIME.value)
    if needs_music_pack(job_row):
        needed.append(RenderFeature.MUSIC_REMOVAL.value)
    if pass_abort is not None:
        needed.append(RenderFeature.ABORTED_RUN.value)
    return needed


def worker_render_features(worker_row: sqlite3.Row) -> frozenset[str]:
    """What the worker declared (WorkerCapabilities.render_features); empty = none."""
    capabilities = json.loads(worker_row["capabilities_json"] or "{}")
    return frozenset(capabilities.get("render_features") or [])


def can_render(worker_row: sqlite3.Row, required: list[str]) -> bool:
    return set(required) <= worker_render_features(worker_row)


def store_render_features(
    connection: sqlite3.Connection, worker_row: sqlite3.Row, features: list[str] | None
) -> None:
    """What a heartbeat declared replaces the stored list; left out = none.

    "Left out = none" matters when a PC goes back to an older installer:
    its old worker sends no list, and must not keep the new one's features.
    """
    capabilities = json.loads(worker_row["capabilities_json"] or "{}")
    declared = sorted(set(features or []))
    if capabilities.get("render_features", []) == declared:
        return
    capabilities["render_features"] = declared
    connection.execute(
        "UPDATE workers SET capabilities_json = ? WHERE id = ?",
        (json.dumps(capabilities), worker_row["id"]),
    )


def process_waiting_reason(connection: sqlite3.Connection, job_row, now: datetime) -> str | None:
    """Why a ready job's render is not starting, or None when a holder can take it.

    No confirmed holder online (and not paused) → NO_HOLDER_ONLINE; holders
    online but none declared the features the job needs → NO_HOLDER_CAN_RENDER,
    or the sentence of the newest feature a holder is missing when that is
    all that stops it (NO_HOLDER_CAN_RENDER_RESULT_FROM_TIME for a result
    from a moment of the clip, 0.10.0; NO_HOLDER_CAN_RENDER_GENERAL_VIDEO
    for a general video, 0.9.0; NO_HOLDER_CAN_RENDER_SPEED for the top speed, 0.8.0;
    NO_HOLDER_CAN_RENDER_CLOCK_TOP_RIGHT for the new result and clock look,
    0.7.0; NO_HOLDER_CAN_RENDER_CLOCK for the clock, 0.6.0;
    NO_HOLDER_CAN_RENDER_PASS_RESULT for the result pill, 0.5.0;
    NO_HOLDER_HAS_MUSIC_PACK when all that is missing is a PC with the
    optional music pack, LIVESTACK-87).
    """
    snapshot = FleetSnapshot.take(connection, now)
    available = [
        snapshot.workers_by_id[holder.worker_id]
        for holder in leases_repo.list_holders(connection, job_row["id"])
        if holder.status == HolderStatus.CONFIRMED
        and snapshot.is_available_for_work(holder.worker_id)
    ]
    if not available:
        return NO_HOLDER_ONLINE
    pass_result = pass_result_for_job(connection, job_row)
    required = required_render_features(
        job_row,
        render_text(pass_result),
        clock_for_render(connection, job_row),
        speed_for_render(connection, job_row),
        render_start(pass_result),
        abort_for_render(connection, job_row),
    )
    if any(can_render(worker_row, required) for worker_row in available):
        return None
    # Leave out the newest features one at a time until a holder could
    # render; the newest one left out says which version to update to (a
    # 0.5.0 holder of a clock job needs 0.7.0, not 0.6.0).
    remaining = list(required)
    newest_missing = None
    for feature, reason in NEWER_FEATURE_REASONS:
        if feature not in remaining:
            continue
        remaining.remove(feature)
        newest_missing = newest_missing or reason
        if any(can_render(worker_row, remaining) for worker_row in available):
            return newest_missing
    return NO_HOLDER_CAN_RENDER
