"""What a clip was rendered from, and how that compares with the review now (LIVESTACK-43).

A delivered clip does not change when a reviewer edits the job afterwards:
only a reprocess renders a new version. So every clip version remembers
its **render inputs** (cuts, review fields, the names its overlay shows,
the overlay theme, the raw), and the orchestrator compares the newest
version's inputs with what a render would use *now* (the review fields as
saved, the Settings' name choices as they are). Any difference means the
clip on air is out of date ("desatualizado" in the review UI).

Where the inputs come from (docs/api.md §5 "Render inputs"):

* the orchestrator snapshots them when a worker claims a process task:
  the task it hands out plus the Settings' name choices, which workers
  never see (they get the names already chosen);
* the rendering worker reports what it actually used
  (`PUT /jobs/{id}/render-inputs`, RenderInputsReport) before it uploads
  or pushes the clip; that report wins, with the overlay theme version
  that only the worker knows. A worker that reports nothing (older
  versions) leaves the snapshot in place, `reported_by_worker: false`.
"""

from enum import StrEnum

from pydantic import Field

from shared.models.common import (
    CarNumber,
    CropPosition,
    GeneralText,
    MusicReduceDb,
    PassNumber,
    PassResultText,
    ReadByClients,
    ReceivedByServer,
    Rotation,
    Seconds,
    Sha256Hex,
)
from shared.models.enums import Framing, MusicChoice, NameStyle
from shared.models.pass_abort import RenderAbort, ReportedAbort
from shared.models.pass_clock import RenderClock, ReportedClock
from shared.models.pass_speed import RenderSpeed, ReportedSpeed

# Two moments of the video closer than half a millisecond are the same
# (the page writes 3 decimals; a frame is 33 ms).
SAME_MOMENT_TOLERANCE_S = 0.0005


class RenderInputField(StrEnum):
    """One input that changes a clip's picture, as listed in a comparison."""

    # The cut in and out points, compared together ("corte 0:03–0:12").
    CUT = "cut"
    PROVA = "prova"
    CAR_NUMBER = "car_number"
    PASSAGEM = "passagem"
    # Whether the overlay shows the pass number.
    SHOW_PASS = "show_pass"
    # The team name in the overlay's name pill (after the Settings' choice).
    TEAM_NAME = "team_name"
    # The school in the overlay's role pill (sigla or full name).
    SCHOOL_NAME = "school_name"
    # The raw video itself (never expected to differ; listed for completeness).
    RAW = "raw"
    # The reviewer's extra turn ("Girar", LIVESTACK-50).
    ROTATION = "rotation"
    # How a picture that is not 16:9 fills the frame, with the crop band's
    # place ("Enquadramento"). Never listed for a 16:9 picture.
    FRAMING = "framing"
    # Sound kept or dropped ("Sem áudio").
    AUDIO = "audio"
    # The official result line (LIVESTACK-47): published, corrected by the
    # judges, or turned on or off by the reviewer since the clip was made.
    PASS_RESULT = "pass_result"
    # The running clock (LIVESTACK-48): the largada moved, the official time
    # published or corrected, or the clock turned on or off.
    CLOCK = "clock"
    # The top speed under the clock (LIVESTACK-67): the speed-trap mark
    # moved, the official speed published or corrected, or the speed pill
    # added or gone (no mark, no clock).
    SPEED = "speed"
    # Where the result line appears (LIVESTACK-75): the "Resultado" mark
    # moved, the cut-out moved in the "N s before the end" mode, or the
    # prova's mode changed, so the same result starts at another moment.
    RESULT_START = "result_start"
    # A general video (LIVESTACK-74): the "Vídeo geral" box ticked or
    # unticked since the clip was made (a car's lower third or the title's).
    GENERAL_VIDEO = "general_video"
    # The general video's title, in the big pill.
    GENERAL_TITLE = "general_title"
    # Its second line, in the small pill.
    GENERAL_SECOND_LINE = "general_second_line"
    # "Sem tarja": the clip goes out with no lower third at all.
    NO_LOWER_THIRD = "no_lower_third"
    # "Música" (LIVESTACK-87): kept, reduced or removed, or reduced by
    # another amount since the clip was made.
    MUSIC = "music"
    # "Não concluiu" (LIVESTACK-91): the abort text added or gone, its mark
    # moved, or the prova's text changed since the clip was made.
    ABORT = "abort"


