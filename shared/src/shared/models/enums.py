"""Every fixed list of values used in the API.

They are StrEnums, so each member *is* a string: JobState.READY == "ready".
That keeps JSON and the SQLite database human-readable.
"""

from enum import StrEnum


class JobState(StrEnum):
    """Where a job is in its life (design §4). Order of the happy path:

    received → proxy_ready → awaiting_review → ready → claimed → uploaded
    → delivered → done
    """

    # The raw is in the VPS inbox and its SHA-256 is known. Holders download it.
    RECEIVED = "received"
    # A holder uploaded the 480p proxy. The orchestrator moves the job on to
    # awaiting_review straight away; the state exists so the step is visible
    # in history and so a proxy upload is a distinct, testable event.
    PROXY_READY = "proxy_ready"
    # In the review queue: a human must set the cut and the fields.
    AWAITING_REVIEW = "awaiting_review"
    # Reviewed; waiting for a holder to claim the processing.
    READY = "ready"
    # A holder is rendering the final clip under a lease.
    CLAIMED = "claimed"
    # The finished clip left the worker: it is in the VPS outbox (fallback
    # route) or was pushed straight to the studio (direct route).
    UPLOADED = "uploaded"
    # The studio box acknowledged a verified copy of the clip.
    DELIVERED = "delivered"
    # Cleanup after delivery finished (outbox copy deleted). Nothing left to do.
    DONE = "done"
    # A reviewer dropped a junk or accidental video. Final: nothing more
    # happens, and holders may delete their copy of the raw.
    DISCARDED = "discarded"
    # A worker reported an unrecoverable error (corrupt file, ffmpeg exit)
    # from received, proxy_ready or claimed; Job.failed_from says which.
    # Waits for a reviewer to choose retry (back there) or discard.
    FAILED = "failed"


class WorkerRole(StrEnum):
    # João's desktop: always one of the two holders of every raw.
    MASTER = "master"
    # Volunteer PCs: hold raws, make proxies, render clips.
    WORKER = "worker"
    # The streaming PC: never holds raws, receives finished clips.
    STUDIO = "studio"


class TaskKind(StrEnum):
    """The kinds of work /workers/{id}/next can hand out."""

    # Fetch a raw (from the VPS or a peer), verify its hash, become a holder.
    DOWNLOAD_RAW = "download_raw"
    # Render the 480p proxy and thumbnail from a held raw and upload them.
    MAKE_PROXY = "make_proxy"
    # Render the final clip (trim + overlay + loudnorm) and deliver it.
    PROCESS = "process"
    # Studio only: pull a clip from the VPS outbox, verify it, store it, ACK.
    DELIVER = "deliver"
    # Master only: copy a finished clip (any version) into its archive
    # folder, from the worker that rendered it or the VPS outbox.
    ARCHIVE_CLIP = "archive_clip"
    # A holder uploads the raw to the VPS's originals/ folder because a
    # reviewer asked for the original on the job page (LIVESTACK-41 item 15).
    UPLOAD_ORIGINAL = "upload_original"
    # A PC that has the finished clip (the master's archive, the worker that
    # rendered it, the studio as a last resort) uploads it to the VPS's
    # requested_clips/ folder for "Baixar clipe" (LIVESTACK-52).
    UPLOAD_CLIP = "upload_clip"


class ClipDownloadState(StrEnum):
    """Where a reviewer's "Baixar clipe" stands (GET/POST /jobs/{id}/clip-download)."""

    # Nobody asked yet (or the copy was deleted): the button only asks.
    NOT_REQUESTED = "not_requested"
    # Asked; a PC that has the clip is online and was offered the upload.
    PREPARING = "preparing"
    # On the VPS: download_url works now.
    READY = "ready"
    # Asked, but no PC that has the clip (and can upload it) is online now.
    NO_SOURCE_ONLINE = "no_source_online"


