"""process: render the final clip from a held raw, then deliver it.

Render (docs/api.md §5, contract §30): trim to the reviewer's cuts, turn
and fit the picture into 1920×1080 (LIVESTACK-50: "Girar", and the
framing for a picture that is not 16:9, shared.framing), draw the overlay,
loudnorm (or no sound at all: "Sem áudio"), tone-map HDR. With "Música:
reduzir / remover" (LIVESTACK-87) the sound is first rebuilt without its
music by the optional music pack (worker.music_pack.clip_audio).

The overlay is drawn by the layout engine (LIVESTACK-80, design §49):
the task's fields become a data document (worker.overlay_data), the
vendored layout says how it looks and when each part is on
(worker.overlay_look): the lower third, the running clock with the top
speed under it from its mark, the result line from the clock's stop or
from its own moment. A general video (LIVESTACK-74) has the title's
lower third instead of a car's, or none at all ("Sem tarja"). Delivery is
in worker.tasks.clip_delivery (direct push to the studio, else the outbox).

Before delivering, the worker tells the orchestrator what the clip was
rendered from (PUT /jobs/{id}/render-inputs, LIVESTACK-43), so the review
UI can say when a clip on air no longer matches the review.

The finished clip waits in clips/<job_id>.mp4 next to a small JSON
"sidecar" naming the inputs it was rendered from. If the worker crashes
after rendering and is offered the same job again with the same inputs,
it skips the render and resumes the upload. A lost lease (the reviewer
changed the cut, or the lease expired) deletes the clip.

After the delivery, a 480p preview of the clip goes to the VPS when the
task asks for one (LIVESTACK-52, worker.tasks.clip_preview).

After a verified delivery the clip is *kept* (design §11 as amended:
processed clips are the archive) as clips/<clip name>.<job_id>.<sha256>.mp4
(e.g. enduro-042-p3.<job>.<sha>.mp4), until
the master has archived it (worker.clip_store).
"""

import json
import logging
import time
from pathlib import Path, PurePosixPath

from shared.framing import OUTPUT_HEIGHT, OUTPUT_WIDTH, FramePlan, plan_frame
from shared.hashing import sha256_of_file
from shared.media_probe import MediaInfo
from shared.models import (
    MeasurementKind,
    MusicChoice,
    ProcessTask,
    RenderInputsReport,
    ReportedAbort,
    ReportedClock,
    ReportedSpeed,
)
from worker.api_client import ApiError, OrchestratorUnreachableError
from worker.failures import TaskFailedError, probe_input
from worker.leases import ActiveLease, CancelToken, TaskCancelledError
from worker.music_pack.clip_audio import remove_work_folder
from worker.overlay_data import OverlayText
from worker.overlay_look import LOOK_VERSION, render_clip_overlay
from worker.tasks.clip_delivery import deliver_clip
from worker.tasks.clip_preview import send_clip_preview
from worker.tasks.environment import TaskEnvironment
from worker.tasks.process_music import rebuilt_audio_or_none

logger = logging.getLogger(__name__)


def run_process(
    env: TaskEnvironment, lease: ActiveLease, task: ProcessTask, cancel: CancelToken
) -> None:
    raw_path = env.storage.find_raw(task.job_id)
    if raw_path is None:
        # Our problem, not the job's: failure scope "worker" (worker.failures).
        raise TaskFailedError("the raw is not on this worker's disk")

    with env.storage.pin(task.job_id):
        try:
            clip_path = _reuse_or_render(env, task, raw_path, cancel)
            clip_sha256 = sha256_of_file(clip_path)
            report_render_inputs(env, lease, task, clip_sha256)
            deliver_clip(env, lease, task, clip_path, cancel, clip_sha256=clip_sha256)
        except TaskCancelledError as cancelled:
            if cancelled.lease_lost:
                # Docs §5: on lost, discard partial output. (After a
                # successful push "lost" means "done", which deliver_clip
                # handles itself without raising.)
                env.storage.delete_clip(task.job_id)
            raise
    clip_name = PurePosixPath(task.clip_relative_path).stem  # "enduro-042-p3" (item 12)
    kept_path = env.storage.clips.keep(clip_path, task.job_id, clip_sha256, clip_name)
    env.storage.delete_clip(task.job_id)  # only the sidecar is left by now
    # "Ver clipe" (LIVESTACK-52): after the delivery, never instead of it.
    send_clip_preview(env, task, kept_path, clip_sha256, cancel)


