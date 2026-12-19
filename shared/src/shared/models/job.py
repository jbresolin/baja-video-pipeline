"""The Job: one pass video, from WhatsApp intake to a clip on the studio box."""

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from shared.models.clip_versions import ClipVersionState, KeptCopyReturn, VersionRemoval
from shared.models.clip_withdrawal import StudioWithdrawal
from shared.models.common import (
    ByteCount,
    CarNumber,
    CropPosition,
    GeneralText,
    PassNumber,
    ReadByClients,
    Rotation,
    Seconds,
    Sha256Hex,
    utc_now,
)
from shared.models.enums import (
    ClipPreviewState,
    DeliveryRoute,
    Framing,
    HolderStatus,
    JobState,
    MusicChoice,
    ReceivedAs,
    RecordedAtSource,
    TaskKind,
)
from shared.models.pass_clock import PassClock
from shared.models.pass_results import PassResult
from shared.models.pass_speed import PassSpeed
from shared.models.render_inputs import ClipInputsComparison, RenderInputs


def check_cut_order(cut_in_s: float | None, cut_out_s: float | None) -> None:
    """Raise ValueError when both cuts are set and the out point is not after the in point."""
    if cut_in_s is not None and cut_out_s is not None and cut_out_s <= cut_in_s:
        raise ValueError(f"cut_out_s ({cut_out_s}) must be greater than cut_in_s ({cut_in_s})")


class Lease(ReadByClients):
    """Permission for one worker to do one task on one job until expires_at.

    Heartbeats (or /lease/renew) push expires_at forward. When it passes, the
    orchestrator drops the lease and the task can be handed to someone else.

    Read by clients: unknown fields are ignored.
    """

    lease_id: str
    job_id: str
    worker_id: str
    task_kind: TaskKind
    acquired_at: datetime
    expires_at: datetime


class Holder(ReadByClients):
    """A worker that has (or is fetching) a verified copy of the job's raw.

    Read by clients: unknown fields are ignored.
    """

    worker_id: str
    status: HolderStatus
    assigned_at: datetime
    confirmed_at: datetime | None = None


class IntakeSource(ReadByClients):
    """Where the raw came from. Kept for support and duplicate detection.

    Read by clients: unknown fields are ignored.
    """

    # WhatsApp message id (Evolution data.key.id). Used to ignore retries of
    # the same webhook. Test uploads get a generated id.
    message_id: str
    # Sender's WhatsApp id, e.g. "5511999999999@s.whatsapp.net".
    sender_jid: str | None = None
    # Sender's display name in WhatsApp (Evolution data.pushName).
    sender_name: str | None = None
    received_as: ReceivedAs
    original_filename: str | None = None
    mimetype: str | None = None
    # The raw's readable name on workers and for downloads (LIVESTACK-41
    # item 12), e.g. "joao-guilherme-bresolin-20261104-232909-2f2510a3.mp4":
    # sender, when the bot received it (São Paulo time), start of the job id.
    # None for jobs from before.
    raw_file_name: str | None = None
    # When the filmmaker sent it (WhatsApp messageTimestamp) and when the bot
    # got the webhook (LIVESTACK-45). None for jobs from before (sent_at) and
    # for messages without a timestamp.
    sent_at: datetime | None = None
    received_at: datetime | None = None
    # The text the filmmaker typed with the video (WhatsApp caption), e.g.
    # "carro 42, segunda passagem" (LIVESTACK-49). None without one, and
    # for jobs from before.
    caption: str | None = None


