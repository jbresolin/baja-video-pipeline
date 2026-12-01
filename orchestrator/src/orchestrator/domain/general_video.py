"""General videos: no team and no passagem (LIVESTACK-74, design §44).

During the event some videos are about no one car: an interview with a
staff member, several cars on the track. The job page's "Vídeo geral"
box makes a job one of these:

* car number and passagem are stored as NULL (any typed before are
  cleared on save), the team names with them; the prova is optional;
* "Pronto" needs the title ("Título", ≤ 60 characters) unless "Sem
  tarja" is ticked, and the cuts as always;
* results and the clock never apply (no lookups, no hold): pass_results,
  pass_clock and pass_speed answer "not configured" for such a job;
* the clip goes to "geral/<YYYYMMDD-HHMM>-<title>.mp4" (shared.layout),
  with "-v2", "-v3"… when another clip has or was promised that name.

Unticking the box makes it a car's video again, with the usual required
fields. The title, second line and "Sem tarja" are kept meanwhile, and
used only while the box is ticked.
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from orchestrator.db.database import from_db_time
from orchestrator.repositories import jobs as jobs_repo
from shared.layout import general_clip_relative_path, is_general_clip_path
from shared.models import ProcessTask

# The review fields of a general video, as jobs columns and ReviewUpdate fields.
GENERAL_REVIEW_FIELDS = ("general_video", "general_title", "general_second_line", "no_lower_third")
# The job columns a general video leaves empty: no car, so no passagem and no team.
CAR_COLUMNS_CLEARED = {
    "car_number": None,
    "passagem": None,
    "team_name": None,
    "overlay_team_name": None,
    "overlay_school_short": None,
    "school_name": None,
}


def is_general_video(job_row: Mapping[str, Any]) -> bool:
    """True when the job (a jobs row, or a dict of its columns) is a general video."""
    return bool(job_row["general_video"])


def tidy_general_fields(merged: dict[str, Any]) -> None:
    """Store the general fields the way they are read back, in place.

    The texts lose surrounding blanks, and a blank text is no text (NULL):
    the page sends "" to clear a field, since a field left out means "keep".
    The two boxes are stored as 0 or 1.
    """
    for name in ("general_title", "general_second_line"):
        text = (merged[name] or "").strip()
        merged[name] = text or None
    merged["general_video"] = int(bool(merged["general_video"]))
    merged["no_lower_third"] = int(bool(merged["no_lower_third"]))
    if merged["general_video"]:
        # Not "keep": a car typed before the box was ticked must not stay.
        merged["car_number"] = None
        merged["passagem"] = None


def missing_fields_to_render(merged: Mapping[str, Any], required_for_a_car: tuple) -> list[str]:
    """The fields "Pronto" (or "Salvar e reprocessar") still needs, in the page's order.

    A car's video: every field of `required_for_a_car`. A general video:
    the cuts, and the title unless the clip goes out "Sem tarja"; the prova
    is optional.
    """
    if not merged["general_video"]:
        return [name for name in required_for_a_car if merged[name] is None]
    needed = []
    if not merged["no_lower_third"]:
        needed.append("general_title")
    needed += ["cut_in_s", "cut_out_s"]
    return [name for name in needed if merged[name] is None]


def recording_time(job_row: Mapping[str, Any]) -> datetime:
    """When the video was filmed, else when it arrived: the clip name's time."""
    return from_db_time(job_row["recorded_at"]) or from_db_time(job_row["created_at"])


def general_clip_path_for(connection: sqlite3.Connection, job_row: Mapping[str, Any]) -> str:
    """The studio path of the general video's next clip: the first name nobody else has.

    Taken are the names of every general clip version, every job's current
    clip, and the names promised to *other* jobs at their claims. The job's
    own promise is not in the way: a claim that was lost before its clip
    was delivered gets the same name again.
    """
    names_taken = {
        name
        for name in jobs_repo.list_general_clip_names_in_use(connection, job_row["id"])
        if is_general_clip_path(name)
    }
    return general_clip_relative_path(
        recording_time(job_row), job_row["general_title"], names_taken
    )


def remember_promised_clip_path(
    connection: sqlite3.Connection, job_id: str, task: ProcessTask, now: datetime
) -> None:
    """At a general video's process claim: keep the name handed out (jobs.general_clip_path).

    Another general video claimed before this one is delivered then gets
    "-v2" rather than the same name, and an outbox upload is filed under the
    name the worker was given. Machine activity: no review version bump.
    """
    if task.general_video:
        promised = {"general_clip_path": task.clip_relative_path}
        jobs_repo.update_job(connection, job_id, now, promised)
