"""Small pieces shared by "Publicar", "Descartar esta versão" and "Voltar" (LIVESTACK-92).

Kept apart so held_versions.py and roll_back.py each read as one story:
the version check every action starts with, the "kept copy missing"
error, the review data put back, and the job's clip columns for a version
that becomes current again.
"""

import sqlite3
from collections.abc import Mapping
from typing import Any

from orchestrator.domain.general_video import is_general_video
from orchestrator.domain.uploads import outbox_clip_first_name
from orchestrator.domain.version_history import review_data_of
from orchestrator.errors import ApiError
from shared.layout import clip_version_relative_path
from shared.models import DeliveryRoute, ErrorCode, VersionActionRequest


def require_expected_version(job_row: sqlite3.Row, request: VersionActionRequest) -> None:
    """409 version_conflict when somebody changed the job since the page loaded it."""
    if job_row["version"] != request.expected_version:
        raise ApiError(
            409,
            ErrorCode.VERSION_CONFLICT,
            "the job changed since you loaded it; reload",
            {"current_version": job_row["version"]},
        )


def kept_copy_missing(version: int) -> ApiError:
    """The version to deliver is kept nowhere: nothing was changed (409 kept_copy_missing)."""
    return ApiError(
        409,
        ErrorCode.KEPT_COPY_MISSING,
        f"clip version {version} is kept nowhere any more (not in the VPS outbox, not in the"
        " master's archive, on no worker); nothing was changed. Reprocess the video instead",
        {"version": version},
    )


def restored_review_columns(version_row: sqlite3.Row) -> dict[str, Any]:
    """The job columns that put back the review data that produced this version.

    Empty for a version rendered before the review data was kept with it:
    the review stays as it is, and the job page says it could not be restored.
    """
    return review_data_of(version_row) or {}


def studio_name_now(
    connection: sqlite3.Connection, job_row: Mapping[str, Any], version_row: sqlite3.Row
) -> str:
    """The name the studio should store this version under now, by the usual naming rules.

    A car's clip: "<prova>/<car>/<prova>-<car>-p<n>[-vN].mp4" from the job's
    (restored) review data, with the version's own number, so v1 comes back
    as the plain name and v2 as "-v2". A general video keeps the name it
    was first given: no other clip ever gets it.
    """
    if is_general_video(job_row):
        first_name = version_row["relative_path"]
    else:
        first_name = outbox_clip_first_name(connection, job_row)
    return clip_version_relative_path(first_name, version_row["version"])


def clip_columns_for_version(
    connection: sqlite3.Connection,
    job_row: Mapping[str, Any],
    version_row: sqlite3.Row,
    *,
    for_delivery: bool,
) -> dict[str, Any]:
    """The job's clip columns once `version_row` is its current clip again.

    `for_delivery`: it is about to be delivered again (from the outbox),
    under the name it should have now. Otherwise it stays where the studio
    stored it, under that name.
    """
    if for_delivery:
        relative_path = studio_name_now(connection, job_row, version_row)
        route = str(DeliveryRoute.OUTBOX)
        delivered_at = None
    else:
        relative_path = version_row["studio_relative_path"] or clip_version_relative_path(
            version_row["relative_path"], version_row["version"]
        )
        route = version_row["route"] or str(DeliveryRoute.OUTBOX)
        delivered_at = version_row["delivered_at"]
    return {
        "clip_sha256": version_row["sha256"],
        "clip_size_bytes": version_row["size_bytes"],
        "clip_relative_path": relative_path,
        "clip_route": route,
        # Unknown only for a clip that reached the studio after a discard.
        "clip_rendered_by": version_row["rendered_by"] or "",
        "clip_delivered_at": delivered_at,
    }
