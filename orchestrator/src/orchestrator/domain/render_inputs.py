"""What each clip version was rendered from, and whether it still matches (LIVESTACK-43).

João changed the cut of a clip that was already on air; the save worked,
but nothing said that the clip on air no longer matched the form. Now:

1. When a worker claims a process task, the orchestrator keeps a snapshot
   of what it handed out, with the Settings' name choices
   (`claimed_render_inputs_json`). The worker reports what it actually
   rendered from before delivering (render_inputs_report.py,
   `reported_render_inputs_json`). When the clip becomes a version
   (clip_archive.record_clip_version), the version keeps the worker's
   report for that clip, else the snapshot.
2. compare_newest_clip() puts the newest version's inputs next to what a
   render would use now (the review as saved, the name choices as they
   are) and lists every input that differs. The job page, the clips page
   and the queue filter "Clipes desatualizados" show it.

Only inputs the orchestrator can know "now" are compared: the overlay
theme version is kept for the record but not compared, because only
workers know which theme they have.

The official pass result (LIVESTACK-47) is compared as the text the
overlay would show with the results fetched last: a result published or
corrected by the judges after the clip was rendered makes it out of date,
exactly like an edited cut. Reprocessing stays the reviewer's decision.
The running clock (LIVESTACK-48) likewise: its largada, its official time
(from the latest fetch) and its decimals. And the top speed under it
(LIVESTACK-67): its mark and the official speed as written, with its unit.
A general video (LIVESTACK-74) adds four: the "Vídeo geral" box, its title
and second line, and "Sem tarja". Where the result line starts in a prova
without a clock (LIVESTACK-75) is one more: the mark moved, or the cut-out
in the "N s before the end" mode. And the abort text of a run that was
not completed (LIVESTACK-91): added or gone, its mark moved, its text
changed in Settings.
"""

import sqlite3
from datetime import datetime

from orchestrator.domain.clip_names import NameStyles, clip_names_for_job, name_styles
from orchestrator.domain.general_video import is_general_video
from orchestrator.domain.music_removal import music_for_render, music_inputs, music_reduce_db
from orchestrator.domain.pass_abort import abort_for_render
from orchestrator.domain.pass_clock import clock_for_render
from orchestrator.domain.pass_results import pass_result_for_job, render_start, render_text
from orchestrator.domain.pass_speed import speed_for_render
from orchestrator.domain.render_inputs_changes import changed_inputs
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import jobs as jobs_repo
from shared.framing import effective_framing
from shared.models import (
    ClipInputsComparison,
    Framing,
    JobState,
    ProcessTask,
    RenderAbort,
    RenderClock,
    RenderInputs,
    RenderInputsReport,
    RenderSpeed,
)


def picture_inputs(
    job_row: sqlite3.Row,
    *,
    rotation: int | None,
    framing: Framing | None,
    crop_position: float | None,
    no_audio: bool | None,
) -> dict:
    """The render options (LIVESTACK-50) as RenderInputs fields.

    Framing and the crop band are kept only when they show, i.e. when the
    picture is not 16:9 after the turn (shared.framing.effective_framing);
    the picture size is the job's (from its probe report). None for
    `framing` means the worker used none: a worker before 0.4.0, which
    reports no options and renders with no turn and the sound kept.
    """
    shown_framing, shown_position = (None, None)
    if framing is not None:
        shown_framing, shown_position = effective_framing(
            job_row["display_width"],
            job_row["display_height"],
            rotation=rotation or 0,
            framing=framing,
            crop_position=0.5 if crop_position is None else crop_position,
        )
    return {
        "rotation": rotation or 0,
        "framing": shown_framing,
        "crop_position": shown_position,
        "no_audio": bool(no_audio),
    }


def inputs_from_task(task: ProcessTask, styles: NameStyles, job_row: sqlite3.Row) -> RenderInputs:
    """The orchestrator's snapshot of a process task it hands out."""
    return RenderInputs(
        raw_sha256=task.raw_sha256,
        cut_in_s=task.cut_in_s,
        cut_out_s=task.cut_out_s,
        prova=task.prova,
        car_number=task.car_number,
        passagem=task.passagem,
        show_pass=task.show_pass,
        team_name_style=styles.team,
        school_name_style=styles.school,
        overlay_team_name=task.team_name,
        # ProcessTask.school_short is the sigla or the full school name,
        # whichever the Settings chose (clip_names.py).
        overlay_school_name=task.school_short,
        **picture_inputs(
            job_row,
            rotation=task.rotation,
            framing=task.framing,
            crop_position=task.crop_position,
            no_audio=task.no_audio,
        ),
        **music_inputs(task.music, task.music_reduce_db),
        pass_result_text=task.pass_result_text,
        pass_result_start_s=task.pass_result_start_s,
        pass_clock=task.pass_clock,
        pass_speed=task.pass_speed,
        pass_abort=task.pass_abort,
        general_video=task.general_video,
        general_title=task.general_title,
        general_second_line=task.general_second_line,
        no_lower_third=task.no_lower_third,
        reported_by_worker=False,
    )


def remember_claimed_inputs(
    connection: sqlite3.Connection, job_id: str, task: ProcessTask, now: datetime
) -> None:
    """At a process claim: snapshot the task with the Settings' name choices.

    Stored in jobs.claimed_render_inputs_json; it becomes the clip
    version's inputs if the worker reports none. Machine activity: no
    review version bump.
    """
    job_row = jobs_repo.get_job_row(connection, job_id)
    snapshot = inputs_from_task(task, name_styles(connection), job_row).model_dump_json()
    jobs_repo.update_job(connection, job_id, now, {"claimed_render_inputs_json": snapshot})


