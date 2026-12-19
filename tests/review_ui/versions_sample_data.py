"""Sample jobs with several clip versions, for the review UI's version tests (LIVESTACK-92).

Not a test file. Car 7 of the invented "Equipe Ipê" in Suspensão, with
versions built the way the orchestrator reports them (Job.clip_versions,
Job.held_version, Job.roll_back_to_version).
"""

from datetime import timedelta

from shared.models import (
    ClipInfo,
    ClipVersion,
    ClipVersionState,
    DeliveryRoute,
    JobState,
    StudioWithdrawal,
    StudioWithdrawalState,
    VersionRemoval,
)
from tests.review_ui.sample_data import MASTER_ID, T0, delivered_job

FIRST_SHA = "1" * 64
SECOND_SHA = "2" * 64


def version(number: int, sha256: str, **fields) -> ClipVersion:
    """Version `number` of car 7's clip, rendered ten minutes after the one before."""
    values = {
        "version": number,
        "sha256": sha256,
        "size_bytes": 80_000_000,
        "relative_path": "suspensao/7/suspensao-007-p1.mp4",
        "archive_relative_path": "suspensao/7/suspensao-007-p1.mp4",
        "rendered_by_worker_id": MASTER_ID,
        "rendered_at": T0 + timedelta(minutes=10 * number),
        "requested_by": "ana",
        "review_data_kept": True,
        **fields,
    }
    return ClipVersion(**values)


def held_second_version_job(job_id: str = "job-held-1"):
    """Version 1 on air; version 2 rendered with "Marcar para revisão" and waiting."""
    return delivered_job(job_id).model_copy(
        update={
            "state": JobState.UPLOADED,
            "hold_for_review": True,
            "held_version": 2,
            "clip": ClipInfo(
                sha256=SECOND_SHA,
                size_bytes=81_000_000,
                relative_path="suspensao/7/suspensao-007-p1-v2.mp4",
                route=DeliveryRoute.OUTBOX,
                rendered_by_worker_id=MASTER_ID,
                version=2,
                in_outbox=True,
                download_url=f"/clip-downloads/{job_id}.mp4",
            ),
            "clip_versions": [
                version(1, FIRST_SHA, delivered_at=T0 + timedelta(minutes=12)),
                version(
                    2,
                    SECOND_SHA,
                    state=ClipVersionState.HELD,
                    current=True,
                    held_at=T0 + timedelta(minutes=21),
                ),  # fmt: skip
            ],
        }
    )


def two_delivered_versions_job(job_id: str = "job-two-versions-1", *, review_kept: bool = True):
    """Versions 1 and 2 both delivered; version 2 on air, "Voltar" offered."""
    return delivered_job(job_id).model_copy(
        update={
            "roll_back_to_version": 1,
            "clip_versions": [
                version(
                    1,
                    FIRST_SHA,
                    delivered_at=T0 + timedelta(minutes=12),
                    review_data_kept=review_kept,
                ),  # fmt: skip
                version(2, SECOND_SHA, current=True, delivered_at=T0 + timedelta(minutes=22)),
            ],
        }
    )


def rolled_back_job(job_id: str = "job-rolled-back-1", *, studio_needs_update: bool = False):
    """Version 2 removed by "Voltar"; version 1 on its way back; the studio not done yet."""
    withdrawal = StudioWithdrawal(
        state=StudioWithdrawalState.PENDING,
        requested_at=T0 + timedelta(minutes=40),
        studio_needs_update=studio_needs_update,
    )
    return delivered_job(job_id).model_copy(
        update={
            "state": JobState.UPLOADED,
            "clip_versions": [
                version(1, FIRST_SHA, current=True, delivered_at=T0 + timedelta(minutes=12)),
                version(
                    2,
                    SECOND_SHA,
                    state=ClipVersionState.REMOVED,
                    removal=VersionRemoval.ROLLED_BACK,
                    removed_by="carla",
                    removed_at=T0 + timedelta(minutes=40),
                    studio_withdrawal=withdrawal,
                ),  # fmt: skip
            ],
        }
    )