class ClipInfo(ReadByClients):
    """The finished, rendered clip (the current version).

    Read by clients: unknown fields are ignored.
    """

    sha256: Sha256Hex
    size_bytes: ByteCount
    # Path on the studio box relative to its clip root, e.g. "enduro/42/3.mp4".
    relative_path: str
    route: DeliveryRoute
    rendered_by_worker_id: str
    delivered_at: datetime | None = None
    # 1 for the first rendering, 2 after a reprocess, ... (ClipVersion).
    version: int = Field(default=1, ge=1)
    # True while the VPS outbox still has a copy (studio offline, or not yet
    # archived by the master): the review UI offers it for download at
    # download_url ("/clip-downloads/<job_id>.mp4", relative to the public
    # base URL, reviewer auth like proxies). None when not in the outbox.
    in_outbox: bool = False
    download_url: str | None = None
    # The name a download should get, e.g. "enduro-042-p3.mp4" or
    # "enduro-042-p3-v2.mp4" (shared.layout, LIVESTACK-41 item 12).
    download_file_name: str | None = None


class ClipPreview(ReadByClients):
    """The small preview of the newest clip, to watch in the browser (LIVESTACK-52).

    Made by the worker that rendered the clip, 480p like the review proxies,
    and replaced by the next version's preview after a reprocess (older
    versions keep none). `state` says why there is none when `url` is None.

    Read by clients: unknown fields are ignored.
    """

    state: ClipPreviewState
    # Relative to the public base URL, e.g. "/previews/<job_id>.<clip sha256>.mp4"
    # (signed-in users only, like proxies); only when "ready".
    url: str | None = None
    # The clip version it shows: 1, then 2 after a reprocess, ...
    version: int | None = Field(default=None, ge=1)
    size_bytes: ByteCount | None = None


class ClipVersion(ReadByClients):
    """One rendering of a job's clip. Reprocessing adds a version; none is replaced.

    Read by clients: unknown fields are ignored.
    """

    version: int = Field(ge=1)
    sha256: Sha256Hex
    size_bytes: ByteCount
    # Box path at render time, e.g. "enduro/42/3.mp4".
    relative_path: str
    # Path in the master's archive folder: "enduro/42/3.mp4", "enduro/42/3.v2.mp4".
    archive_relative_path: str
    rendered_by_worker_id: str | None = None
    rendered_at: datetime
    # When the master confirmed its archive copy (sha256 checked); None until then.
    archived_at: datetime | None = None
    # What this version was rendered from (LIVESTACK-43); None for clips
    # rendered before the orchestrator recorded it.
    render_inputs: RenderInputs | None = None
    # Where this version stands (LIVESTACK-92): held for review, published
    # (offered to the studio) or removed. "published" from an older orchestrator.
    state: ClipVersionState = ClipVersionState.PUBLISHED
    # True for the version the job's clip is now (Job.clip). At most one.
    current: bool = False
    # The reviewer whose "Pronto" or "Salvar e reprocessar" asked for this
    # rendering; None for versions rendered before LIVESTACK-92.
    requested_by: str | None = None
    # Held for review: since when. None for a version that was never held.
    held_at: datetime | None = None
    # A held version's "Publicar": when and by whom.
    published_at: datetime | None = None
    published_by: str | None = None
    # When the studio last acknowledged this version (it may be delivered
    # again after a roll back). None until then, and for older versions
    # whose delivery was not recorded per version.
    delivered_at: datetime | None = None
    # Removed ("Descartar esta versão", "Voltar para a versão anterior"):
    # when, by whom and how. The version stays in the history.
    removed_at: datetime | None = None
    removed_by: str | None = None
    removal: VersionRemoval | None = None
    # True when the review data that produced this version was recorded
    # (every version rendered from LIVESTACK-92 on): "Voltar" to it puts the
    # review back as it was. False for older versions: the page says the
    # review data could not be restored.
    review_data_kept: bool = False
    # A version removed after it was published: how far the studio got in
    # withdrawing it (design §51's mechanism). None when nothing is asked.
    studio_withdrawal: StudioWithdrawal | None = None


