"""The rules about a job's clip versions: which is current, held, removed, what comes back.

LIVESTACK-92, design §55. Every rendering of a job's clip is a row of
clip_versions (design §25). Since this change a version also says:

* whether it is **held** for review (rendered with "Marcar para revisão
  antes de publicar" on: kept, never offered to the studio until
  "Publicar"), **published** (offered to the studio) or **removed**
  ("Descartar esta versão", "Voltar para a versão anterior"; it stays in
  the history and in the master's archive);
* the **review data** that produced it (the job page's fields when the
  render was claimed), so going back to it can put the review back too.

The job's clip columns (jobs.clip_*) always describe the *current*
version. Version numbers only grow: after v3 is removed, the next
rendering is v4, so no file name is ever reused.

This module only reads and decides; the actions are in held_versions.py
and roll_back.py. It imports no other domain module that imports
job_view.py, because job_view.py imports it.
"""

import json
import sqlite3
from datetime import datetime
from typing import Any

from orchestrator.db.database import from_db_time
from orchestrator.domain.fleet_snapshot import FleetSnapshot
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import leases as leases_repo
from orchestrator.repositories import workers as workers_repo
from shared.models import (
    ClipVersionState,
    JobState,
    KeptCopyReturn,
    RenderFeature,
    TaskKind,
    WorkerRole,
)

# The job's review data: what the job page's form saves, plus the team
# names looked up for its car. Going back to a version writes these back.
REVIEW_DATA_COLUMNS = (
    "prova", "car_number", "passagem", "show_pass", "cut_in_s", "cut_out_s",
    "rotation", "framing", "crop_position", "no_audio", "music",
    "show_pass_result", "largada_s", "show_clock", "speed_mark_s", "result_mark_s",
    "general_video", "general_title", "general_second_line", "no_lower_third",
    "team_name", "overlay_team_name", "overlay_school_short", "school_name",
)  # fmt: skip

# The states in which a job's current clip is published and finished
# with (or on its way to the studio): where "Voltar" may start from.
ROLL_BACK_STATES = frozenset({JobState.UPLOADED, JobState.DELIVERED, JobState.DONE})


# Stored next to the review data in the claim snapshot: who asked for the render.
REQUESTED_BY_KEY = "requested_by"


def review_data_json(job_row: sqlite3.Row) -> str:
    """The job's review data now, and who saved it, as stored at a render claim.

    It becomes the new clip version's review_json (clip_archive.record_clip_version).
    """
    snapshot: dict[str, Any] = {name: job_row[name] for name in REVIEW_DATA_COLUMNS}
    snapshot[REQUESTED_BY_KEY] = job_row["reviewed_by"]
    return json.dumps(snapshot, sort_keys=True)


def requested_by_in(claimed_review_json: str | None) -> str | None:
    """The reviewer named in a claim snapshot (None without one)."""
    if claimed_review_json is None:
        return None
    return json.loads(claimed_review_json).get(REQUESTED_BY_KEY)


def review_data_of(version_row: sqlite3.Row) -> dict[str, Any] | None:
    """The review data that produced this version; None when it was not recorded."""
    text = version_row["review_json"]
    if text is None:
        return None
    stored = json.loads(text)
    # Only known columns go back, so a renamed column can never be written.
    return {name: stored[name] for name in REVIEW_DATA_COLUMNS if name in stored}


def version_state(version_row: sqlite3.Row) -> ClipVersionState:
    """Held, published or removed (ClipVersion.state)."""
    if version_row["removed_at"] is not None:
        return ClipVersionState.REMOVED
    if version_row["held_at"] is not None and version_row["published_at"] is None:
        return ClipVersionState.HELD
    return ClipVersionState.PUBLISHED


def was_offered_to_the_studio(version_row: sqlite3.Row) -> bool:
    """A version that reached the studio, or may have: anything not held all its life."""
    return version_row["held_at"] is None or version_row["published_at"] is not None


def current_version_row(connection: sqlite3.Connection, job_row: sqlite3.Row) -> sqlite3.Row | None:
    """The version the job's clip is now (jobs.clip_sha256), or None."""
    if job_row["clip_sha256"] is None:
        return None
    return clips_repo.get_version_by_sha(connection, job_row["id"], job_row["clip_sha256"])


