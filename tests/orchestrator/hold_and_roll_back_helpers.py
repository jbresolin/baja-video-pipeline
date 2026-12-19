"""Shared set-up for the "hold for review" and "roll back" tests (LIVESTACK-92).

Not a test file: the building blocks that test_hold_for_review.py,
test_roll_back.py and test_roll_back_withdrawal.py use, so each test reads
as a short story.

The cast is the one of the discard tests (discard_after_processing_helpers):
a master PC that holds, renders and archives the video, the studio PC
that receives clips, and one video of car 42 of the invented team
"Equipe Baja Exemplo" in the prova Enduro, passagem 3. Three renderings of
it can be made, each with different bytes (so a different SHA-256, the
fingerprint of a file's content).
"""

from orchestrator.testing.harness import OrchestratorHarness
from orchestrator.testing.scenarios import (
    ask_next,
    claim_ok,
    ensure_prova,
    hold_raw,
    make_proxy,
    path_of,
    receive_job,
    upload_in_chunks,
)
from shared.models import RenderFeature, TaskKind
from tests.orchestrator.discard_after_processing_helpers import (
    CAN_WITHDRAW,
    Fleet,
    review_action,
    studio_ack,
)

THIRD_CLIP = b"third rendering of car 42, cut once more " * 200

# What a master PC on installer 0.7.0 or later declares: among other
# things, "I can upload a clip I keep when the VPS asks for it".
CAN_UPLOAD_CLIPS = [RenderFeature.UPLOAD_CLIP.value]

FIRST_NAME = "enduro/42/enduro-042-p3.mp4"
SECOND_NAME = "enduro/42/enduro-042-p3-v2.mp4"
THIRD_NAME = "enduro/42/enduro-042-p3-v3.mp4"


def master_heartbeat(harness: OrchestratorHarness, fleet: Fleet, job_ids: list[str]) -> dict:
    """The master's heartbeat: it holds these raws and can upload the clips it keeps."""
    return harness.heartbeat(fleet.master, held_job_ids=job_ids, render_features=CAN_UPLOAD_CLIPS)


def render_and_upload(harness: OrchestratorHarness, fleet: Fleet, job_id: str, clip: bytes) -> dict:
    """The master claims the render and uploads its clip to the VPS outbox.

    Returns the process task it was given (its "delivery" says outbox or direct).
    """
    lease_id, task = claim_ok(harness, fleet.master, job_id, TaskKind.PROCESS)
    uploaded = upload_in_chunks(harness, fleet.master, f"/jobs/{job_id}/clip", lease_id, clip)
    assert uploaded.status_code == 200 and uploaded.json()["complete"], uploaded.text
    return task


def studio_pulls_from_outbox(harness: OrchestratorHarness, fleet: Fleet, job_id: str) -> dict:
    """The studio takes its deliver task, "stores" the clip and ACKs. Returns the task."""
    lease_id, task = claim_ok(harness, fleet.studio, job_id, TaskKind.DELIVER)
    response = harness.client.post(
        f"/outbox/{job_id}/ack",
        json={
            "lease_id": lease_id,
            "sha256": task["sha256"],
            "relative_path": task["clip_relative_path"],
        },
        headers=fleet.studio.headers,
    )
    assert response.status_code == 200, response.text
    return task


def deliver_version(harness: OrchestratorHarness, fleet: Fleet, job_id: str, clip: bytes) -> str:
    """The master renders `clip`, pushes it to the studio, the studio ACKs (state done).

    Returns the name the studio stored it under.
    """
    _, task = claim_ok(harness, fleet.master, job_id, TaskKind.PROCESS)
    ack = studio_ack(harness, fleet, job_id, clip, task["clip_relative_path"])
    assert ack.status_code == 200, ack.text
    return task["clip_relative_path"]