class RenderInputs(ReadByClients):
    """The inputs of one rendering. Every field may be None: unknown or not set.

    The same shape describes "what a clip was rendered from" and
    "what a render would use now" (ClipInputsComparison).

    Read by clients: unknown fields are ignored.
    """

    raw_sha256: Sha256Hex | None = None
    cut_in_s: Seconds | None = None
    cut_out_s: Seconds | None = None
    prova: str | None = None
    car_number: CarNumber | None = None
    passagem: PassNumber | None = None
    show_pass: bool | None = None
    # The Settings' name choices in force (admin Settings, LIVESTACK-42).
    team_name_style: NameStyle | None = None
    school_name_style: NameStyle | None = None
    # The texts the overlay shows after those choices: name pill and the
    # school part of the role pill. None = left out (unknown team/school).
    overlay_team_name: str | None = None
    overlay_school_name: str | None = None
    # SHA-256 of the worker's vendored overlay theme (worker/overlay_theme/
    # tokens.css): which look the clip was drawn with. Only workers know
    # it, so it is None in the orchestrator's snapshot and in "now".
    overlay_theme_version: Sha256Hex | None = None
    # Render options (LIVESTACK-50). `framing` and `crop_position` as they
    # affect the picture (shared.framing.effective_framing): None when the
    # picture is 16:9 after the turn, `crop_position` only for "crop".
    # Inputs recorded before LIVESTACK-50 have rotation and no_audio None,
    # which the comparison reads as 0 and False (what was rendered then).
    rotation: Rotation | None = None
    framing: Framing | None = None
    crop_position: CropPosition | None = None
    no_audio: bool | None = None
    # "Música" as it sounds (LIVESTACK-87): "keep" for a clip without sound
    # ("Sem áudio" wins); `music_reduce_db` only for "reduce". None for
    # inputs recorded before LIVESTACK-87, which the comparison reads as
    # "keep" (what was rendered then).
    music: MusicChoice | None = None
    music_reduce_db: float | None = None
    # The overlay's result line (ProcessTask.pass_result_text, LIVESTACK-47).
    # None = no result pill, which is also what inputs recorded before
    # LIVESTACK-47 mean. In "now": the text from the latest results the
    # orchestrator fetched, when the reviewer's toggle shows it.
    pass_result_text: PassResultText | None = None
    # Where that line appears (ProcessTask.pass_result_start_s, LIVESTACK-75),
    # raw-video seconds. None = on the whole clip, which is also what
    # inputs recorded before LIVESTACK-75 mean.
    pass_result_start_s: Seconds | None = None
    # The running clock (ProcessTask.pass_clock, LIVESTACK-48). None = no
    # clock, which is also what inputs recorded before LIVESTACK-48 mean.
    pass_clock: RenderClock | None = None
    # The top speed under the clock (ProcessTask.pass_speed, LIVESTACK-67).
    # None = no speed pill, which is also what inputs recorded before
    # LIVESTACK-67 mean.
    pass_speed: RenderSpeed | None = None
    # The abort text of a run that was not completed (ProcessTask.pass_abort,
    # LIVESTACK-91). None = none, which is also what inputs recorded before
    # LIVESTACK-91 mean.
    pass_abort: RenderAbort | None = None
    # A general video (LIVESTACK-74, "Vídeo geral"): no car or passagem;
    # the title and second line drawn, or no lower third ("Sem tarja").
    # None for inputs recorded before LIVESTACK-74, which the comparison
    # reads as a car's clip (False) with a lower third.
    general_video: bool | None = None
    general_title: GeneralText | None = None
    general_second_line: GeneralText | None = None
    no_lower_third: bool | None = None
    # True when the rendering worker reported these itself; False for the
    # orchestrator's snapshot of the task it handed out (older workers).
    reported_by_worker: bool = False

    def result_shown_from(self) -> float | None:
        """Where the result line comes in, in raw-video seconds; None = from the first frame.

        LIVESTACK-75. None (the whole clip) also for inputs recorded before
        it, which is what was rendered then. A start at or before the cut-in
        (a mark before it, a clip shorter than N) is on from the first frame
        too, so on screen it is the whole clip: the orchestrator compares
        this, and the review UI's sentence says it.
        """
        start = self.pass_result_start_s
        if start is None or self.cut_in_s is None:
            return start
        if start <= self.cut_in_s + SAME_MOMENT_TOLERANCE_S:
            return None
        return start


