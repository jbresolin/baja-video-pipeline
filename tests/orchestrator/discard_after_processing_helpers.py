"""Shared set-up for the "discard after processing" tests (LIVESTACK-90).

Not a test file: the building blocks the three test files use
(test_discard_after_processing.py, test_clip_withdrawal.py,
test_restore_after_processing.py), so each test reads as a short story.

The cast is always the same: a master PC that holds and renders the
video, the studio PC that receives clips, and one video of car 42 of the
invented team "Equipe Baja Exemplo" in the prova Enduro, passagem 3.
"""

import hashlib
from dataclasses import dataclass

from orchestrator.testing.harness import EnrolledWorker, OrchestratorHarness
from orchestrator.testing.scenarios import (
    claim_ok,
    hold_raw,
    make_proxy,
    receive_job,
    review_to_ready,
    upload_in_chunks,
)
from shared.models import RenderFeature, TaskKind, WorkerRole

# What a studio PC on installer 0.12.0 declares in every heartbeat: "I know
# how to take a discarded video's clip out of my folder".
CAN_WITHDRAW = [RenderFeature.WITHDRAW_CLIP.value]

# Two renderings of the same video: the first clip, and the one made after
# the reviewer changed the cut. Any bytes do; only their SHA-256 matters.
FIRST_CLIP = b"first rendering of car 42 " * 200
SECOND_CLIP = b"second rendering of car 42, new cut " * 200

FIRST_CLIP_PATH = "enduro/42/enduro-042-p3.mp4"
SECOND_CLIP_PATH = "enduro/42/enduro-042-p3-v2.mp4"


def sha256_of(clip: bytes) -> str:
    return hashlib.sha256(clip).hexdigest()


@dataclass(frozen=True)
class Fleet:
    master: EnrolledWorker
    studio: EnrolledWorker


def enroll_master_and_studio(harness: OrchestratorHarness) -> Fleet:
    """The master and an up-to-date studio, with car 42's invented team."""
    harness.add_team(42, "Equipe Baja Exemplo")
    master = harness.enroll(WorkerRole.MASTER, "master", tailnet_address="100.70.0.1")
    studio = harness.enroll(WorkerRole.STUDIO, "estudio", tailnet_address="100.70.0.3")
    harness.heartbeat(studio, render_features=CAN_WITHDRAW)
    return Fleet(master, studio)


def reviewed_job(harness: OrchestratorHarness, fleet: Fleet, *, passagem: int = 3) -> str:
    """A video of car 42 in Enduro, reviewed and waiting to be rendered (state ready)."""
    job_id = receive_job(harness)
    hold_raw(harness, fleet.master, job_id)
    make_proxy(harness, fleet.master, job_id)
    review_to_ready(harness, job_id, prova="Enduro", car_number=42, passagem=passagem)
    return job_id


def start_render(harness: OrchestratorHarness, fleet: Fleet, job_id: str) -> tuple[str, dict]:
    """The master takes the render (state claimed). Returns (lease id, the task)."""
    return claim_ok(harness, fleet.master, job_id, TaskKind.PROCESS)


def upload_to_outbox(
    harness: OrchestratorHarness, fleet: Fleet, job_id: str, clip: bytes = FIRST_CLIP
) -> None:
    """The master renders and uploads the clip to the VPS outbox (state uploaded)."""
    lease_id, _ = start_render(harness, fleet, job_id)
    uploaded = upload_in_chunks(harness, fleet.master, f"/jobs/{job_id}/clip", lease_id, clip)
    assert uploaded.status_code == 200 and uploaded.json()["complete"], uploaded.text


def studio_ack(harness: OrchestratorHarness, fleet: Fleet, job_id: str, clip: bytes, path: str):
    """The studio says "I stored this clip at this path" (POST /jobs/{id}/delivered)."""
    return harness.client.post(
        f"/jobs/{job_id}/delivered",
        json={"sha256": sha256_of(clip), "size_bytes": len(clip), "relative_path": path},
        headers=fleet.studio.headers,
    )


def deliver_to_studio(
    harness: OrchestratorHarness, fleet: Fleet, job_id: str, clip: bytes = FIRST_CLIP
) -> str:
    """The master renders, pushes the clip to the studio, the studio ACKs (state done).

    Returns the path the clip was delivered under.
    """
    _, task = start_render(harness, fleet, job_id)
    ack = studio_ack(harness, fleet, job_id, clip, task["clip_relative_path"])
    assert ack.status_code == 200, ack.text
    return task["clip_relative_path"]


def review_action(harness: OrchestratorHarness, job_id: str, action: str, **fields):
    """A reviewer's PATCH …/review, as the job page sends it. Returns the response."""
    body = {"expected_version": harness.job(job_id)["version"], "action": action, **fields}
    return harness.client.patch(f"/jobs/{job_id}/review", json=body, auth=harness.reviewer_auth)


def discard_delivered(harness: OrchestratorHarness, job_id: str) -> dict:
    """Discard a video whose clip was delivered, with the acknowledgement the page sends."""
    response = review_action(harness, job_id, "discard", acknowledge_delivered_clip=True)
    assert response.status_code == 200, response.text
    return response.json()


def studio_heartbeat(harness: OrchestratorHarness, fleet: Fleet) -> dict:
    """One heartbeat of the up-to-date studio; returns the orchestrator's answer."""
    return harness.heartbeat(fleet.studio, render_features=CAN_WITHDRAW)


def confirm_withdrawn(
    harness: OrchestratorHarness, worker: EnrolledWorker, job_id: str, deleted: list[str]
):
    """A worker says "nothing of this clip is left" (POST /jobs/{id}/clip-withdrawn)."""
    return harness.client.post(
        f"/jobs/{job_id}/clip-withdrawn",
        json={"deleted_relative_paths": deleted},
        headers=worker.headers,
    )
