"""The optional music pack of a worker, as it travels (LIVESTACK-87, design §52).

A worker PC with a supported NVIDIA GPU can install a "music pack": its
own Python environment with the Bandit v2 model, which splits a clip's
sound into speech, music and effects (worker.music_pack). Three shapes:

  * MusicPackReport: what the worker says in every heartbeat;
  * MusicPackCommand: what the orchestrator answers when an admin pressed
    "Instalar remoção de música" or "Remover" on Frota;
  * MusicPackStatus: what Frota reads back (Worker.music_pack).

A command is delivered until the worker's report names its id
(`last_command_id`), so a lost heartbeat answer never loses the request
and a worker never runs the same request twice.
"""

from typing import Annotated

from pydantic import Field

from shared.models.common import ReadByClients, ReceivedByServer
from shared.models.enums import MusicPackAction, MusicPackState

# Read as the enum member when known, else kept as the plain string, so an
# older reader survives a value a newer side added (see api_worker_loop.py).
MusicPackStateOrNewer = Annotated[MusicPackState | str, Field(union_mode="left_to_right")]
MusicPackActionOrNewer = Annotated[MusicPackAction | str, Field(union_mode="left_to_right")]

# The install step being worked on, as a short code ("weights"); the pages
# say it in pt-BR and show an unknown one as it is.
MusicPackStepName = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}$")]


class MusicPackReport(ReceivedByServer):
    """HeartbeatRequest.music_pack: where this worker's music pack is.

    Received by the orchestrator: unknown fields are refused.
    """

    state: MusicPackState
    # While installing: which step, and how far through that step (0–100)
    # when the step can tell (a download can; "pip install" cannot).
    step: MusicPackStepName | None = None
    percent: float | None = Field(default=None, ge=0, le=100)
    # Why it is unsupported or failed, as a pt-BR sentence for the pages.
    problem: str | None = Field(default=None, max_length=500)
    # The NVIDIA GPU the pack would run on ("NVIDIA GeForce RTX 3060").
    gpu_name: str | None = Field(default=None, max_length=120)
    # From the self-test at install: seconds of audio separated per second
    # (8.5 = a 60 s clip in about 7 s). None until the pack is ready.
    speed_x_realtime: float | None = Field(default=None, gt=0, le=1000)
    # The id of the newest MusicPackCommand this worker took on.
    last_command_id: str | None = Field(default=None, max_length=64)


class MusicPackCommand(ReadByClients):
    """HeartbeatResponse.music_pack_command: an admin's request from Frota.

    Read by clients: unknown fields are ignored.
    """

    id: str
    action: MusicPackActionOrNewer


class MusicPackStatus(ReadByClients):
    """Worker.music_pack: the worker's last report, for Frota.

    Read by clients: unknown fields are ignored.
    """

    state: MusicPackStateOrNewer
    step: str | None = None
    percent: float | None = None
    problem: str | None = None
    gpu_name: str | None = None
    speed_x_realtime: float | None = None
    # What an admin asked for and the worker has not taken on yet (it is
    # offline, or its next heartbeat has not come). None = nothing waiting.
    pending_action: MusicPackActionOrNewer | None = None


class MusicPackActionRequest(ReceivedByServer):
    """POST /admin/workers/{id}/music-pack: install (or repair) or remove it.

    Received by the orchestrator: unknown fields are refused.
    """

    action: MusicPackAction
