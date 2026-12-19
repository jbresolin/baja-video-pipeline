"""Tasks handed to workers by POST /workers/{id}/next and POST /jobs/{id}/claim.

The worker loop is: ask /next what to do → claim it (gets a lease) → do it
→ report the result (holder-confirm, proxy upload, clip upload or ACK),
or POST /jobs/{id}/failed if it cannot succeed.
Each task kind is its own model; the `kind` field tells them apart.
"""

from typing import Annotated, Literal

from pydantic import Field

from shared.models.common import (
    DEFAULT_MUSIC_REDUCE_DB,
    ByteCount,
    CarNumber,
    CropPosition,
    GeneralText,
    MusicReduceDb,
    PassNumber,
    PassResultText,
    ReadByClients,
    ReceivedByServer,
    RenderFeatureName,
    Rotation,
    Seconds,
    Sha256Hex,
)
from shared.models.enums import DeliveryRoute, Framing, MusicChoice, TaskKind
from shared.models.job import Lease
from shared.models.pass_abort import RenderAbort
from shared.models.pass_clock import RenderClock
from shared.models.pass_speed import RenderSpeed


class DownloadRawTask(ReadByClients):
    """Fetch a raw and become one of its holders.

    Every URL is absolute and ready to GET with Range. The VPS inbox is
    "http://<vps tailscale ip>:8080/inbox/<name>" (Caddy, send your bearer
    token); a peer is "http://<peer tailscale ip>:8710/raw/<job_id>".

    Read by clients: unknown fields are ignored.
    """

    kind: Literal[TaskKind.DOWNLOAD_RAW] = TaskKind.DOWNLOAD_RAW
    job_id: str
    sha256: Sha256Hex
    size_bytes: ByteCount
    # Where to download from first (the VPS inbox while it still has the raw).
    download_url: str
    # Other holders' file servers, to try in order if download_url fails.
    fallback_download_urls: list[str] = Field(default_factory=list)
    # The name to store the raw under on the worker's disk (LIVESTACK-41
    # item 12), e.g. "joao-guilherme-bresolin-20261104-232909-2f2510a3.mp4".
    # None for older jobs (and from older orchestrators): "<job_id><ext>".
    raw_file_name: str | None = None


class MakeProxyTask(ReadByClients):
    """Read by clients: unknown fields are ignored."""

    kind: Literal[TaskKind.MAKE_PROXY] = TaskKind.MAKE_PROXY
    job_id: str
    # The raw the worker already holds (it is a confirmed holder).
    raw_sha256: Sha256Hex
    proxy_upload_url: str
    thumbnail_upload_url: str
    # PUT the raw's ffprobe report here (ProbeReport JSON) before the proxy.
    # None from an orchestrator older than contract 1.2.0: skip it then.
    media_info_upload_url: str | None = None


class DeliveryPlan(ReadByClients):
    """How a process task should deliver its clip; decided by the orchestrator.

    "direct": a studio heartbeated in the last 45 s; push the clip to
    `studio_url` (and fall back to the outbox if that push fails).
    "outbox": no studio is online; upload straight to the outbox.
    The worker never works this out itself from GET /workers (design §17).

    Read by clients: unknown fields are ignored.
    """

    mode: DeliveryRoute
    # "http://<studio tailnet address>:8720/receive/<job_id>" for "direct";
    # None for "outbox".
    studio_url: str | None = None