def render_inputs(task: ProcessTask) -> dict:
    """Everything that changes the rendered picture or sound."""
    fields = (
        "raw_sha256", "cut_in_s", "cut_out_s", "prova", "car_number",
        "team_name", "school_short", "passagem", "show_pass", "has_audio",
        "rotation", "framing", "crop_position", "no_audio",
        # "Música" (LIVESTACK-87): a changed choice renders again.
        "music",
        # The result line (LIVESTACK-47): a published or corrected result
        # renders again instead of reusing the clip without it.
        "pass_result_text",
        # Where it starts (LIVESTACK-75), likewise: a moved mark renders again.
        "pass_result_start_s",
        # The running clock (LIVESTACK-48), likewise.
        "pass_clock",
        # The top speed under it (LIVESTACK-67), likewise.
        "pass_speed",
        # The abort text of a run not completed (LIVESTACK-91), likewise.
        "pass_abort",
        # A general video's lower third (LIVESTACK-74), likewise.
        "general_video", "general_title", "general_second_line", "no_lower_third",
    )  # fmt: skip
    # As JSON values: the sidecar is a JSON file (the clock is an object).
    inputs = task.model_dump(mode="json", include=set(fields))
    # The reduce level only matters to a clip that reduces: a new Settings
    # value must not make "manter" and "remover" clips render again.
    if task.music == MusicChoice.REDUCE:
        inputs["music_reduce_db"] = task.music_reduce_db
    return inputs


def render_inputs_report(task: ProcessTask, clip_sha256: str) -> RenderInputsReport:
    """What the clip was rendered from, for the orchestrator (LIVESTACK-43).

    The task's values are what the render used (a reused clip matched them
    exactly, see _sidecar_matches), plus the look this worker draws
    (its layout and theme, worker.overlay_look.LOOK_VERSION).
    """
    overlay = overlay_text_for(task)
    return RenderInputsReport(
        clip_sha256=clip_sha256,
        raw_sha256=task.raw_sha256,
        cut_in_s=task.cut_in_s,
        cut_out_s=task.cut_out_s,
        prova=task.prova,
        car_number=task.car_number,
        passagem=task.passagem,
        show_pass=task.show_pass,
        overlay_team_name=overlay.team_name,
        overlay_school_name=overlay.school_short,
        overlay_theme_version=LOOK_VERSION,
        # The options as used; the orchestrator works out which ones showed.
        rotation=task.rotation,
        framing=task.framing,
        crop_position=task.crop_position,
        no_audio=task.no_audio,
        # "Música" as done (LIVESTACK-87): the task's choice, which is "keep"
        # for a clip without sound; the level only when it reduced.
        music=task.music,
        music_reduce_db=task.music_reduce_db if task.music == MusicChoice.REDUCE else None,
        # The result line as drawn: None when the clip has no result pill.
        pass_result_text=overlay.result_line(),
        # Where it started (LIVESTACK-75): None = the whole clip, or no pill.
        pass_result_start_s=drawn_result_start(task),
        pass_clock=(
            None if task.pass_clock is None else ReportedClock(**task.pass_clock.model_dump())
        ),
        # The speed as drawn: only under a clock (the layout places it on the clock).
        pass_speed=(
            None
            if task.pass_speed is None or task.pass_clock is None
            else ReportedSpeed(**task.pass_speed.model_dump())
        ),
        # The abort text as drawn (LIVESTACK-91): never on a general video.
        pass_abort=(
            None
            if overlay.abort is None or task.general_video
            else ReportedAbort(**overlay.abort.model_dump())
        ),
        # A general video as drawn (LIVESTACK-74): the task's values.
        general_video=task.general_video,
        general_title=task.general_title,
        general_second_line=task.general_second_line,
        no_lower_third=task.no_lower_third,
    )


def report_render_inputs(
    env: TaskEnvironment, lease: ActiveLease, task: ProcessTask, clip_sha256: str
) -> None:
    """Send the report before delivering; a refusal never stops the delivery.

    Without it the orchestrator keeps its own record of the task it handed
    out (an orchestrator older than contract 2.4.0 answers 404: fine too).
    """
    try:
        env.api.report_render_inputs(
            task.job_id, lease.lease_id, render_inputs_report(task, clip_sha256)
        )
    except (ApiError, OrchestratorUnreachableError) as error:
        logger.warning("render inputs not reported (%s); delivering anyway", error)


def overlay_text_for(task: ProcessTask) -> OverlayText:
    """What the clip overlay shows, straight from the orchestrator's task."""
    return OverlayText(
        prova=task.prova,
        car_number=task.car_number,
        team_name=task.team_name,
        passagem=task.passagem,
        show_pass=task.show_pass,
        school_short=task.school_short,
        pass_result=task.pass_result_text,
        result_start_s=drawn_result_start(task),
        clock=task.pass_clock,
        speed=task.pass_speed,
        abort=task.pass_abort,
        general_video=task.general_video,
        general_title=task.general_title,
        general_second_line=task.general_second_line,
        lower_third=draws_a_lower_third(task),
    )