class RenderInputsReport(ReceivedByServer):
    """PUT /jobs/{id}/render-inputs body: what the worker rendered a clip from.

    Sent under the process lease, after rendering and before the upload or
    the push, so the orchestrator has it when the clip becomes a version.
    The values are the ProcessTask's as the worker used them; the name
    choices are not here because the task carries only the chosen names.

    Received by the orchestrator: unknown fields are refused.
    """

    # The rendered file's SHA-256: which clip version these inputs belong to.
    clip_sha256: Sha256Hex
    raw_sha256: Sha256Hex
    cut_in_s: Seconds
    cut_out_s: Seconds
    # None for a general video (LIVESTACK-74): no car and no passagem, and
    # maybe no prova.
    prova: str | None = None
    car_number: CarNumber | None = None
    passagem: PassNumber | None = None
    show_pass: bool
    # ProcessTask.team_name and .school_short as drawn (None = left out).
    overlay_team_name: str | None = None
    overlay_school_name: str | None = None
    overlay_theme_version: Sha256Hex
    # The render options as the worker used them, i.e. the ProcessTask's
    # (LIVESTACK-50); the orchestrator works out which of them showed.
    # Left out by workers before 0.4.0, which rendered with no turn, no
    # framing and the sound kept.
    rotation: Rotation | None = None
    framing: Framing | None = None
    crop_position: CropPosition | None = None
    no_audio: bool | None = None
    # "Música" as the worker did it (ProcessTask.music; LIVESTACK-87), and
    # the reduce level it used. Left out by workers before 0.13.0, which
    # never get a task that asks for it.
    music: MusicChoice | None = None
    music_reduce_db: MusicReduceDb | None = None
    # The result line as drawn (ProcessTask.pass_result_text; LIVESTACK-47).
    # Left out by workers before 0.5.0, which never get a task carrying one.
    pass_result_text: PassResultText | None = None
    # Where the result line appeared (ProcessTask.pass_result_start_s;
    # LIVESTACK-75); None = the whole clip. Left out by workers before
    # 0.10.0, which never get a task carrying one.
    pass_result_start_s: Seconds | None = None
    # The clock as drawn (ProcessTask.pass_clock; LIVESTACK-48). Left out by
    # workers before 0.6.0, which never get a task carrying one.
    pass_clock: ReportedClock | None = None
    # The speed as drawn (ProcessTask.pass_speed; LIVESTACK-67). Left out by
    # workers before 0.8.0, which never get a task carrying one.
    pass_speed: ReportedSpeed | None = None
    # The abort text as drawn (ProcessTask.pass_abort; LIVESTACK-91). Left out
    # by older workers, which never get a task carrying one.
    pass_abort: ReportedAbort | None = None
    # A general video as drawn (ProcessTask.general_*; LIVESTACK-74). Left
    # out by workers before 0.9.0, which never get a general video.
    general_video: bool | None = None
    general_title: GeneralText | None = None
    general_second_line: GeneralText | None = None
    no_lower_third: bool | None = None


class ClipInputsComparison(ReadByClients):
    """The newest clip version's inputs next to what a render would use now.

    `changed` lists every input that differs; empty means the clip matches
    the review. A clip whose inputs were never recorded (rendered before
    LIVESTACK-43) has no comparison at all (None on the Job).

    Read by clients: unknown fields are ignored.
    """

    # Which clip version was compared: the newest one (the one the studio
    # plays, or is about to get).
    version: int = Field(ge=1)
    # What that version was rendered from.
    clip: RenderInputs
    # What a render would use now: the review as saved, the Settings' name
    # choices as they are.
    now: RenderInputs
    changed: list[RenderInputField] = Field(default_factory=list)
