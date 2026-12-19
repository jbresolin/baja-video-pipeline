"""Assemble the contract routers into one FastAPI app (for its OpenAPI document)."""

from fastapi import FastAPI

from tools.openapi_contract import (
    routes_admin_catalog,
    routes_admin_operations,
    routes_admin_people,
    routes_auth,
    routes_intake_enrollment,
    routes_metrics,
    routes_review_delivery,
    routes_versions,
    routes_worker_loop,
)

# 2.0.0: reviewerBasic replaced by sessionBearer (POST /auth/login) and the
# admin routes added (admin page, LIVESTACK-37).
# 2.1.0: media info, quoted bot replies, restore, the clip archive and the
# worker's paused flag (first real video, LIVESTACK-38).
# 2.2.0: worker display name and host name, "Tornar master" with the role in
# heartbeats, the clip name choices (admin polish from real use, LIVESTACK-42).
# 2.3.0: shared_tailnet, readable file names, "Baixar original" with the
# upload_original task and the originals settings (LIVESTACK-41).
# 2.4.0: render inputs per clip version (PUT /jobs/{id}/render-inputs,
# Job.clip_inputs, ManifestEntry.clip_inputs, JobSummary.clip_outdated,
# GET /review/queue?outdated=true); a reprocess is delivered under its -vN
# name (edits after delivery, LIVESTACK-43). Answer schemas no longer say
# additionalProperties: false: clients ignore fields they do not know.
# 2.5.0: Job/JobSummary.recorded_at and recorded_at_source, IntakeSource.sent_at
# and received_at, the review queue in filming order, GET /review/car-videos
# (help reviewers number the passagens, LIVESTACK-45); the welcome message for
# new contacts (AdminSettings.welcome_message, CreateContactRequest.send_welcome
# → ContactCreated.welcome, POST /admin/contacts/{phone}/welcome,
# Contact.welcome_sent_at, ContactsResponse.welcome_message_set; LIVESTACK-44).
# 2.6.0: render options (LIVESTACK-50): Job.rotation/framing/crop_position/
# no_audio (also on ReviewUpdate and ProcessTask), Job.display_width/height and
# vertical, JobSummary.vertical, RenderInputs/RenderInputsReport options and
# their RenderInputField values; render features (WorkerCapabilities.
# render_features, HeartbeatRequest.render_features, ProcessTask.
# required_render_features); AdminSettings.vertical_video_message.
# Deploy the VPS first: an older orchestrator refuses the new heartbeat and
# render-inputs fields (the worker falls back for heartbeats).
# Also in 2.6.0, the sender's messages for the reviewer (GET /jobs/{id}/sender-messages,
# IntakeSource.caption, JobSummary.received_at and sender_message_count,
# AdminSettings.sender_messages_keep_days, IntakeResponse.message_stored; the
# webhook also reads messages.edited and messages.delete; LIVESTACK-49).
# 2.6.1: worker-read answers accept values a client does not know yet
# (HeartbeatResponse.lease_status values and role, JobStateResponse.state:
# the enum or any string), so an older worker can still read them (LIVESTACK-46).
# 2.7.0: official pass results in the overlay (LIVESTACK-47): ProcessTask.
# pass_result_text and the render feature "pass_result"; Job.show_pass_result
# (also on ReviewUpdate) and Job.pass_result; RenderInputs/RenderInputsReport.
# pass_result_text and RenderInputField "pass_result"; GET /admin/pass-results,
# PUT /admin/pass-results/config, POST /admin/pass-results/test. Deploy the
# VPS first: an older orchestrator refuses every render-inputs report of a
# 0.5.0 worker (it always carries the pass_result_text key, null or not); the
# worker logs it and delivers anyway, and the version keeps the claim snapshot.
# 2.8.0: the running clock in the overlay (LIVESTACK-48): ProcessTask.pass_clock
# (RenderClock) and the render feature "clock"; Job.largada_s, show_clock and
# pass_clock (PassClock); ReviewUpdate.largada_s, clear_largada and show_clock;
# RenderInputs.pass_clock, RenderInputsReport.pass_clock (ReportedClock) and
# RenderInputField "clock"; PassResultTestResponse.clock_*. Deploy the VPS
# first: an older orchestrator refuses every render-inputs report of a 0.6.0
# worker (it always carries the pass_clock key); the worker logs it and
# delivers anyway, and the version keeps the claim snapshot.
# 2.9.0: review fixes from the 2026-11-07 test (LIVESTACK-51): JobSummary.
# sender_phone and sender_display_name (the queue's "Enviado por" filter);
# duplicate videos: Job.duplicate_of and duplicates (DuplicateCopy),
# JobSummary.duplicate_of, AdminSettings.duplicate_video_message.
# Who has a job page open: PUT/DELETE /jobs/{id}/presence (JobPresenceResponse,
# PresentReviewer) and JobSummary.reviewing.
# One contact per phone: Contact.waiting_without_prova and
# UpdateContactRequest.apply_default_prova_to_waiting; a {phone} in the path
# may be written in any form (9th digit, +55).
# Only reviewer-facing answers changed; workers ignore them (§14).
# 2.10.0: clock polish (LIVESTACK-53): GET /jobs/{id}/pass-preview
# (PassPreview), the result line and the clock for values not saved yet.
# The clock's unit ("66,0 s", the configuration's clock.unit, default "s"):
# RenderClock.unit and ReportedClock.unit (null = recorded before 2.10.0,
# never compared), PassClock.unit, PassResultTestResponse.clock_unit.
# Render feature "clock_top_right" (installer 0.7.0): a render with a clock
# or a result line needs it, so an older worker never draws the old look. Deploy the VPS
# first: an older orchestrator refuses a report whose pass_clock carries
# `unit`; the worker logs it and delivers anyway.
# 2.11.0: watch and download the rendered clip (LIVESTACK-52). "Ver clipe":
# ProcessTask.preview_upload_url, POST /jobs/{id}/clip-preview (Clip-SHA256),
# Job.clip_preview and ManifestEntry.preview (ClipPreview, ClipPreviewState).
# "Baixar clipe": task kind upload_clip (UploadClipTask), GET/POST
# /jobs/{id}/clip-download (ClipDownload, ClipDownloadState), POST
# /jobs/{id}/clip-download-upload, GET/HEAD /requested-clips/{job_id}/{name}.
# AdminSettings.clip_previews_enabled, clip_download_keep_minutes,
# clip_download_unused_hours. Render features (worker abilities)
# "clip_preview" and "upload_clip" (installer 0.7.0). Deploy the VPS first:
# an older orchestrator answers 400 to a /next asking for upload_clip; the
# 0.7.0 worker leaves that kind out for 5 minutes, then asks again.
# 2.12.0: wait for the official result before rendering (LIVESTACK-62):
# ReviewUpdate.wait_for_result, Job.result_hold_until and result_wait_minutes,
# JobSummary.result_hold_until, POST /jobs/{id}/render-now ("Renderizar
# agora"), AdminSettings.result_wait_minutes. Orchestrator and review UI
# only: workers are never offered a held render and ignore the new fields.
# 2.13.0: the top speed under the clock (LIVESTACK-67, "Aceleração e
# Velocidade"): ProcessTask.pass_speed (RenderSpeed), Job.speed_mark_s and
# pass_speed (PassSpeed), PassPreview.pass_speed, ReviewUpdate.speed_mark_s
# and clear_speed_mark, RenderInputs.pass_speed, RenderInputsReport.pass_speed
# (ReportedSpeed), RenderInputField "speed", PassResultTestResponse.speed_*
# and PassResultsProvaStatus.speed_*. Render feature "speed" (installer
# 0.8.0). Deploy the VPS first: an older orchestrator refuses a 0.8.0
# worker's render-inputs report (it always carries the pass_speed key); the
# worker logs it and delivers anyway.
# 2.14.0: the top speed shown N seconds before the clip's end (LIVESTACK-68):
# PassSpeed.seconds_before_end and speed_start_s, PassResultTestResponse.
# speed_seconds_before_end; the configuration's speed.seconds_before_end
# (problem `more_than_and_at_most`, `wrong_type` expected `number`). The
# start goes into RenderSpeed.speed_mark_s, so the render task, the render
# feature and the worker are unchanged: VPS only, 0.8.0 workers draw it.
# 2.15.0: general videos, with no team or passagem (LIVESTACK-74, design
# §44). ReviewUpdate.general_video, general_title, general_second_line and
# no_lower_third; the same on Job, plus JobSummary.general_video and
# general_title, and ManifestEntry.general_video and general_title.
# ProcessTask.general_video, general_title, general_second_line and
# no_lower_third, and its prova, car_number and passagem may be null
# (only for a general video, only to workers that declared the new render
# feature "general_video", installer 0.9.0); RenderInputs and
# RenderInputsReport gain the four fields (the report's prova, car and
# passagem may be null), RenderInputField gains them too.
# ManifestEntry.prova, car_number and passagem may be null. Deploy the VPS
# first; general videos wait for a 0.9.0 PC until the PCs are updated.
# 2.16.0: Suspensão's passed / not passed line (LIVESTACK-73, design §43).
# PassResultProblem gains `not_a_verdict`; the configuration's `result`
# block may have `verdict` and `count` (problems `not_with_verdict` with
# `refused_key`, `count_needs_verdict`, `empty_verdict`, `same_verdict_word`
# with `word`). The line is still ProcessTask.pass_result_text: the render
# task, the render feature and the worker are unchanged; VPS only.
# 2.17.0: the result line from a mark or the clip's end (LIVESTACK-75,
# design §45). The configuration's `result` block may have
# `seconds_before_end` or `from_mark` (problems `not_both` with
# `refused_key` and `other_key`, `not_with_clock` with `refused_key`).
# Job.result_mark_s, ReviewUpdate.result_mark_s and clear_result_mark;
# PassResult.seconds_before_end, from_mark, result_mark_s and
# result_start_s; PassResultTestResponse.result_seconds_before_end and
# result_from_mark. ProcessTask.pass_result_start_s (only to workers that
# declared the new render feature "result_from_time", installer 0.10.0);
# RenderInputs and RenderInputsReport.pass_result_start_s, RenderInputField
# "result_start". Deploy the VPS first: an older orchestrator refuses a
# 0.10.0 worker's render-inputs report (it always carries the key); the
# worker logs it and delivers anyway.
# 2.18.0: the pass-results form on Settings (LIVESTACK-77, design §46):
# POST /admin/pass-results/check (PassResultsConfigCheckRequest/Response,
# PassResultsConfigProblem), GET /admin/pass-results/tables
# (ResultsTablesResponse, ResultsTableListing) and GET
# /admin/pass-results/tables/{resultado} (ResultsTableColumnsResponse,
# ResultsTableColumn). Admin only, nothing stored; workers unchanged.
# 2.19.0: the result from whichever column has a value (LIVESTACK-89,
# design §50). The configuration's `result` block may have `or`, a list of
# up to 3 alternatives (problems `no_alternatives`, `same_column` with
# `column`, `alternative_with_verdict`, `alternatives_not_with_clock` and
# `not_with_verdict` with `refused_key` "or", `too_many`).
# PassResultTestResponse.result_column. The line is still
# ProcessTask.pass_result_text: workers unchanged; VPS only.
# 2.20.0: discard after processing, and the clip withdrawn from the studio
# (LIVESTACK-90, design §51). Review action `discard` is also accepted from
# claimed, uploaded, delivered and done; ReviewUpdate.
# acknowledge_delivered_clip (422 validation_error naming the field when a
# clip may be in the studio and it is missing); `restore` of such a job
# goes to ready. Job.clip_may_be_in_studio and studio_withdrawal
# (StudioWithdrawal, StudioWithdrawalState). HeartbeatResponse.
# clips_to_withdraw (ClipToWithdraw), only to a studio that declared the
# new render feature "withdraw_clip" (installer 0.12.0); POST
# /jobs/{id}/clip-withdrawn (ClipWithdrawnRequest). Older workers are
# unchanged: the field is left out of their answers, and an older studio
# keeps the clip until it is updated (the job page says so).
# 2.21.0: WhatsApp through the gateway (LIVESTACK-83, design §52). Additive:
# SettingsStatus.whatsapp_gateway (WhatsAppGatewayStatus, null in direct
# mode), and POST /intake/evolution-webhook documents the X-Gateway-* headers
# the gateway adds (optional, logged only). The orchestrator's calls TO the
# gateway are not part of this contract: docs/whatsapp-gateway.md.
# 2.22.0: remove or reduce background music (LIVESTACK-87, design §53).
# "Música": ReviewUpdate.music and Job.music (MusicChoice keep / reduce /
# remove), ProcessTask.music and music_reduce_db, RenderInputs and
# RenderInputsReport.music and music_reduce_db, RenderInputField "music",
# AdminSettings.music_reduce_db (-18). Render feature "music_removal",
# declared only by a worker whose optional music pack is installed
# (installer 0.13.0). The pack: HeartbeatRequest.music_pack
# (MusicPackReport), HeartbeatResponse.music_pack_command
# (MusicPackCommand), Worker.music_pack (MusicPackStatus), POST
# /admin/workers/{id}/music-pack (MusicPackActionRequest). Deploy the VPS
# first: an older orchestrator refuses a 0.13.0 worker's heartbeat that
# carries `music_pack` (400); the worker sends the beat again without it
# and leaves it out for 5 minutes, as for `render_features`.
# 2.24.0: hold a version for review, and roll back to the previous one
# (LIVESTACK-92, design §55). ReviewUpdate.hold_for_review and
# Job.hold_for_review ("Marcar para revisão antes de publicar"): the render
# is offered with delivery "outbox" and its version is kept, not offered to
# the studio. Job.held_version, roll_back_to_version, kept_copy_return
# (KeptCopyReturn); ClipVersion.state (ClipVersionState held / published /
# removed), current, requested_by, held_at, published_at, published_by,
# delivered_at, removed_at, removed_by, removal (VersionRemoval),
# review_data_kept, studio_withdrawal; JobSummary.held_for_review and GET
# /review/queue?held=true. POST /jobs/{id}/publish-held-version,
# …/drop-held-version, …/roll-back-version (VersionActionRequest), error
# code kept_copy_missing. A version rolled back is withdrawn through
# HeartbeatResponse.clips_to_withdraw (unchanged shape, now also for a job
# that is not discarded); the version brought back reaches the outbox
# through an upload_clip task whose upload_url is POST
# /jobs/{id}/kept-clip-upload. Workers unchanged: VPS only.
CONTRACT_VERSION = "2.24.0"

DESCRIPTION = """\
Orchestrator API of the Baja video pipeline v2. Generated from
tools/openapi_contract (FastAPI stubs over shared.models); prose,
flows and the chunked upload protocol are in docs/api.md.
Do not edit this file by hand: run `uv run python tools/generate_openapi.py`.
"""


def build_contract_app() -> FastAPI:
    app = FastAPI(
        title="Baja video pipeline — orchestrator API",
        version=CONTRACT_VERSION,
        description=DESCRIPTION,
    )
    app.include_router(routes_intake_enrollment.router)
    app.include_router(routes_worker_loop.router)
    app.include_router(routes_review_delivery.router)
    app.include_router(routes_versions.router)
    app.include_router(routes_metrics.router)
    app.include_router(routes_auth.router)
    app.include_router(routes_admin_people.router)
    app.include_router(routes_admin_catalog.router)
    app.include_router(routes_admin_operations.router)
    return app
