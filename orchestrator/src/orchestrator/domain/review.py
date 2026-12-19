"""Review queue, review updates, proxy regeneration and team lookup (docs/api.md §7.1)."""

import sqlite3
from datetime import datetime
from typing import Any

from orchestrator.context import OrchestratorContext
from orchestrator.db.database import to_db_time
from orchestrator.domain import provas_catalog
from orchestrator.domain.clip_withdrawal import require_delivered_clip_acknowledged
from orchestrator.domain.discard import discard_job, restore_job
from orchestrator.domain.general_video import (
    CAR_COLUMNS_CLEARED,
    GENERAL_REVIEW_FIELDS,
    missing_fields_to_render,
    tidy_general_fields,
)
from orchestrator.domain.held_versions import drop_held_version_on_the_way_out
from orchestrator.domain.job_view import load_job, require_job_row
from orchestrator.domain.render_features import process_waiting_reason
from orchestrator.domain.result_hold import (
    apply_result_wait_choice,
    waiting_reason_for_ready_job,
)
from orchestrator.domain.transitions import CLEARED_CLIP_COLUMNS, move_job, revoke_job_leases
from orchestrator.errors import ApiError, illegal_transition
from orchestrator.repositories import events as events_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.repositories import leases as leases_repo
from orchestrator.repositories import teams as teams_repo
from orchestrator.storage import delete_file_and_partials
from shared.models import (
    ErrorCode,
    Job,
    JobState,
    ReviewAction,
    ReviewUpdate,
    TaskKind,
)
from shared.state_machine import (
    DISCARDABLE_STATES,
    REPROCESSABLE_STATES,
    RESTORABLE_STATES,
    RETRYABLE_STATES,
    retry_target_for,
)

REQUIRED_REVIEW_FIELDS = ("prova", "car_number", "passagem", "cut_in_s", "cut_out_s")
EDITABLE_FIELDS = (
    "prova", "car_number", "passagem", "show_pass", "cut_in_s", "cut_out_s",
    # Render options (LIVESTACK-50).
    "rotation", "framing", "crop_position", "no_audio",
    # "Música: manter / reduzir / remover" (LIVESTACK-87).
    "music",
    # "Mostrar resultado da passagem" (LIVESTACK-47); stays NULL until set.
    "show_pass_result",
    # The running clock (LIVESTACK-48): the largada mark, "Mostrar cronômetro".
    "largada_s", "show_clock",
    # The top speed under the clock (LIVESTACK-67): the speed-trap mark.
    "speed_mark_s",
    # The result line from a moment (LIVESTACK-75): the "Resultado" mark.
    "result_mark_s",
    # "Vídeo geral", its title and second line, "Sem tarja" (LIVESTACK-74).
    *GENERAL_REVIEW_FIELDS,
)  # fmt: skip
CLEARED_FAILURE_COLUMNS = {
    "failure_worker_id": None,
    "failure_task_kind": None,
    "failure_message": None,
    "failure_exit_code": None,
    "failure_at": None,
    "failed_from": None,
}


def _team_names(connection: sqlite3.Connection, car_number: int) -> dict[str, str | None]:
    """team_name (full, for latest.m3u), overlay_team_name (the short name
    when the results API has one, else the full one), overlay_school_short
    (the sigla, LIVESTACK-38) and school_name (the full school name,
    LIVESTACK-42). Which of them a clip shows is chosen on the Settings
    page (domain/clip_names.py). An unknown car leaves all four empty
    (design §18)."""
    team = teams_repo.get_team(connection, car_number)
    if team is None:
        return {
            "team_name": None,
            "overlay_team_name": None,
            "overlay_school_short": None,
            "school_name": None,
        }
    return {
        "team_name": team.team_name,
        "overlay_team_name": team.short_name or team.team_name,
        "overlay_school_short": team.school_short,
        "school_name": team.school,
    }