class ProbeReport(ReadByClients):
    """PUT /jobs/{id}/media-info body, stored as Job.media_info.

    The raw's full ffprobe answer (`-show_format -show_streams`, see
    shared.media_probe.build_probe_command), as the first holder read it
    while making the proxy, minus location tags: shared.media_details.
    strip_location_tags removes every GPS/location tag and the worker
    (and again the orchestrator) only keeps `location_present`. The inner
    dicts are ffprobe's own and are kept as they are (any keys).

    Read by clients: unknown fields are ignored. The orchestrator also receives
    it (PUT /jobs/{id}/media-info); clients reading Job.media_info win.
    """

    # ffprobe's "format" object: container, duration, size, bit_rate, tags.
    format: dict[str, Any] = Field(default_factory=dict)
    # ffprobe's "streams" list: one object per video/audio/data stream.
    streams: list[dict[str, Any]] = Field(default_factory=list)
    # True when the file had GPS/location tags (removed before sending).
    location_present: bool = False


class DuplicateCopy(ReadByClients):
    """Another job with the same video, listed on the first job (LIVESTACK-51 item 3).

    Read by clients: unknown fields are ignored.
    """

    job_id: str
    state: JobState
    # Who sent this copy: the name on Admin → Contatos, else the WhatsApp
    # profile name; None for a test upload.
    sender_name: str | None = None
    received_at: datetime | None = None


class JobFailure(ReadByClients):
    """The last unrecoverable error a worker reported (POST /jobs/{id}/failed).

    Read by clients: unknown fields are ignored.
    """

    worker_id: str
    task_kind: TaskKind
    # The worker's own words, e.g. the last lines of ffmpeg's error output.
    message: str
    exit_code: int | None = None
    failed_at: datetime