def archive_every_version(harness: OrchestratorHarness, fleet: Fleet, job_id: str) -> None:
    """The master copies every version of the job into its archive and confirms each one.

    It rendered them all, so first it reports keeping them (the heartbeat's
    held_clips), which is where the archive copies come from.
    """
    held = [
        {"job_id": job_id, "sha256": version["sha256"]}
        for version in harness.job(job_id)["clip_versions"]
    ]
    harness.heartbeat(
        fleet.master, held_job_ids=[job_id], held_clips=held, render_features=CAN_UPLOAD_CLIPS
    )
    while True:
        offer = ask_next(harness, fleet.master, [TaskKind.ARCHIVE_CLIP])
        if offer is None or offer["kind"] != "archive_clip" or offer["job_id"] != job_id:
            return
        lease_id, task = claim_ok(harness, fleet.master, job_id, TaskKind.ARCHIVE_CLIP)
        response = harness.client.post(
            f"/jobs/{job_id}/clip-archived",
            json={"lease_id": lease_id, "sha256": task["sha256"]},
            headers=fleet.master.headers,
        )
        assert response.status_code == 200, response.text


def reprocess(harness: OrchestratorHarness, job_id: str, **fields) -> dict:
    """ "Salvar e reprocessar" with these field changes; returns the job."""
    response = review_action(harness, job_id, "reprocess", **fields)
    assert response.status_code == 200, response.text
    return response.json()


def version_action(harness: OrchestratorHarness, job_id: str, action: str, **fields):
    """POST /jobs/{id}/<action> as the job page sends it. Returns the response.

    `action` is "publish-held-version", "drop-held-version" or "roll-back-version".
    """
    body = {"expected_version": harness.job(job_id)["version"], **fields}
    return harness.client.post(f"/jobs/{job_id}/{action}", json=body, auth=harness.reviewer_auth)


def roll_back(harness: OrchestratorHarness, job_id: str) -> dict:
    """ "Voltar para a versão anterior", confirmed by the reviewer. Returns the job."""
    response = version_action(harness, job_id, "roll-back-version", acknowledge_delivered_clip=True)
    assert response.status_code == 200, response.text
    return response.json()


def bring_back_kept_copy(
    harness: OrchestratorHarness, fleet: Fleet, job_id: str, clip: bytes
) -> dict:
    """The master takes the upload_clip task and sends the kept clip back. Returns the task."""
    offer = ask_next(harness, fleet.master, [TaskKind.UPLOAD_CLIP])
    assert offer is not None and offer["job_id"] == job_id, offer
    lease_id, task = claim_ok(harness, fleet.master, job_id, TaskKind.UPLOAD_CLIP)
    uploaded = upload_in_chunks(harness, fleet.master, path_of(task["upload_url"]), lease_id, clip)
    assert uploaded.status_code == 200 and uploaded.json()["complete"], uploaded.text
    return task


def studio_answer(harness: OrchestratorHarness, fleet: Fleet) -> dict:
    """One heartbeat of the up-to-date studio; returns the orchestrator's answer."""
    return harness.heartbeat(fleet.studio, render_features=CAN_WITHDRAW)


def versions_by_number(job: dict) -> dict[int, dict]:
    return {version["version"]: version for version in job["clip_versions"]}


def outbox_file(harness: OrchestratorHarness, job_id: str):
    return harness.context.layout.outbox_path(job_id)


def ready_with_hold(harness: OrchestratorHarness, fleet: Fleet, *, hold: bool = True) -> str:
    """Car 42's video, reviewed and "Pronto" with "Marcar para revisão" ticked (or not)."""
    job_id = receive_job(harness)
    hold_raw(harness, fleet.master, job_id)
    make_proxy(harness, fleet.master, job_id)
    ensure_prova(harness, "Enduro")
    response = review_action(
        harness, job_id, "ready", prova="Enduro", car_number=42, passagem=3,
        cut_in_s=1.0, cut_out_s=5.0, hold_for_review=hold,
    )  # fmt: skip
    assert response.status_code == 200, response.text
    return job_id