def _check_action_allowed(state: JobState, action: ReviewAction) -> None:
    allowed = {
        ReviewAction.SAVE: state != JobState.DISCARDED,
        ReviewAction.READY: state == JobState.AWAITING_REVIEW,
        ReviewAction.REPROCESS: state in REPROCESSABLE_STATES,
        ReviewAction.DISCARD: state in DISCARDABLE_STATES,
        ReviewAction.RETRY: state in RETRYABLE_STATES,
        ReviewAction.RESTORE: state in RESTORABLE_STATES,
    }[action]
    if not allowed:
        raise illegal_transition(state, action)


def _merged_fields(job_row: sqlite3.Row, update: ReviewUpdate) -> dict[str, Any]:
    """The review fields as they will be after the update (None in the update = keep)."""
    merged = {name: job_row[name] for name in EDITABLE_FIELDS}
    for name in EDITABLE_FIELDS:
        value = getattr(update, name)
        if value is not None:
            merged[name] = value
    merged["show_pass"] = int(bool(merged["show_pass"]))
    merged["no_audio"] = int(bool(merged["no_audio"]))
    merged["framing"] = str(merged["framing"])
    merged["music"] = str(merged["music"])
    if merged["show_pass_result"] is not None:
        merged["show_pass_result"] = int(bool(merged["show_pass_result"]))
    if merged["show_clock"] is not None:
        merged["show_clock"] = int(bool(merged["show_clock"]))
    # "Left out = keep" cannot remove a mark, so removing it is its own flag.
    if update.clear_largada:
        merged["largada_s"] = None
    if update.clear_speed_mark:
        merged["speed_mark_s"] = None
    if update.clear_result_mark:
        merged["result_mark_s"] = None
    # A general video (LIVESTACK-74): blank texts stored as NULL, and no car
    # or passagem, even ones typed before the box was ticked.
    tidy_general_fields(merged)
    return merged


# How far past the end of the raw a cut-out or a mark may land and still
# mean "the end". The page writes seconds with 3 decimals, rounded to the
# nearest millisecond, and the raw's duration is not a whole number of
# milliseconds: a cut-out left at the end of an 11.5717 s video comes back
# as 11.572 and was refused as past the end (2026-11-20). The page's player
# also clamps to the proxy's duration, which can differ from the raw's by
# a frame. A tenth of a second covers both; further than that is a mistake
# worth refusing.
END_OF_VIDEO_TOLERANCE_S = 0.1

# The fields that are a time in the video and must not be past its end.
TIMES_IN_THE_VIDEO = ("cut_out_s", "largada_s", "speed_mark_s", "result_mark_s")


def _snap_times_just_past_the_end(job_row: sqlite3.Row, merged: dict[str, Any]) -> None:
    """A cut-out or mark at most END_OF_VIDEO_TOLERANCE_S past the end becomes the end.

    Stored as the duration itself, so the render, the page and the "clip no
    longer matches" check all see a time inside the video.
    """
    duration = job_row["duration_s"]
    if duration is None:
        return
    for name in TIMES_IN_THE_VIDEO:
        value = merged[name]
        is_just_past_the_end = (
            value is not None and duration < value <= duration + END_OF_VIDEO_TOLERANCE_S
        )
        if is_just_past_the_end:
            merged[name] = duration


def _check_cuts(job_row: sqlite3.Row, merged: dict[str, Any]) -> None:
    cut_in, cut_out = merged["cut_in_s"], merged["cut_out_s"]
    if cut_in is not None and cut_out is not None and cut_out <= cut_in:
        raise ApiError(422, ErrorCode.VALIDATION_ERROR, "cut_out_s must be after cut_in_s")
    duration = job_row["duration_s"]
    if duration is not None and cut_out is not None and cut_out > duration:
        raise ApiError(
            422,
            ErrorCode.VALIDATION_ERROR,
            f"cut_out_s is past the end of the video ({duration} s)",
            {"duration_s": duration},
        )
    # The marks of the clock, of the speed and of the result (LIVESTACK-48,
    # -67, -75). A speed mark before the largada is allowed: the job page
    # warns, never blocks.
    for mark in ("largada_s", "speed_mark_s", "result_mark_s"):
        value = merged[mark]
        if duration is not None and value is not None and value > duration:
            raise ApiError(
                422,
                ErrorCode.VALIDATION_ERROR,
                f"{mark} is past the end of the video ({duration} s)",
                {"duration_s": duration},
            )