class ClipPreviewState(StrEnum):
    """Whether the newest clip has a small preview to watch ("Ver clipe", LIVESTACK-52)."""

    # The preview is on the VPS: ClipPreview.url plays it.
    READY = "ready"
    # The worker that rendered the clip is making or sending it (minutes at most).
    MAKING = "making"
    # "Gerar prévia dos clipes" was off when the clip was rendered.
    SWITCHED_OFF = "switched_off"
    # The worker that rendered the clip runs a version that makes no previews.
    OLDER_WORKER = "older_worker"
    # Deleted to free the VPS disk (like proxies).
    EVICTED = "evicted"
    # None arrived: rendered before previews existed, or the worker failed.
    MISSING = "missing"


class OriginalState(StrEnum):
    """Where a reviewer's "Baixar original" stands (GET/POST /jobs/{id}/original)."""

    # Nobody asked yet (or the copy expired): the button only asks.
    NOT_REQUESTED = "not_requested"
    # Asked; a holder is online and was offered the upload.
    PREPARING = "preparing"
    # On the VPS: download_url works now.
    READY = "ready"
    # Asked, but no worker that holds the raw is online right now.
    NO_HOLDER_ONLINE = "no_holder_online"


class HolderStatus(StrEnum):
    # The orchestrator picked this worker as a holder; the download is running.
    ASSIGNED = "assigned"
    # The worker has the raw on disk and its SHA-256 matched.
    CONFIRMED = "confirmed"


class ReceivedAs(StrEnum):
    """How the raw reached the Baja Bot."""

    # Sent as a WhatsApp *document*: original quality.
    DOCUMENT = "document"
    # Sent as a WhatsApp *video*: recompressed, so the job is flagged low_res.
    VIDEO = "video"
    # Uploaded through the dev-only test endpoint.
    TEST_UPLOAD = "test_upload"


class RecordedAtSource(StrEnum):
    """Where Job.recorded_at (when the video was filmed) came from (LIVESTACK-45)."""

    # The raw's own creation_time (ffprobe), plausible: exact.
    METADATA = "metadata"
    # When the filmmaker sent it on WhatsApp: only a hint (filmed before that).
    WHATSAPP = "whatsapp"
    # When the bot received it: the last resort, also only a hint.
    RECEIVED = "received"


class SenderMessageKind(StrEnum):
    """What a filmmaker's message was (LIVESTACK-49). Only text and captions
    are kept; for the rest the job page just says "(áudio)", "(imagem)"."""

    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    STICKER = "sticker"
    LOCATION = "location"
    CONTACT = "contact"
    # Anything else WhatsApp can carry (a poll, a button answer, ...).
    OTHER = "other"


class SenderMessageRole(StrEnum):
    """Why a message is listed in a video's "Mensagens de <remetente>" section."""

    # The video's own caption (it came with the video).
    CAPTION = "caption"
    # A message that quotes this video, whenever it was sent.
    REPLY = "reply"
    # Received after this video and before the sender's next one.
    AFTER = "after"
    # Received after the sender's previous video and before this one.
    BEFORE = "before"


class ReviewAction(StrEnum):
    """What a PATCH /jobs/{id}/review should do besides storing the fields."""

    # Store the fields and cuts; do not change state (work in progress).
    SAVE = "save"
    # Store and move awaiting_review → ready (all fields and cuts required).
    READY = "ready"
    # Store and send an already processed job back to ready (cut changed).
    REPROCESS = "reprocess"
    # Drop the job (→ discarded), from awaiting_review, ready or failed, and
    # since LIVESTACK-90 also after processing (claimed, uploaded, delivered,
    # done). When a clip may be in the studio, the request must carry
    # ReviewUpdate.acknowledge_delivered_clip.
    DISCARD = "discard"
    # Try again after a worker failure (failed → Job.failed_from; claimed → ready).
    RETRY = "retry"
    # Undo a discard (discarded → Job.discarded_from; → ready when it was
    # discarded after processing). Always works within the discard grace
    # period; after it only while a raw copy is left.
    RESTORE = "restore"


class DeliveryRoute(StrEnum):
    # The worker pushed the clip straight to the studio over the tailnet.
    DIRECT = "direct"
    # The worker uploaded to the VPS outbox; the studio pulled it.
    OUTBOX = "outbox"