class ProcessTask(ReadByClients):
    """Read by clients: unknown fields are ignored."""

    kind: Literal[TaskKind.PROCESS] = TaskKind.PROCESS
    job_id: str
    raw_sha256: Sha256Hex
    has_audio: bool
    low_res: bool
    cut_in_s: Seconds
    cut_out_s: Seconds
    # None only for a general video (LIVESTACK-74) without a prova; car
    # and passagem are None for every general video. Only sent to workers
    # that declared RenderFeature.GENERAL_VIDEO (0.9.0 and later read them
    # as optional; older ones would refuse the task).
    prova: str | None
    car_number: CarNumber | None
    # The name the overlay shows for the team: its full or short name, as
    # the admin chose on the Settings page (default short; LIVESTACK-42),
    # the other one when that is missing. None when the car is unknown.
    team_name: str | None
    # The school for the overlay's role pill. Despite the name, it is the
    # school's sigla ("UFMG", the default) or its full name, as chosen on
    # the Settings page; kept under this name so workers need no change.
    # None when unknown; the overlay then leaves it out.
    school_short: str | None = None
    passagem: PassNumber | None
    show_pass: bool
    # Where the studio stores the clip, e.g. "enduro/42/enduro-042-p3.mp4",
    # or "geral/20261201-1405-entrevista.mp4" for a general video (shared.layout).
    clip_relative_path: str
    # Fallback route if the direct push to the studio fails.
    outbox_upload_url: str
    delivery: DeliveryPlan
    # --- Render options (LIVESTACK-50). Absent from older orchestrators:
    # the defaults are what those meant (no turn, sound kept). ---
    # The reviewer's extra clockwise turn, on top of the file's own
    # rotation note ("Girar", for a phone whose note is wrong).
    rotation: Rotation = 0
    # How a picture that is not 16:9 after the turn fills 1920×1080
    # ("Enquadramento"). A 16:9 picture ignores it (shared.framing).
    framing: Framing = Framing.BLURRED
    # Framing.CROP only: where the 16:9 band sits.
    crop_position: CropPosition = 0.5
    # "Sem áudio": render the clip without a sound track.
    no_audio: bool = False
    # "Música" (LIVESTACK-87): what to do with background music. Anything
    # but "keep" is only sent to a worker that declared
    # RenderFeature.MUSIC_REMOVAL (its music pack is installed), and never
    # together with `no_audio` or for a raw without sound: the orchestrator
    # sends "keep" then. Absent from older orchestrators: keep.
    music: MusicChoice = MusicChoice.KEEP
    # "Reduzir" only: how far the music is turned down (the Settings value).
    music_reduce_db: MusicReduceDb = DEFAULT_MUSIC_REDUCE_DB
    # The official result of this passagem, ready to draw as the overlay's
    # third pill ("66 s · 4 cones → 86 s"; LIVESTACK-47). Built by the
    # orchestrator from the Baja results API; the worker never fetches.
    # None = no result pill (none published yet, the prova is not
    # configured, or the reviewer turned it off). Only sent to workers that
    # declared RenderFeature.PASS_RESULT.
    pass_result_text: PassResultText | None = None
    # Where the result pill appears, in raw-video seconds (LIVESTACK-75): for
    # a prova without a clock whose result is shown from the reviewer's
    # "Resultado" mark or for the last N seconds of the clip. From that frame
    # to the end of the clip, as the speed from its mark. None = on the whole
    # clip, as before. Only with a result text and never with a clock; only
    # sent to workers that declared RenderFeature.RESULT_FROM_TIME.
    pass_result_start_s: Seconds | None = None
    # The running clock (LIVESTACK-48): from the largada the reviewer marked,
    # counting up to the official time of the passagem and frozen there.
    # None = no clock (not configured for the prova, no largada, no
    # official time yet, or turned off). Only sent to workers that declared
    # RenderFeature.CLOCK.
    pass_clock: RenderClock | None = None
    # The top speed under the clock (LIVESTACK-67, "Aceleração e
    # Velocidade"): a second pill from the speed-trap mark to the end of the
    # clip. Only with a clock (pass_clock is then set too). None = no speed
    # pill. Only sent to workers that declared RenderFeature.SPEED.
    pass_speed: RenderSpeed | None = None
    # A run that was not completed (LIVESTACK-91): from `mark_s` on, the
    # abort text ("NÃO CONCLUIU") in the clock's place when `pass_clock` is
    # set (the clock then stops at the mark: its official_units is the
    # count there), else in the result line's place. Never with a result
    # line. None = a run like any other. Only sent to workers that declared
    # RenderFeature.ABORTED_RUN.
    pass_abort: RenderAbort | None = None
    # The render features (RenderFeature) this task needs. The orchestrator
    # offers it only to a worker that declared every one of them; empty =
    # any worker. For the record: a worker does not need to check it.
    required_render_features: list[RenderFeatureName] = Field(default_factory=list)
    # A general video (LIVESTACK-74, "Vídeo geral": an interview, several
    # cars on the track): no car chip, the title in the big pill and, in
    # the small one, the second line, else the prova, else nothing. With
    # `no_lower_third` ("Sem tarja") no lower third is drawn at all. Only
    # sent to workers that declared RenderFeature.GENERAL_VIDEO; never
    # with a result line, a clock or a speed.
    general_video: bool = False
    general_title: GeneralText | None = None
    general_second_line: GeneralText | None = None
    no_lower_third: bool = False
    # Where to upload a 480p preview of the finished clip (LIVESTACK-52),
    # chunked, without a lease, after the delivery, with the Clip-SHA256
    # header naming the clip it was made from. None = make no preview
    # (Settings "Gerar prévia dos clipes" is off, or an older orchestrator).
    # Workers that cannot make one ignore it (RenderFeature.CLIP_PREVIEW).
    preview_upload_url: str | None = None