def inputs_from_report(
    report: RenderInputsReport, claimed: RenderInputs | None, job_row: sqlite3.Row
) -> RenderInputs:
    """A worker's report as the version's inputs.

    The worker's own values win; the name choices come from the claim
    snapshot, because the task carries only the names already chosen.
    """
    return RenderInputs(
        raw_sha256=report.raw_sha256,
        cut_in_s=report.cut_in_s,
        cut_out_s=report.cut_out_s,
        prova=report.prova,
        car_number=report.car_number,
        passagem=report.passagem,
        show_pass=report.show_pass,
        team_name_style=claimed.team_name_style if claimed else None,
        school_name_style=claimed.school_name_style if claimed else None,
        overlay_team_name=report.overlay_team_name,
        overlay_school_name=report.overlay_school_name,
        overlay_theme_version=report.overlay_theme_version,
        **picture_inputs(
            job_row,
            rotation=report.rotation,
            framing=report.framing,
            crop_position=report.crop_position,
            no_audio=report.no_audio,
        ),
        **music_inputs(report.music, report.music_reduce_db),
        pass_result_text=report.pass_result_text,
        pass_result_start_s=report.pass_result_start_s,
        pass_clock=(
            None if report.pass_clock is None else RenderClock(**report.pass_clock.model_dump())
        ),
        pass_speed=(
            None if report.pass_speed is None else RenderSpeed(**report.pass_speed.model_dump())
        ),
        pass_abort=(
            None if report.pass_abort is None else RenderAbort(**report.pass_abort.model_dump())
        ),
        general_video=report.general_video,
        general_title=report.general_title,
        general_second_line=report.general_second_line,
        no_lower_third=report.no_lower_third,
        reported_by_worker=True,
    )


def _load_inputs(text: str | None) -> RenderInputs | None:
    return None if text is None else RenderInputs.model_validate_json(text)


def inputs_json_for_clip(job_row: sqlite3.Row, clip_sha256: str) -> str | None:
    """What to store as a new clip version's inputs (None: nothing is known).

    The rendering worker's report when it is about this very clip, else
    the snapshot of the current process claim.
    """
    claimed = _load_inputs(job_row["claimed_render_inputs_json"])
    reported_text = job_row["reported_render_inputs_json"]
    if reported_text is not None:
        report = RenderInputsReport.model_validate_json(reported_text)
        if report.clip_sha256 == clip_sha256:
            return inputs_from_report(report, claimed, job_row).model_dump_json()
    return claimed.model_dump_json() if claimed is not None else None


def inputs_now(
    connection: sqlite3.Connection, styles: NameStyles, job_row: sqlite3.Row
) -> RenderInputs:
    """What a render would use if it started now (the same names and result line
    a process task gets)."""
    names = clip_names_for_job(styles, job_row)
    pass_result = pass_result_for_job(connection, job_row)
    return RenderInputs(
        raw_sha256=job_row["sha256"],
        cut_in_s=job_row["cut_in_s"],
        cut_out_s=job_row["cut_out_s"],
        prova=job_row["prova"],
        car_number=job_row["car_number"],
        passagem=job_row["passagem"],
        show_pass=bool(job_row["show_pass"]),
        team_name_style=styles.team,
        school_name_style=styles.school,
        overlay_team_name=names.team,
        overlay_school_name=names.school,
        **picture_inputs(
            job_row,
            rotation=job_row["rotation"],
            framing=Framing(job_row["framing"]),
            crop_position=job_row["crop_position"],
            no_audio=bool(job_row["no_audio"]),
        ),
        **music_inputs(music_for_render(job_row), music_reduce_db(connection)),
        pass_result_text=render_text(pass_result),
        pass_result_start_s=render_start(pass_result),
        pass_clock=clock_for_render(connection, job_row),
        pass_speed=speed_for_render(connection, job_row),
        pass_abort=abort_for_render(connection, job_row),
        **general_inputs_now(job_row),
    )


def general_inputs_now(job_row: sqlite3.Row) -> dict:
    """The general video's inputs as a render would use them now (LIVESTACK-74).

    The title, second line and "Sem tarja" count only while the job is a
    general video: they stay stored when the box is unticked, but a car's
    clip draws none of them (the process task carries none either).
    """
    general = is_general_video(job_row)
    return {
        "general_video": general,
        "general_title": job_row["general_title"] if general else None,
        "general_second_line": job_row["general_second_line"] if general else None,
        "no_lower_third": general and bool(job_row["no_lower_third"]),
    }


def compare_newest_clip(
    connection: sqlite3.Connection, job_row: sqlite3.Row, styles: NameStyles | None = None
) -> ClipInputsComparison | None:
    """The newest clip version next to the review now; None when there is nothing to compare.

    Nothing to compare: no clip version yet, a version rendered before
    inputs were recorded, or a discarded job (no clip of it will be made).
    `styles` may be passed by callers that compare many jobs at once.
    """
    if job_row["state"] == JobState.DISCARDED:
        return None
    versions = clips_repo.list_versions(connection, job_row["id"])
    if not versions:
        return None
    newest = versions[-1]
    clip = _load_inputs(newest["render_inputs_json"])
    if clip is None:
        return None
    now = inputs_now(connection, styles or name_styles(connection), job_row)
    return ClipInputsComparison(
        version=newest["version"], clip=clip, now=now, changed=changed_inputs(clip, now)
    )