class FailureScope(StrEnum):
    """Who a POST /jobs/{id}/failed blames (design §17)."""

    # "This worker could not do it" (full disk, local ffmpeg crash, network):
    # the task is offered to someone else; the job fails only after two
    # different workers said so for the same task.
    WORKER = "worker"
    # "The input is bad" (hash mismatch at the source, undecodable file):
    # the job fails at once and waits for a reviewer.
    JOB = "job"


class MeasurementKind(StrEnum):
    """What a worker timed, to feed the rolling stats (design §5)."""

    DOWNLOAD = "download"
    PROCESS = "process"
    UPLOAD = "upload"


class LeaseHeartbeatStatus(StrEnum):
    # The lease was extended by this heartbeat.
    RENEWED = "renewed"
    # The lease no longer exists (expired, or a reviewer changed the job).
    # The worker must stop that task and throw away its partial output.
    LOST = "lost"


class UserRole(StrEnum):
    """What a signed-in user of the review UI may do."""

    # Reviews jobs: the queue, the job page, clips and fleet.
    REVIEWER = "reviewer"
    # Everything a reviewer does, plus the admin pages under /review/admin/.
    ADMIN = "admin"


class ContactStatus(StrEnum):
    """What intake does with a WhatsApp sender (admin Contacts page)."""

    # Approved by an admin: always accepted.
    ALLOWED = "allowed"
    # Never accepted, and the bot stays silent.
    BLOCKED = "blocked"
    # Wrote to the bot, nobody decided yet. Accepted only in "open" intake mode.
    UNKNOWN = "unknown"


class NameStyle(StrEnum):
    """Which name of a team or school the clips show (admin Settings, LIVESTACK-42)."""

    # The full name: "BAJA UFMG", "Universidade Federal de Minas Gerais - UFMG".
    FULL = "full"
    # The short one: the team's short name ("Baja UFMG") or the school's
    # sigla ("UFMG"). When there is none, the full name is used instead.
    SHORT = "short"


class IntakeMode(StrEnum):
    """Who may send videos (admin Settings page)."""

    # Everyone except blocked senders.
    OPEN = "open"
    # Only senders an admin marked "allowed".
    ALLOWLIST = "allowlist"


class CatalogSource(StrEnum):
    """Where a prova or a team row came from."""

    # Typed by an admin (or imported from old files / old jobs).
    MANUAL = "manual"
    # Synced from the Baja results API for the configured event.
    RESULTS_API = "results_api"


class EnrollmentTokenStatus(StrEnum):
    """Where a one-time enrollment token is in its life."""

    UNUSED = "unused"
    USED = "used"
    EXPIRED = "expired"
    REVOKED = "revoked"


class SecretState(StrEnum):
    """Whether a secret from .env is set. The UI never shows the value itself."""

    CONFIGURED = "configured"
    MISSING = "missing"


class AdminArea(StrEnum):
    """One admin page, for GET /admin/audit?area=… (its latest changes)."""

    USERS = "users"
    CONTACTS = "contacts"
    PROVAS = "provas"
    TEAMS = "teams"
    ENROLLMENT = "enrollment"
    WORKERS = "workers"
    SETTINGS = "settings"


class Framing(StrEnum):
    """How a picture that is not 16:9 fills the 1920×1080 clip (LIVESTACK-50).

    Only used when the video, after any rotation, is not 16:9 (a phone
    filmed upright, a 4:3 camera, an ultra-wide one). A 16:9 video renders
    exactly as before, whatever is chosen here.
    """

    # The default ("desfocado"): the whole video centred, the empty sides
    # (or top and bottom) filled with the same video blown up, blurred and
    # darkened, as TV news shows phone footage.
    BLURRED = "blurred"
    # "Barras pretas": the whole video centred on black.
    BLACK_BARS = "black_bars"
    # "Cortar": a 16:9 band of the video fills the frame; the reviewer
    # chooses where the band sits (ProcessTask.crop_position).
    CROP = "crop"