class DeliverTask(ReadByClients):
    """Studio only: pull a clip from the VPS outbox.

    Read by clients: unknown fields are ignored.
    """

    kind: Literal[TaskKind.DELIVER] = TaskKind.DELIVER
    job_id: str
    # "http://<vps tailscale ip>:8080/outbox/<job_id>.mp4" (Caddy; send your token).
    download_url: str
    sha256: Sha256Hex
    size_bytes: ByteCount
    clip_relative_path: str


class ArchiveClipTask(ReadByClients):
    """Master only: keep a copy of one finished clip version in the archive folder.

    Lowest priority, after live work and raw backfill. If the master has
    the clip itself (it rendered it), it moves its own copy; otherwise it
    GETs the first URL that works: the rendering worker's file server
    ("http://<peer>:8710/clip/<job_id>?sha256=…", no token) or the VPS outbox
    (Caddy, send your token). Then POST /jobs/{id}/clip-archived.

    Read by clients: unknown fields are ignored.
    """

    kind: Literal[TaskKind.ARCHIVE_CLIP] = TaskKind.ARCHIVE_CLIP
    job_id: str
    version: int = Field(ge=1)
    sha256: Sha256Hex
    size_bytes: ByteCount
    # Where to store it under the archive folder (shared.layout.archive_relative_path).
    archive_relative_path: str
    # Sources in order; may be empty when the master itself holds the clip.
    download_urls: list[str] = Field(default_factory=list)


class UploadOriginalTask(ReadByClients):
    """A holder sends the raw to the VPS for a reviewer (LIVESTACK-41 item 15).

    The 480p proxy is too small to read a car number or judge a close
    finish, so the job page can ask for the original. The VPS no longer has
    it (it is transit only), so a holder uploads it, chunked and resumable
    like a clip, to `upload_url`; the VPS keeps it in originals/ for a day.
    The upload ends the lease. Never counts as a holder.

    Read by clients: unknown fields are ignored.
    """

    kind: Literal[TaskKind.UPLOAD_ORIGINAL] = TaskKind.UPLOAD_ORIGINAL
    job_id: str
    raw_sha256: Sha256Hex
    size_bytes: ByteCount
    # POST chunks here (Lease-Id header), like POST /jobs/{id}/clip.
    upload_url: str


class UploadClipTask(ReadByClients):
    """A PC that has a finished clip sends it to the VPS for "Baixar clipe" (LIVESTACK-52).

    Offered to the master when it archived that clip (or kept it), then to
    the worker that rendered it, and to the studio only as a last resort
    while it is not delivering. The worker looks the clip up by `sha256`:
    among its kept clips, then in the master's archive at
    `archive_relative_path`, then (the studio) in its clip folder at
    `studio_relative_path`, and uploads it, chunked and resumable like a
    clip, to `upload_url`. The upload ends the lease; the job never changes.

    Read by clients: unknown fields are ignored.
    """

    kind: Literal[TaskKind.UPLOAD_CLIP] = TaskKind.UPLOAD_CLIP
    job_id: str
    # Which rendering: 1, then 2 after a reprocess, ... (ClipVersion).
    version: int = Field(ge=1)
    sha256: Sha256Hex
    size_bytes: ByteCount
    # The master's archive path of this version (shared.layout.archive_relative_path).
    archive_relative_path: str
    # Where the studio stored it, relative to its clip root ("…-p3-v2.mp4").
    studio_relative_path: str
    # POST chunks here (Lease-Id header), like POST /jobs/{id}/clip.
    upload_url: str


# "Any one of the task models", picked by looking at the `kind` field.
Task = Annotated[
    DownloadRawTask
    | MakeProxyTask
    | ProcessTask
    | DeliverTask
    | ArchiveClipTask
    | UploadOriginalTask
    | UploadClipTask,
    Field(discriminator="kind"),
]


class NextTaskRequest(ReceivedByServer):
    """Body of POST /workers/{id}/next: which kinds the worker can take now.

    Design §5: at most one job per stage, so a worker that is already
    processing omits "process" from this list.

    Received by the orchestrator: unknown fields are refused.
    """

    accept_kinds: list[TaskKind] = Field(min_length=1)


class NextTaskResponse(ReadByClients):
    """An offer, not a reservation: the worker must claim it before working.

    If two workers receive the same offer, only the first claim wins; the
    other gets 409 already_claimed and simply asks /next again.

    Read by clients: unknown fields are ignored.
    """

    # None means "nothing for you right now".
    task: Task | None = None
    retry_after_s: int = Field(default=5, ge=0)


class ClaimRequest(ReceivedByServer):
    """Received by the orchestrator: unknown fields are refused."""

    task_kind: TaskKind


class ClaimResponse(ReadByClients):
    """Read by clients: unknown fields are ignored."""

    lease: Lease
    # The task again, with up-to-date details (e.g. cuts edited meanwhile).
    task: Task