class Job(ReadByClients):
    """Full job record, as returned by GET /jobs/{id}.

    Read by clients: unknown fields are ignored.
    """

    id: str
    state: JobState
    # The review version: goes up by one only when a reviewer changes the job
    # (any PATCH /review action). Machine activity (holders, proxy, leases)
    # never bumps it. PATCH /review must send the version it saw, so two
    # reviewers cannot silently overwrite each other (docs/api.md §4).
    version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    source: IntakeSource
    # True when the file arrived as a recompressed WhatsApp video (design §3).
    low_res: bool = False
    # When the video was filmed (LIVESTACK-45): the raw's creation_time when
    # plausible (not after the bot received it, not more than 7 days
    # before), else the WhatsApp send time, else the time received. The
    # review queue and the "other videos of this car" panel sort by it.
    # `recorded_at_source` says which: only "metadata" is exact. None only
    # from an orchestrator older than this.
    recorded_at: datetime | None = None
    recorded_at_source: RecordedAtSource | None = None

    # --- The raw file ---
    sha256: Sha256Hex
    size_bytes: ByteCount
    # Filled in by the first holder (ffprobe) when it confirms the download.
    duration_s: Seconds | None = None
    has_audio: bool | None = None
    # The raw's ffprobe report (container, codecs, device tags), sent by the
    # first holder with the proxy (PUT /jobs/{id}/media-info). None until then.
    media_info: ProbeReport | None = None
    # Frames per second of the proxy (= the raw's, the proxy keeps a constant
    # frame rate). Reported with the proxy upload; the review UI steps one
    # frame with it and falls back to 30 while it is None.
    frame_rate: float | None = Field(default=None, gt=0)
    # The picture as players show it, after the file's own rotation note
    # (LIVESTACK-50), from the media-info report: 1080×1920 for a phone
    # filmed upright. None until the report arrives.
    display_width: int | None = Field(default=None, ge=1)
    display_height: int | None = Field(default=None, ge=1)
    # Taller than wide after the reviewer's "Girar" too (`rotation`); None
    # while the size is unknown. The queue marks these, the job page says so.
    vertical: bool | None = None
    # True while the VPS inbox still has a copy (until two holders confirm,
    # or the job is discarded).
    raw_on_vps: bool = True
    holders: list[Holder] = Field(default_factory=list)
    # Active leases on this job (several download_raw leases can coexist).
    leases: list[Lease] = Field(default_factory=list)

    # --- Proxy for review (served statically by Caddy) ---
    proxy_available: bool = False
    proxy_url: str | None = None
    thumbnail_url: str | None = None

    # --- Review fields (design §6) ---
    prova: str | None = None
    car_number: CarNumber | None = None
    # Team name from the teams table (results API) by car number, copied at review.
    team_name: str | None = None
    passagem: PassNumber | None = None
    # Whether the overlay shows the pass number.
    show_pass: bool = True
    cut_in_s: Seconds | None = None
    cut_out_s: Seconds | None = None
    # --- Render options (LIVESTACK-50), saved with the review. ---
    # "Girar": the reviewer's extra clockwise turn.
    rotation: Rotation = 0
    # "Enquadramento": how a picture that is not 16:9 fills the clip.
    framing: Framing = Framing.BLURRED
    # Framing.CROP: where the 16:9 band sits (0 top/left … 1 bottom/right).
    crop_position: CropPosition = 0.5
    # "Sem áudio": the clip goes out without sound.
    no_audio: bool = False
    # "Música" (LIVESTACK-87): keep, reduce or remove the background music.
    # "Sem áudio" wins over it: with no sound there is nothing to separate.
    music: MusicChoice = MusicChoice.KEEP
    # "Mostrar resultado da passagem" (LIVESTACK-47) as the reviewer set it;
    # None = never set, so the prova's `show_by_default` applies
    # (`pass_result.show` is the value in force).
    show_pass_result: bool | None = None
    # The running clock (LIVESTACK-48): the largada the reviewer marked, in
    # raw-video seconds (None = not marked), and "Mostrar cronômetro" as set
    # (None = never set: the prova's `show_by_default`).
    largada_s: Seconds | None = None
    show_clock: bool | None = None
    # The top speed under the clock (LIVESTACK-67): where the car crosses
    # the speed trap, in raw-video seconds (None = not marked, no speed pill).
    speed_mark_s: Seconds | None = None
    # The result line from a moment (LIVESTACK-75): where the reviewer marked
    # the car crossing the line or getting stuck ("Resultado"), in raw-video
    # seconds. Used only by a prova whose result has `from_mark`; None = not
    # marked, so the result is on the whole clip (`pass_result.result_start_s`).
    result_mark_s: Seconds | None = None
    # "Vídeo geral" (LIVESTACK-74): a video about no one car (an interview,
    # several cars on the track). Car and passagem are then None, the prova
    # is optional, results and the clock never apply, and the clip's lower
    # third is `general_title` (required for "Pronto" unless
    # `no_lower_third`) over `general_second_line` (else the prova).
    # "Sem tarja" (`no_lower_third`): no lower third at all. The three
    # general fields are kept when the box is unticked, and only used while
    # it is ticked.
    general_video: bool = False
    general_title: GeneralText | None = None
    general_second_line: GeneralText | None = None
    no_lower_third: bool = False
    # The team and school as a render would draw them now (the Settings'
    # name choices applied; ProcessTask.team_name and school_short), for the
    # job page's overlay preview (LIVESTACK-48). None = left out (unknown).
    clip_team_name: str | None = None
    clip_school_name: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None

    # --- Output ---
    clip: ClipInfo | None = None
    # Every rendering ever made, oldest first, with its archive status.
    clip_versions: list[ClipVersion] = Field(default_factory=list)
    # The newest clip version's render inputs next to what a render would
    # use now (LIVESTACK-43). `changed` not empty = the clip is out of date
    # and only a reprocess fixes it. None without a clip version, for a
    # version rendered before inputs were recorded, and for a discarded job.
    clip_inputs: ClipInputsComparison | None = None
    # The newest clip's preview, or why there is none ("Ver clipe",
    # LIVESTACK-52); None while the job has no clip.
    clip_preview: ClipPreview | None = None
    # The official result of the passagem from the results API (LIVESTACK-47):
    # the text the overlay would show now, or why there is none. None from
    # an orchestrator older than this.
    pass_result: PassResult | None = None
    # The running clock: the official time, the toggle in force and what a
    # render would draw now (LIVESTACK-48). None from an older orchestrator.
    pass_clock: PassClock | None = None
    # The top speed under the clock: the official speed, the mark and what a
    # render would draw now (LIVESTACK-67). None from an older orchestrator.
    pass_speed: PassSpeed | None = None
    # Set when a worker reported a failure; shown to the reviewer, who then
    # chooses retry or discard. Cleared by "retry".
    failure: JobFailure | None = None
    # While state is "failed": the state the job failed from (received,
    # proxy_ready or claimed). "retry" returns it there (claimed → ready).
    # None in every other state.
    failed_from: JobState | None = None
    # While state is "discarded": the state it was discarded from. "restore"
    # returns it there, except after processing (claimed, uploaded,
    # delivered, done): then it goes to ready, to be rendered and delivered
    # again (shared.state_machine.restore_target_for, LIVESTACK-90).
    discarded_from: JobState | None = None
    # While state is "discarded": until when holders keep the raw (and the
    # VPS its inbox copy). Restore always works before this; after it, only
    # while a holder still has the raw (RAW_UNAVAILABLE otherwise).
    discard_grace_ends_at: datetime | None = None
    # True when a version of this job's clip reached the studio or its way
    # there (the job has a clip version). A discard must then carry
    # ReviewUpdate.acknowledge_delivered_clip, and the job page asks first
    # (LIVESTACK-90). False from an orchestrator older than this.
    clip_may_be_in_studio: bool = False
    # While state is "discarded" and a clip had to be taken back from the
    # studio: how far that got. None otherwise (nothing was ever delivered,
    # or the job is not discarded).
    studio_withdrawal: StudioWithdrawal | None = None
    # "Marcar para revisão antes de publicar" (LIVESTACK-92), as last saved
    # with "Pronto" or "Salvar e reprocessar": every rendering of this job
    # is kept for review instead of being sent to the studio.
    hold_for_review: bool = False
    # The version waiting for "Publicar" (the current clip, held); None
    # when there is none. The job's state is then "uploaded".
    held_version: int | None = Field(default=None, ge=1)
    # The version "Voltar para a versão anterior" would bring back; None
    # when the action is not offered (one version left, a held version, a
    # job being rendered or not processed).
    roll_back_to_version: int | None = Field(default=None, ge=1)
    # The current version's kept copy on its way back to the VPS before the
    # studio can take it (after a roll back); None otherwise.
    kept_copy_return: KeptCopyReturn | None = None
    # Duplicate videos (LIVESTACK-51 item 3). A raw with the same SHA-256
    # as an earlier job that is not discarded is a copy: intake discards it
    # at once (it can be restored like any discard). `duplicate_of` is that
    # first job's id (kept after a restore); `duplicates` lists, on the
    # first job, every copy received since, oldest first.
    duplicate_of: str | None = None
    duplicates: list[DuplicateCopy] = Field(default_factory=list)
    # Human-readable reason the job is stuck, shown in the review UI,
    # e.g. "waiting for a holder to come back online". None when not stuck.
    waiting_reason: str | None = None
    # Wait for the official result (LIVESTACK-62). While set, the job is
    # `ready` but its render is offered to no worker until the result of
    # the passagem (and, with a running clock, its official time) is
    # fetched, a reviewer chooses "Renderizar agora", or this moment
    # passes; then it is cleared. None for every job not held.
    result_hold_until: datetime | None = None
    # The Settings' "Esperar o resultado oficial por até N minutos": how long
    # "Pronto" (or "Salvar e reprocessar") with the box ticked would hold a
    # render now. The job page's checkbox label. None from an older orchestrator.
    result_wait_minutes: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _cuts_in_order(self) -> "Job":
        check_cut_order(self.cut_in_s, self.cut_out_s)
        return self