class MusicChoice(StrEnum):
    """What a clip does with background music (LIVESTACK-87, "Música" on the job page).

    Never automatic: the reviewer chooses per video. Anything but KEEP
    splits the clip's sound into speech, music and effects on a worker
    that has the optional music pack (RenderFeature.MUSIC_REMOVAL).
    """

    # "Manter" (the default): the sound as recorded.
    KEEP = "keep"
    # "Reduzir": speech and effects as they are, the music turned down
    # (AdminSettings.music_reduce_db, -18 dB). Quiet speech the model took
    # for music stays audible; a platform may still recognise the song.
    REDUCE = "reduce"
    # "Remover": speech and effects only.
    REMOVE = "remove"


class MusicPackState(StrEnum):
    """Where a worker's optional music pack is (LIVESTACK-87, worker.music_pack)."""

    # This PC cannot have it: no NVIDIA GPU with enough memory, or its
    # driver is too old. `MusicPackReport.problem` says which.
    UNSUPPORTED = "unsupported"
    # It could be installed, and is not.
    ABSENT = "absent"
    # Being installed or repaired; `step` and `percent` say how far.
    INSTALLING = "installing"
    # Installed and its self-test passed: the worker declares
    # RenderFeature.MUSIC_REMOVAL.
    READY = "ready"
    # The last install stopped; `problem` says why. "Reparar" resumes it.
    FAILED = "failed"
    # Being deleted from the disk.
    REMOVING = "removing"


class MusicPackAction(StrEnum):
    """What an admin asks a worker to do with its music pack, from Frota."""

    # Install, or repair an install that stopped (the same steps, resumed).
    INSTALL = "install"
    REMOVE = "remove"


