"""Building blocks for the general video tests (LIVESTACK-74, "Vídeo geral").

A general video is about no one car: an interview with a staff member,
several cars on the track. The tests use the same kind of people and data
as an event day: the master PC, the studio, the provas "Enduro" and
"Manobrabilidade", and invented titles such as "Entrevista · Diretor de prova".
"""

import hashlib

from orchestrator.testing.scenarios import (
    SAMPLE_CLIP,
    claim_ok,
    ensure_prova,
    hold_raw,
    make_proxy,
    receive_job,
    upload_in_chunks,
)
from shared.models import TaskKind, WorkerRole
from shared.protocol import LEASE_ID_HEADER

# What a 0.9.0 worker declares (worker/render_features.py): everything 0.8.0
# had, plus general videos.
FEATURES_0_8_0 = [
    "framing",
    "no_audio",
    "pass_result",
    "clock",
    "clock_top_right",
    "clip_preview",
    "upload_clip",
    "speed",
]
FEATURES_0_9_0 = [*FEATURES_0_8_0, "general_video"]

INTERVIEW_TITLE = "Entrevista · Diretor de prova"
INTERVIEW_SECOND_LINE = "Organização Baja SAE Brasil"
# Stands in for the SHA-256 of the worker's overlay theme (tokens.css).
THEME_VERSION = "7" * 64


def enroll_master(harness, features=tuple(FEATURES_0_9_0)):
    """The master PC, beating with the render features of its installer version."""
    master = harness.enroll(WorkerRole.MASTER, "master", heartbeat=False)
    harness.heartbeat(master, tailnet_address="100.70.0.1", render_features=list(features))
    return master


def enroll_studio(harness):
    """The streaming PC that receives the clips."""
    return harness.enroll(WorkerRole.STUDIO, "studio", tailnet_address="100.70.0.3")


def job_in_review(harness, master) -> str:
    """A new video the master holds, with its proxy: waiting in the review queue."""
    job_id = receive_job(harness)
    hold_raw(harness, master, job_id)
    make_proxy(harness, master, job_id)
    return job_id


def edit_review(harness, job_id, action="save", **fields):
    """A reviewer's PATCH …/review, as the job page sends it; returns the raw response."""
    job = harness.job(job_id)
    return harness.client.patch(
        f"/jobs/{job_id}/review",
        json={"expected_version": job["version"], "action": action, **fields},
        auth=harness.reviewer_auth,
    )


def edit_review_ok(harness, job_id, action="save", **fields) -> dict:
    """The same, insisting it works; returns the job as answered."""
    response = edit_review(harness, job_id, action, **fields)
    assert response.status_code == 200, response.text
    return response.json()


def make_general_ready(
    harness,
    job_id,
    *,
    title=INTERVIEW_TITLE,
    second_line=None,
    prova=None,
    no_lower_third=False,
    cut_in_s=1.0,
    cut_out_s=5.0,
) -> dict:
    """ "Vídeo geral" ticked, its fields typed, then "Pronto"."""
    fields = {
        "general_video": True,
        "general_title": title or "",
        "general_second_line": second_line or "",
        "no_lower_third": no_lower_third,
        "cut_in_s": cut_in_s,
        "cut_out_s": cut_out_s,
    }
    if prova is not None:
        ensure_prova(harness, prova)
        fields["prova"] = prova
    return edit_review_ok(harness, job_id, "ready", **fields)


def report_inputs_like_0_9_0(harness, worker, job_id, lease_id, task, clip_sha256):
    """What a 0.9.0 worker reports after rendering: the task's values as drawn."""
    body = {
        "clip_sha256": clip_sha256,
        "raw_sha256": task["raw_sha256"],
        "cut_in_s": task["cut_in_s"],
        "cut_out_s": task["cut_out_s"],
        "prova": task["prova"],
        "car_number": task["car_number"],
        "passagem": task["passagem"],
        "show_pass": task["show_pass"],
        "overlay_team_name": task["team_name"],
        "overlay_school_name": task["school_short"],
        "overlay_theme_version": THEME_VERSION,
        "general_video": task["general_video"],
        "general_title": task["general_title"],
        "general_second_line": task["general_second_line"],
        "no_lower_third": task["no_lower_third"],
    }
    response = harness.client.put(
        f"/jobs/{job_id}/render-inputs",
        json=body,
        headers={**worker.headers, LEASE_ID_HEADER: lease_id},
    )
    assert response.status_code == 204, response.text


def render_and_push(harness, master, studio, job_id, clip: bytes = SAMPLE_CLIP) -> dict:
    """The master claims the render, reports it and pushes it to the studio, which ACKs.

    Returns the task the master was given.
    """
    lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)
    sha256 = hashlib.sha256(clip).hexdigest()
    report_inputs_like_0_9_0(harness, master, job_id, lease_id, task, sha256)
    ack = harness.client.post(
        f"/jobs/{job_id}/delivered",
        json={
            "sha256": sha256,
            "size_bytes": len(clip),
            "relative_path": task["clip_relative_path"],
        },
        headers=studio.headers,
    )
    assert ack.status_code == 200, ack.text
    return task


def render_to_outbox(harness, master, job_id, clip: bytes = SAMPLE_CLIP) -> dict:
    """The master claims the render and uploads the clip to the VPS outbox (no studio)."""
    lease_id, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)
    upload = upload_in_chunks(harness, master, f"/jobs/{job_id}/clip", lease_id, clip)
    assert upload.status_code == 200 and upload.json()["complete"], upload.text
    return task


def changed_inputs(harness, job_id) -> list[str]:
    """What the job page lists as "no longer matches the clip on air"."""
    comparison = harness.job(job_id)["clip_inputs"]
    return comparison["changed"] if comparison else []