def drawn_result_start(task: ProcessTask) -> float | None:
    """Where the result pill starts in this render (LIVESTACK-75); None = the whole clip.

    Only for a result line in a clip without a clock: with a clock the
    result comes in when the clock stops (the orchestrator never sends
    both), and without a line there is no pill to start.
    """
    has_line = bool(task.pass_result_text and task.pass_result_text.strip())
    if not has_line or task.pass_clock is not None:
        return None
    return task.pass_result_start_s


def draws_a_lower_third(task: ProcessTask) -> bool:
    """False only for a general video "Sem tarja" (LIVESTACK-74): no overlay at all.

    Framing, the turn, "Sem áudio" and the cuts still apply.
    """
    return not (task.general_video and task.no_lower_third)


def frame_plan_for(task: ProcessTask, info: MediaInfo) -> FramePlan:
    """How the picture is turned and fitted, from the raw as ffprobe sees it.

    The size that counts is the one players show (after the file's own
    rotation note); the task adds the reviewer's turn and framing. A 16:9
    result is rendered exactly as before LIVESTACK-50.
    """
    width, height = info.display_size or (OUTPUT_WIDTH, OUTPUT_HEIGHT)
    return plan_frame(
        width,
        height,
        rotation=task.rotation,
        framing=task.framing,
        crop_position=task.crop_position,
    )


def _sidecar_matches(sidecar_path: Path, task: ProcessTask) -> bool:
    if not sidecar_path.exists():
        return False
    try:
        return json.loads(sidecar_path.read_text(encoding="utf-8")) == render_inputs(task)
    except ValueError:
        return False  # a damaged sidecar: render again


def _reuse_or_render(
    env: TaskEnvironment, task: ProcessTask, raw_path: Path, cancel: CancelToken
) -> Path:
    clip_path = env.storage.clip_path(task.job_id)
    sidecar_path = env.storage.clip_sidecar_path(task.job_id)
    if clip_path.exists() and _sidecar_matches(sidecar_path, task):
        logger.info("reusing the clip rendered earlier with the same inputs")
        return clip_path
    env.storage.delete_clip(task.job_id)

    render_path = env.storage.tmp_path(f"{task.job_id}.render.mp4")
    # The WAVs of "Música: reduzir / remover" (worker.music_pack.clip_audio).
    music_work_folder = env.storage.tmp_path(f"{task.job_id}.music")
    started_at = time.monotonic()
    try:
        # Unreadable raw → scope "job"; a failing ffmpeg render
        # (MediaToolError) → scope "worker" (worker.failures).
        info = probe_input(env.media, raw_path)
        plan = frame_plan_for(task, info)
        # The overlay's pictures, saved next to the render as
        # <job id>.<layer name>.png: the lower third, and the clock, result
        # and speed pills when the clip has them (worker.overlay_look).
        overlay = render_clip_overlay(
            overlay_text_for(task),
            cut_in_s=task.cut_in_s,
            cut_out_s=task.cut_out_s,
            frame_width=OUTPUT_WIDTH,
            directory=render_path.parent,
            stem=task.job_id,
        )
        # "Música" (LIVESTACK-87): the clip's sound rebuilt without (or with
        # less of) its music, or None to use the raw's sound as always. A
        # failure here fails the task: never a clip with the music left in.
        rebuilt_audio = rebuilt_audio_or_none(env, task, info, raw_path, music_work_folder, cancel)
        env.media.render_final(
            raw_path,
            render_path,
            cut_in_s=task.cut_in_s,
            cut_out_s=task.cut_out_s,
            overlay=overlay,
            info=info,
            cancel=cancel,
            frame_plan=plan,
            keep_audio=not task.no_audio,
            replacement_audio=rebuilt_audio,
        )
        # Order matters for crash safety: the old sidecar is already gone,
        # so a crash between these two lines leaves a clip without a
        # sidecar, which is simply rendered again next time.
        render_path.replace(clip_path)
        sidecar_path.write_text(json.dumps(render_inputs(task)), encoding="utf-8")
    finally:
        render_path.unlink(missing_ok=True)
        remove_work_folder(music_work_folder)
        # Every overlay picture of this job, also after a failure half way.
        for overlay_picture in render_path.parent.glob(f"{task.job_id}.*.png"):
            overlay_picture.unlink(missing_ok=True)

    env.measurements.record(MeasurementKind.PROCESS, raw_path.stat().st_size, started_at)
    logger.info("clip rendered: %d bytes", clip_path.stat().st_size)
    return clip_path