class RenderFeature(StrEnum):
    """A rendering ability a worker version declares and a process task may need.

    Workers list the ones they have (WorkerCapabilities.render_features at
    enrollment, HeartbeatRequest.render_features in every heartbeat); each
    process task lists the ones it needs (ProcessTask.required_render_features),
    and the orchestrator offers a render only to a worker that has all of them
    (docs/api.md §5 "Render features"). A task that needs none goes to any
    worker. On the wire these are plain strings, so a worker may declare a
    feature an older orchestrator has never heard of.
    """

    # Rotation ("Girar") and fitting a non-16:9 picture into 1920×1080
    # (Framing). Installer 0.4.0, LIVESTACK-50.
    FRAMING = "framing"
    # Dropping the sound ("Sem áudio"). Installer 0.4.0, LIVESTACK-50.
    NO_AUDIO = "no_audio"
    # The official result of the passagem, drawn as a third pill under the
    # other two (ProcessTask.pass_result_text). Installer 0.5.0, LIVESTACK-47.
    PASS_RESULT = "pass_result"
    # The running clock: extra images moved frame by frame from the largada
    # to the official time (ProcessTask.pass_clock). Installer 0.6.0, LIVESTACK-48.
    CLOCK = "clock"
    # The new result and clock look (LIVESTACK-53): the clock top right,
    # bigger, with its unit; the result pill shown from the clock's freeze;
    # the time's unit small. A clip with a clock or a result line needs it,
    # so an older worker never draws the old look. Installer 0.7.0.
    CLOCK_TOP_RIGHT = "clock_top_right"
    # Not a render requirement but a worker ability, declared the same way
    # (LIVESTACK-52): after a render the worker makes a 480p preview of the
    # clip and uploads it when the task gives a preview_upload_url. No task
    # needs it; a worker without it simply sends no preview. Installer 0.7.0.
    CLIP_PREVIEW = "clip_preview"
    # Also an ability (LIVESTACK-52): the worker can upload a finished clip
    # it has for "Baixar clipe" (TaskKind.UPLOAD_CLIP). That task is offered
    # only to a worker that declared it. Installer 0.7.0.
    UPLOAD_CLIP = "upload_clip"
    # The top speed under the clock (LIVESTACK-67): a second pill, from the
    # speed-trap mark to the end of the clip (ProcessTask.pass_speed). A
    # worker before 0.8.0 would ignore it and leave it out. Installer 0.8.0.
    SPEED = "speed"
    # A general video (LIVESTACK-74, "Vídeo geral"): no car and no passagem;
    # the lower third is the title (no car chip) and a second line, or no
    # lower third at all ("Sem tarja"). A worker before 0.9.0 reads car and
    # passagem as required and would refuse the task. Installer 0.9.0.
    GENERAL_VIDEO = "general_video"
    # The result line from a moment of the clip (LIVESTACK-75): the result
    # pill on an image of its own, laid on from ProcessTask.
    # pass_result_start_s to the end. A worker before 0.10.0 would ignore the
    # start and show the result on the whole clip. Installer 0.10.0.
    RESULT_FROM_TIME = "result_from_time"
    # The layout engine, version 1 (LIVESTACK-80, design §49): the worker
    # draws overlays from a layout file and a data document
    # (shared.layout_engine). One feature per engine version a worker runs
    # ("layout_engine_1", later "layout_engine_2"): a layout says which
    # version it needs, and a render that carries a layout is offered only
    # to a worker that declared it. No task requires it yet: until layouts
    # come from the VPS (LIVESTACK-81) the worker draws its vendored one.
    # Installer 0.12.0.
    LAYOUT_ENGINE_1 = "layout_engine_1"
    # Also an ability, and the studio's (LIVESTACK-90): it takes the clip of
    # a discarded video out of latest.m3u and its folder when the heartbeat
    # answer lists it (HeartbeatResponse.clips_to_withdraw). Only a studio
    # that declared it is asked. Installer 0.12.0.
    WITHDRAW_CLIP = "withdraw_clip"
    # Splitting a clip's sound into speech, music and effects (LIVESTACK-87,
    # MusicChoice): only a worker whose optional music pack is installed
    # and passed its self-test declares it (worker.music_pack), so unlike
    # the others it is not tied to a worker version alone. A render whose
    # "Música" is "reduzir" or "remover" needs it. Installer 0.13.0.
    MUSIC_REMOVAL = "music_removal"
    # A run that was not completed (LIVESTACK-91): the clock stops at the
    # reviewer's abort mark and the prova's abort text ("NÃO CONCLUIU") takes
    # its place, or, without a clock, the text in the result line's place
    # (ProcessTask.pass_abort). Drawn by the layout engine from the vendored
    # layout, which only workers from this version carry: an older one would
    # draw the clock frozen at the mark, as if it were an official time.
    ABORTED_RUN = "aborted_run"


class PassResultProblem(StrEnum):
    """Why a job has no pass result text (LIVESTACK-47); the job page says it in pt-BR."""

    # The job's prova has no entry in the pass-results configuration (or is
    # a manual prova, without a results API id): no result line at all.
    NOT_CONFIGURED = "not_configured"
    # No event id on the Settings page: nothing to ask the results API for.
    NO_EVENT = "no_event"
    # The review has no car number or no passagem yet.
    INCOMPLETE_REVIEW = "incomplete_review"
    # The results table was never fetched successfully (see the fetch status).
    NOT_FETCHED = "not_fetched"
    # The configured column is not in the table the API sent.
    COLUMN_MISSING = "column_missing"
    # The car is not in the table.
    CAR_NOT_IN_TABLE = "car_not_in_table"
    # The car has fewer runs in the table than this passagem.
    NO_SUCH_RUN = "no_such_run"
    # The run has no value yet: "-", empty, or hidden by spoilers
    # ("SPOILERS", "?"). Never shown on the overlay.
    NO_RESULT_YET = "no_result_yet"
    # The value is text that is not a number (e.g. "DNF"); never shown.
    NOT_A_NUMBER = "not_a_number"
    # A verdict result (LIVESTACK-73) whose value does not start with a
    # configured word ("TALVEZ (1 )"), or whose brackets do not hold one
    # whole number; never shown. The detail quotes what was found.
    NOT_A_VERDICT = "not_a_verdict"
