"""Turn a jobs row (+ its holders and leases) into the API's Job model."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import PurePosixPath

from orchestrator.db.database import from_db_time
from orchestrator.domain.clip_names import clip_names_for_job, name_styles
from orchestrator.domain.clip_preview_status import preview_status
from orchestrator.domain.clip_withdrawal import (
    clip_may_be_in_studio,
    studio_withdrawal_of,
    version_withdrawal_of,
)
from orchestrator.domain.duplicates import duplicates_of
from orchestrator.domain.pass_clock import pass_clock_for_job
from orchestrator.domain.pass_results import pass_result_for_job
from orchestrator.domain.pass_speed import pass_speed_for_job
from orchestrator.domain.render_inputs import compare_newest_clip
from orchestrator.domain.version_history import (
    held_version_row,
    kept_copy_return_of,
    roll_back_target_row,
    version_state,
)
from orchestrator.errors import not_found
from orchestrator.repositories import app_settings as settings_repo
from orchestrator.repositories import clips as clips_repo
from orchestrator.repositories import jobs as jobs_repo
from orchestrator.repositories import leases as leases_repo
from orchestrator.storage import VpsLayout
from shared.framing import display_size, is_vertical
from shared.layout import (
    archive_relative_path,
    clip_version_relative_path,
    unversioned_clip_relative_path,
)
from shared.models import (
    ClipInfo,
    ClipVersion,
    DeliveryRoute,
    Framing,
    IntakeSource,
    Job,
    JobFailure,
    JobState,
    MusicChoice,
    ProbeReport,
    ReceivedAs,
    RecordedAtSource,
    RenderInputs,
    TaskKind,
    VersionRemoval,
)


def _optional_bool(value: int | None) -> bool | None:
    return None if value is None else bool(value)


def _media_info_from_row(row: sqlite3.Row) -> ProbeReport | None:
    text = row["media_info_json"]
    return None if text is None else ProbeReport.model_validate(json.loads(text))


def clip_versions_of(
    connection: sqlite3.Connection, job_id: str, current_sha256: str | None = None
) -> list[ClipVersion]:
    """Every version of the job's clip, oldest first; `current_sha256` marks the current one."""
    return [
        ClipVersion(
            version=version["version"],
            sha256=version["sha256"],
            size_bytes=version["size_bytes"],
            relative_path=version["relative_path"],
            archive_relative_path=archive_relative_path(
                version["relative_path"], version["version"]
            ),
            rendered_by_worker_id=version["rendered_by"],
            rendered_at=from_db_time(version["rendered_at"]),
            archived_at=from_db_time(version["archived_at"]),
            render_inputs=(
                RenderInputs.model_validate_json(version["render_inputs_json"])
                if version["render_inputs_json"] is not None
                else None
            ),
            # Held, published, removed (LIVESTACK-92).
            state=version_state(version),
            current=version["sha256"] == current_sha256,
            requested_by=version["requested_by"],
            held_at=from_db_time(version["held_at"]),
            published_at=from_db_time(version["published_at"]),
            published_by=version["published_by"],
            delivered_at=from_db_time(version["delivered_at"]),
            removed_at=from_db_time(version["removed_at"]),
            removed_by=version["removed_by"],
            removal=VersionRemoval(version["removal"]) if version["removal"] else None,
            review_data_kept=version["review_json"] is not None,
            studio_withdrawal=version_withdrawal_of(connection, version),
        )
        for version in clips_repo.list_versions(connection, job_id)
    ]


def vertical_after_rotation(row: sqlite3.Row) -> bool | None:
    """Taller than wide once the reviewer's "Girar" is applied; None while the size is unknown."""
    if row["display_width"] is None or row["display_height"] is None:
        return None
    width, height = display_size(row["display_width"], row["display_height"], row["rotation"])
    return is_vertical(width, height)