class PresentReviewer(ReadByClients):
    """A reviewer with a job page open now (LIVESTACK-51 item 1).

    Read by clients: unknown fields are ignored.
    """

    # The signed-in user's name (Admin → Usuários).
    username: str
    # When their first ping for this job arrived.
    since: datetime


class JobSummary(ReadByClients):
    """The slice of a Job shown in lists (review queue, fleet view).

    Read by clients: unknown fields are ignored.
    """

    id: str
    state: JobState
    version: int
    created_at: datetime
    low_res: bool
    sender_name: str | None
    # When it was filmed, and how sure that is (Job.recorded_at). None only
    # from an orchestrator older than LIVESTACK-45.
    recorded_at: datetime | None = None
    recorded_at_source: RecordedAtSource | None = None
    # When the bot got it (IntakeSource.received_at, LIVESTACK-49).
    received_at: datetime | None = None
    # How many messages the job page's "Mensagens de <remetente>" section
    # lists (caption, replies, after and before this video; LIVESTACK-49).
    # Filled in by GET /review/queue and GET /review/car-videos only; 0 elsewhere.
    sender_message_count: int = Field(default=0, ge=0)
    size_bytes: ByteCount
    duration_s: Seconds | None
    proxy_available: bool
    proxy_url: str | None
    thumbnail_url: str | None
    prova: str | None
    car_number: CarNumber | None
    passagem: PassNumber | None
    # A general video (Job.general_video, LIVESTACK-74): lists show its title
    # instead of a car and a passagem.
    general_video: bool = False
    general_title: str | None = None
    waiting_reason: str | None
    # The worker's error message when state is "failed", else None.
    failure_message: str | None
    # Where a reviewer can download the clip while the VPS outbox has it
    # (ClipInfo.download_url), else None.
    clip_download_url: str | None = None
    # True when the newest clip no longer matches the review (Job.clip_inputs).
    clip_outdated: bool = False
    # Taller than wide (Job.vertical); None while the size is unknown.
    vertical: bool | None = None
    # Who sent it, for the queue's "Enviado por" filter (LIVESTACK-51): the
    # contact's number (digits, the key of Admin → Contatos) and the name the
    # admin gave that contact, else the WhatsApp profile name. Filled in by
    # GET /review/queue only; None for test uploads.
    sender_phone: str | None = None
    sender_display_name: str | None = None
    # A copy of this job's video (Job.duplicate_of, LIVESTACK-51): the queue
    # marks it "duplicado".
    duplicate_of: str | None = None
    # Until when the render waits for the official result (Job.result_hold_until,
    # LIVESTACK-62): the queue shows "⏳ aguardando resultado". None when not held.
    result_hold_until: datetime | None = None
    # The clip is held for review, waiting for "Publicar" (Job.held_version,
    # LIVESTACK-92): the queue marks it and can list only those.
    held_for_review: bool = False
    # Who has this job's page open now, first arrived first (LIVESTACK-51):
    # the queue shows "👤 Alessander" so people pick another video. Filled
    # in by GET /review/queue only; nothing is locked.
    reviewing: list[PresentReviewer] = Field(default_factory=list)

    @classmethod
    def from_job(cls, job: Job) -> "JobSummary":
        return cls(
            id=job.id,
            state=job.state,
            version=job.version,
            created_at=job.created_at,
            low_res=job.low_res,
            sender_name=job.source.sender_name,
            recorded_at=job.recorded_at,
            recorded_at_source=job.recorded_at_source,
            received_at=job.source.received_at,
            size_bytes=job.size_bytes,
            duration_s=job.duration_s,
            proxy_available=job.proxy_available,
            proxy_url=job.proxy_url,
            thumbnail_url=job.thumbnail_url,
            prova=job.prova,
            car_number=job.car_number,
            passagem=job.passagem,
            general_video=job.general_video,
            general_title=job.general_title,
            waiting_reason=job.waiting_reason,
            failure_message=job.failure.message if job.failure else None,
            clip_download_url=job.clip.download_url if job.clip else None,
            clip_outdated=bool(job.clip_inputs and job.clip_inputs.changed),
            vertical=job.vertical,
            duplicate_of=job.duplicate_of,
            result_hold_until=job.result_hold_until,
            held_for_review=job.held_version is not None,
        )