def _default_missing_cuts_to_whole_video(job_row: sqlite3.Row, merged: dict[str, Any]) -> None:
    """No cut-in means "from the start", no cut-out means "to the end".

    Not every video needs trimming. The defaults are written into the job
    (not left empty), so the job page, the render inputs and the "clip no
    longer matches" check all see the same cut the worker renders. With no
    duration known (no holder has probed the raw yet) a missing cut-out
    stays missing and "ready" still asks for it.
    """
    if merged["cut_in_s"] is None:
        merged["cut_in_s"] = 0.0
    if merged["cut_out_s"] is None and job_row["duration_s"] is not None:
        merged["cut_out_s"] = job_row["duration_s"]


def _check_ready_to_render(connection: sqlite3.Connection, merged: dict[str, Any]) -> None:
    """Before a job becomes ready: every field set, and a prova from the provas table.

    A general video (LIVESTACK-74) needs only its title (none "Sem tarja")
    and the cuts; its prova is optional, but one that is set must be known.
    """
    missing = missing_fields_to_render(merged, REQUIRED_REVIEW_FIELDS)
    if missing:
        raise ApiError(
            422,
            ErrorCode.MISSING_REVIEW_FIELDS,
            "these fields must be set: " + ", ".join(missing),
            {"missing": missing},
        )
    no_prova_is_fine = merged["general_video"] and merged["prova"] is None
    if not no_prova_is_fine and not provas_catalog.is_known_prova(connection, merged["prova"]):
        raise ApiError(
            422,
            ErrorCode.UNKNOWN_PROVA,
            f"prova '{merged['prova']}' is not in the provas list; pick one from the list",
            {"prova": merged["prova"]},
        )


def update_review(
    context: OrchestratorContext, reviewer: str, job_id: str, update: ReviewUpdate
) -> Job:
    with context.database.transaction() as connection:
        now = context.clock.now()
        job_row = require_job_row(connection, job_id)
        if job_row["version"] != update.expected_version:
            raise ApiError(
                409,
                ErrorCode.VERSION_CONFLICT,
                "the job changed since you loaded it; reload",
                {"current_version": job_row["version"]},
            )
        state = JobState(job_row["state"])
        _check_action_allowed(state, update.action)
        merged = _merged_fields(job_row, update)
        _snap_times_just_past_the_end(job_row, merged)
        _check_cuts(job_row, merged)
        if update.action in (ReviewAction.READY, ReviewAction.REPROCESS):
            _default_missing_cuts_to_whole_video(job_row, merged)

        changes: dict[str, Any] = {
            **merged,
            "reviewed_by": reviewer,
            "reviewed_at": to_db_time(now),
        }
        # "Marcar para revisão antes de publicar" (LIVESTACK-92): stored with
        # the actions that start a render, and kept by every later one.
        hold_choice_given = update.hold_for_review is not None
        if hold_choice_given and update.action in (ReviewAction.READY, ReviewAction.REPROCESS):
            changes["hold_for_review"] = int(bool(update.hold_for_review))
        if merged["general_video"]:
            # No car, so no team on the job either (LIVESTACK-74).
            changes.update(CAR_COLUMNS_CLEARED)
        elif update.car_number is not None:
            changes.update(_team_names(connection, update.car_number))
        actor = events_repo.reviewer_actor(reviewer)
        _apply_action(
            context,
            connection,
            job_row,
            update.action,
            changes,
            merged,
            actor,
            acknowledged_delivered_clip=bool(update.acknowledge_delivered_clip),
        )
        # "Esperar o resultado oficial" (LIVESTACK-62): hold the render, or
        # check a held job's hold after a save.
        apply_result_wait_choice(
            connection,
            require_job_row(connection, job_id),
            update,
            context.admin_settings.current.result_wait_minutes,
            actor,
            context.clock.now(),
        )
        return load_job(connection, job_id, context.layout, context.clock.now())


def reviewer_of(actor: str) -> str:
    """The reviewer's name in an event actor: "reviewer:ana" → "ana"."""
    return actor.removeprefix("reviewer:")