def held_version_row(connection: sqlite3.Connection, job_row: sqlite3.Row) -> sqlite3.Row | None:
    """The current version when it waits for "Publicar" (the job is then uploaded)."""
    if job_row["state"] != JobState.UPLOADED:
        return None
    current = current_version_row(connection, job_row)
    if current is None or version_state(current) != ClipVersionState.HELD:
        return None
    return current


def newest_live_version_row(connection: sqlite3.Connection, job_id: str) -> sqlite3.Row | None:
    """The newest version that was not removed (a roll back makes an older one newest again)."""
    versions = clips_repo.list_versions(connection, job_id)
    live = [row for row in versions if row["removed_at"] is None]
    return live[-1] if live else None


def previous_live_version_row(
    connection: sqlite3.Connection, job_id: str, before_version: int
) -> sqlite3.Row | None:
    """The newest version older than `before_version` that was not removed."""
    earlier = [
        row
        for row in clips_repo.list_versions(connection, job_id)
        if row["version"] < before_version and row["removed_at"] is None
    ]
    return earlier[-1] if earlier else None


def roll_back_target_row(
    connection: sqlite3.Connection, job_row: sqlite3.Row
) -> sqlite3.Row | None:
    """The version "Voltar para a versão anterior" would bring back; None = not offered.

    Offered only for a job whose current clip is published and finished
    with (uploaded, delivered or done) and that has an earlier version that
    was not removed. A held version is not rolled back: that is
    "Descartar esta versão". With a single version left there is nothing
    to go back to (that is "Descartar" for the whole video).
    """
    if JobState(job_row["state"]) not in ROLL_BACK_STATES:
        return None
    current = current_version_row(connection, job_row)
    if current is None or version_state(current) != ClipVersionState.PUBLISHED:
        return None
    return previous_live_version_row(connection, job_row["id"], current["version"])


def kept_copy_sources(connection: sqlite3.Connection, version_row: sqlite3.Row) -> list[str]:
    """The PCs recorded as keeping this version: masters first (archive), then workers.

    The studio is never one: it is where the version is going. Only PCs
    that can upload a clip for the orchestrator (render feature
    "upload_clip", installer 0.7.0) count.
    """
    keepers = set(clips_repo.list_workers_keeping(connection, version_row["sha256"]))
    archived = version_row["archived_at"] is not None
    masters, workers = [], []
    for row in workers_repo.list_worker_rows(connection):
        if row["revoked_at"] is not None or not _can_upload_clips(row):
            continue
        if row["role"] == WorkerRole.MASTER and (archived or row["id"] in keepers):
            masters.append(row["id"])
        elif row["role"] == WorkerRole.WORKER and row["id"] in keepers:
            workers.append(row["id"])
    return masters + workers


def kept_copy_sources_online(
    connection: sqlite3.Connection, version_row: sqlite3.Row, now: datetime
) -> list[str]:
    """The PCs keeping the version that could upload it now, best first."""
    snapshot = FleetSnapshot.take(connection, now)
    return [
        worker_id
        for worker_id in kept_copy_sources(connection, version_row)
        if snapshot.is_available_for_work(worker_id)
        and not leases_repo.is_task_excluded(
            connection, version_row["job_id"], worker_id, TaskKind.UPLOAD_CLIP
        )
    ]


def kept_copy_return_of(
    connection: sqlite3.Connection, job_row: sqlite3.Row, now: datetime
) -> KeptCopyReturn | None:
    """Job.kept_copy_return: which version is on its way back, and whether anyone can send it."""
    requested_at = from_db_time(job_row["kept_copy_requested_at"])
    version_row = current_version_row(connection, job_row)
    if requested_at is None or version_row is None:
        return None
    return KeptCopyReturn(
        version=version_row["version"],
        requested_at=requested_at,
        no_source_online=not kept_copy_sources_online(connection, version_row, now),
    )


def has_kept_copy(connection: sqlite3.Connection, version_row: sqlite3.Row) -> bool:
    """Some PC is recorded as keeping this version, so it can be brought back."""
    return bool(kept_copy_sources(connection, version_row))


def _can_upload_clips(worker_row: sqlite3.Row) -> bool:
    capabilities = json.loads(worker_row["capabilities_json"] or "{}")
    return RenderFeature.UPLOAD_CLIP.value in (capabilities.get("render_features") or [])


def was_delivered(version_row: sqlite3.Row) -> bool:
    """The studio acknowledged this version at least once (recorded since LIVESTACK-92)."""
    return from_db_time(version_row["delivered_at"]) is not None
