"""Shared set-up for the "remove background music" tests (LIVESTACK-87).

Not a test file: small builders the test_music_*.py files share, each
named for what it builds. Every team, phone and PC name here is invented.
"""

from orchestrator.testing.scenarios import probe_and_make_proxy, receive_job
from shared.models import WorkerRole

# What a 0.13.0 worker declares when its music pack is NOT installed: every
# render feature of its version, without "music_removal".
FEATURES_WITHOUT_THE_PACK = ["framing", "no_audio"]
# The same PC once its music pack is installed and passed its self-test.
FEATURES_WITH_THE_PACK = [*FEATURES_WITHOUT_THE_PACK, "music_removal"]

# ffprobe's answer for an ordinary trackside video: 16:9, with sound.
VIDEO_WITH_SOUND = {
    "format": {"duration": "12.0"},
    "streams": [{"codec_type": "video", "width": 1920, "height": 1080}, {"codec_type": "audio"}],
}
# The same picture from a camera whose microphone was off: no audio stream.
VIDEO_WITHOUT_SOUND = {
    "format": {"duration": "12.0"},
    "streams": [{"codec_type": "video", "width": 1920, "height": 1080}],
}

# A report as a worker PC with a mid-range NVIDIA card sends it once its
# pack is installed: 8.5 seconds of audio separated per second.
PACK_READY_REPORT = {
    "state": "ready",
    "gpu_name": "NVIDIA GeForce RTX 3060",
    "speed_x_realtime": 8.5,
}
# The same PC before anybody installed the pack.
PACK_ABSENT_REPORT = {"state": "absent", "gpu_name": "NVIDIA GeForce RTX 3060"}
# An office laptop with integrated graphics: it can never have the pack.
PACK_UNSUPPORTED_REPORT = {
    "state": "unsupported",
    "problem": "Este PC não tem uma placa de vídeo NVIDIA.",
}


def enroll_master_declaring(harness, features):
    """The master PC, whose heartbeats declare `features`."""
    master = harness.enroll(WorkerRole.MASTER, "PC da cabine", heartbeat=False)
    harness.heartbeat(master, tailnet_address="100.70.0.1", render_features=features)
    return master


def job_held_by(harness, master, probe_report=VIDEO_WITH_SOUND):
    """A received video whose raw `master` holds and has probed."""
    job_id = receive_job(harness)
    probe_and_make_proxy(harness, master, job_id, probe_report)
    return job_id


def save_review(harness, job_id, action="save", **fields):
    """What the job page sends when the reviewer saves; returns the job as answered."""
    job = harness.job(job_id)
    response = harness.client.patch(
        f"/jobs/{job_id}/review",
        json={"expected_version": job["version"], "action": action, **fields},
        auth=harness.reviewer_auth,
    )
    assert response.status_code == 200, response.text
    return response.json()


def worker_in_fleet(harness, worker):
    """The worker as Frota reads it (GET /fleet)."""
    fleet = harness.client.get("/fleet", auth=harness.admin_auth).json()["workers"]
    return next(entry["worker"] for entry in fleet if entry["worker"]["id"] == worker.worker_id)