def _set_process_waiting_reason(connection: sqlite3.Connection, job_id: str, now: datetime) -> None:
    """Job.waiting_reason of a job that just became ready again (None when a holder can render)."""
    waiting = process_waiting_reason(connection, require_job_row(connection, job_id), now)
    jobs_repo.update_job(connection, job_id, now, {"waiting_reason": waiting})


def _apply_action(
    context: OrchestratorContext,
    connection: sqlite3.Connection,
    job_row: sqlite3.Row,
    action: ReviewAction,
    changes: dict[str, Any],
    merged: dict[str, Any],
    actor: str,
    acknowledged_delivered_clip: bool = False,
) -> None:
    now = context.clock.now()
    job_id = job_row["id"]
    if action == ReviewAction.SAVE:
        if job_row["state"] == JobState.READY:
            # A save may change what the render waits for at once: "Música"
            # back to "manter" no longer needs a PC with the music pack
            # (LIVESTACK-87). The sweeper would say so too, a moment later.
            ready_row = {**dict(job_row), **merged}
            changes = {
                **changes,
                "waiting_reason": waiting_reason_for_ready_job(connection, ready_row, now),
            }
        jobs_repo.update_job(connection, job_id, now, changes, bump_version=True)
        events_repo.record_event(connection, now, actor=actor, kind="review_saved", job_id=job_id)
        return
    if action == ReviewAction.READY:
        _check_ready_to_render(connection, merged)
        move_job(
            connection,
            job_row,
            JobState.READY,
            now,
            actor=actor,
            reason="reviewed",
            changes=changes,
            bump_version=True,
        )
        return
    if action == ReviewAction.REPROCESS:
        _check_ready_to_render(connection, merged)
        # A version still held for review is replaced without being published.
        drop_held_version_on_the_way_out(connection, job_row, reviewer_of(actor), now)
        revoke_job_leases(
            connection,
            job_id,
            now,
            actor=actor,
            reason="reviewer changed the cut",
            kinds={TaskKind.PROCESS, TaskKind.DELIVER},
        )
        delete_file_and_partials(context.layout.outbox_path(job_id))
        # Accepted even with every holder of the raw offline, or none able to
        # render the options; the job page says what it waits for (the
        # sweeper keeps this sentence current).
        merged_row = {**dict(job_row), **merged}
        waiting = process_waiting_reason(connection, merged_row, now)
        move_job(
            connection,
            job_row,
            JobState.READY,
            now,
            actor=actor,
            reason="reprocess",
            changes={**changes, **CLEARED_CLIP_COLUMNS, "waiting_reason": waiting},
            bump_version=True,
        )
        return
    if action == ReviewAction.DISCARD:
        require_delivered_clip_acknowledged(connection, job_id, acknowledged_delivered_clip)
        drop_held_version_on_the_way_out(connection, job_row, reviewer_of(actor), now)
        # Nothing is deleted yet: raws stay for the grace period (domain/discard.py).
        # A wait for the result (LIVESTACK-62) ends with the job's `ready`.
        discard_job(context, connection, job_row, {**changes, "result_hold_until": None}, actor)
        return
    if action == ReviewAction.RESTORE:
        restored_to = restore_job(context, connection, job_row, changes, actor)
        if restored_to == JobState.READY:
            # Says at once when no holder can render it, as a reprocess does.
            _set_process_waiting_reason(connection, job_id, now)
        return
    # RETRY: back to where the job failed (claimed → ready).
    failed_from = JobState(job_row["failed_from"] or JobState.CLAIMED)
    target = retry_target_for(failed_from)
    if target == JobState.READY:
        _check_ready_to_render(connection, merged)
    leases_repo.clear_task_exclusions(connection, job_id)
    move_job(
        connection,
        job_row,
        target,
        now,
        actor=actor,
        reason="retry after failure",
        changes={**changes, **CLEARED_FAILURE_COLUMNS, "waiting_reason": None},
        bump_version=True,
    )
    if target == JobState.PROXY_READY:
        # The proxy exists (that is what proxy_ready means): straight back to review.
        move_job(
            connection,
            require_job_row(connection, job_id),
            JobState.AWAITING_REVIEW,
            now,
            actor="system",
            reason="proxy ready: queued for review",
        )