def clip_download_file_name(relative_path: str, version: int) -> str:
    """ "enduro-042-p3.mp4" for version 1, "enduro-042-p3-v2.mp4" after a reprocess.

    `relative_path` may already be the version's name (the studio path of
    a reprocess, LIVESTACK-43); the version suffix is never doubled. A
    general video's clip (LIVESTACK-74) is called by its own name.
    """
    first_name = unversioned_clip_relative_path(relative_path)
    return PurePosixPath(clip_version_relative_path(first_name, version)).name


def stored_result_wait_minutes(connection: sqlite3.Connection) -> int | None:
    """Settings' "Esperar o resultado oficial por até N minutos" (LIVESTACK-62).

    Read from the table rather than through domain/result_hold.py, which
    imports this module. The settings store writes every key at startup,
    so None only for a table nobody started an orchestrator on.
    """
    return settings_repo.load_settings_values(connection).get("result_wait_minutes")


def job_from_row(
    connection: sqlite3.Connection,
    row: sqlite3.Row,
    layout: VpsLayout,
    now: datetime | None = None,
) -> Job:
    """`layout` says whether the VPS outbox still has the clip (ClipInfo.in_outbox)
    and the preview (Job.clip_preview); `now` (the context's clock) whether a
    missing preview may still come. Left out: the real time."""
    versions = clip_versions_of(connection, row["id"], row["clip_sha256"])
    # The names a render draws now (the overlay preview, LIVESTACK-48).
    names = clip_names_for_job(name_styles(connection), row)
    clip = None
    if row["clip_sha256"] is not None:
        current = next((v for v in versions if v.sha256 == row["clip_sha256"]), None)
        in_outbox = layout.outbox_path(row["id"]).exists()
        download_name = clip_download_file_name(
            row["clip_relative_path"], current.version if current else 1
        )
        clip = ClipInfo(
            sha256=row["clip_sha256"],
            size_bytes=row["clip_size_bytes"],
            relative_path=row["clip_relative_path"],
            route=DeliveryRoute(row["clip_route"]),
            rendered_by_worker_id=row["clip_rendered_by"],
            delivered_at=from_db_time(row["clip_delivered_at"]),
            version=current.version if current else 1,
            in_outbox=in_outbox,
            download_url=(
                VpsLayout.clip_download_public_path(row["id"], download_name) if in_outbox else None
            ),
            download_file_name=download_name,
        )
    failure = None
    if row["failure_message"] is not None:
        failure = JobFailure(
            worker_id=row["failure_worker_id"],
            task_kind=TaskKind(row["failure_task_kind"]),
            message=row["failure_message"],
            exit_code=row["failure_exit_code"],
            failed_at=from_db_time(row["failure_at"]),
        )
    proxy_available = bool(row["proxy_available"])
    held = held_version_row(connection, row)
    roll_back_to = roll_back_target_row(connection, row)
    # Worked out once: the speed under the clock needs it too (LIVESTACK-67).
    clock = pass_clock_for_job(connection, row)
    return Job(
        id=row["id"],
        state=JobState(row["state"]),
        version=row["version"],
        created_at=from_db_time(row["created_at"]),
        updated_at=from_db_time(row["updated_at"]),
        source=IntakeSource(
            message_id=row["message_id"],
            sender_jid=row["sender_jid"],
            sender_name=row["sender_name"],
            received_as=ReceivedAs(row["received_as"]),
            original_filename=row["original_filename"],
            mimetype=row["mimetype"],
            raw_file_name=row["raw_file_name"],
            sent_at=from_db_time(row["sent_at"]),
            received_at=from_db_time(row["received_at"]),
            caption=row["caption"],
        ),
        low_res=bool(row["low_res"]),
        recorded_at=from_db_time(row["recorded_at"]),
        recorded_at_source=(
            RecordedAtSource(row["recorded_at_source"]) if row["recorded_at_source"] else None
        ),
        sha256=row["sha256"],
        size_bytes=row["size_bytes"],
        duration_s=row["duration_s"],
        has_audio=_optional_bool(row["has_audio"]),
        media_info=_media_info_from_row(row),
        frame_rate=row["frame_rate"],
        display_width=row["display_width"],
        display_height=row["display_height"],
        vertical=vertical_after_rotation(row),
        raw_on_vps=bool(row["raw_on_vps"]),
        holders=leases_repo.list_holders(connection, row["id"]),
        leases=leases_repo.list_leases_for_job(connection, row["id"]),
        proxy_available=proxy_available,
        proxy_url=VpsLayout.proxy_public_path(row["id"]) if proxy_available else None,
        thumbnail_url=(
            VpsLayout.thumbnail_public_path(row["id"]) if row["thumbnail_available"] else None
        ),
        prova=row["prova"],
        car_number=row["car_number"],
        team_name=row["team_name"],
        passagem=row["passagem"],
        show_pass=bool(row["show_pass"]),
        cut_in_s=row["cut_in_s"],
        cut_out_s=row["cut_out_s"],
        rotation=row["rotation"],
        framing=Framing(row["framing"]),
        crop_position=row["crop_position"],
        no_audio=bool(row["no_audio"]),
        music=MusicChoice(row["music"]),
        show_pass_result=_optional_bool(row["show_pass_result"]),
        largada_s=row["largada_s"],
        show_clock=_optional_bool(row["show_clock"]),
        speed_mark_s=row["speed_mark_s"],
        result_mark_s=row["result_mark_s"],
        # "Vídeo geral" (LIVESTACK-74).
        general_video=bool(row["general_video"]),
        general_title=row["general_title"],
        general_second_line=row["general_second_line"],
        no_lower_third=bool(row["no_lower_third"]),
        clip_team_name=names.team,
        clip_school_name=names.school,
        reviewed_by=row["reviewed_by"],
        reviewed_at=from_db_time(row["reviewed_at"]),
        clip=clip,
        clip_versions=versions,
        # Does the newest clip still match the review? (LIVESTACK-43)
        clip_inputs=compare_newest_clip(connection, row) if versions else None,
        # "Ver clipe" (LIVESTACK-52): the newest clip's preview, or why none.
        clip_preview=preview_status(layout, connection, row, now or datetime.now(UTC)),
        # The official result of the passagem, from the latest fetch (LIVESTACK-47).
        pass_result=pass_result_for_job(connection, row),
        # The running clock: official time, toggle, what a render draws (LIVESTACK-48).
        pass_clock=clock,
        # The top speed under that clock (LIVESTACK-67).
        pass_speed=pass_speed_for_job(connection, row, clock),
        failure=failure,
        failed_from=JobState(row["failed_from"]) if row["failed_from"] else None,
        discarded_from=JobState(row["discarded_from"]) if row["discarded_from"] else None,
        discard_grace_ends_at=from_db_time(row["discard_grace_ends_at"]),
        # Discard after processing (LIVESTACK-90): must a discard be
        # acknowledged, and has the studio taken the clip out of its folder?
        clip_may_be_in_studio=clip_may_be_in_studio(connection, row["id"]),
        studio_withdrawal=studio_withdrawal_of(connection, row),
        # Held for review, and going back to an earlier version (LIVESTACK-92).
        hold_for_review=bool(row["hold_for_review"]),
        held_version=held["version"] if held is not None else None,
        roll_back_to_version=roll_back_to["version"] if roll_back_to is not None else None,
        kept_copy_return=kept_copy_return_of(connection, row, now or datetime.now(UTC)),
        # Duplicate videos (LIVESTACK-51 item 3).
        duplicate_of=row["duplicate_of"],
        duplicates=duplicates_of(connection, row["id"]),
        waiting_reason=row["waiting_reason"],
        # Waiting for the official result before rendering (LIVESTACK-62).
        result_hold_until=from_db_time(row["result_hold_until"]),
        result_wait_minutes=stored_result_wait_minutes(connection),
    )


def require_job_row(connection: sqlite3.Connection, job_id: str) -> sqlite3.Row:
    """The job's row, or a 404 not_found ApiError."""
    row = jobs_repo.get_job_row(connection, job_id)
    if row is None:
        raise not_found("job")
    return row


def load_job(
    connection: sqlite3.Connection, job_id: str, layout: VpsLayout, now: datetime | None = None
) -> Job:
    return job_from_row(connection, require_job_row(connection, job_id), layout, now)
