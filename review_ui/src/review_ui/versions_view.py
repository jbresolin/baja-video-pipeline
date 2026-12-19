"""What the job page shows about the clip's versions (LIVESTACK-92, design §55).

Three things, all computed from the Job record alone so they are easy to
test without a server:

* `held_box`: the "Versão N aguardando revisão para publicar" box, with
  the clip to watch and the "Publicar" / "Descartar esta versão" buttons;
  None unless a version waits for publication;
* `version_rows` and `roll_back_offer`: the "Versões do clipe" list (number,
  when, by whom, where it stands, which is current) and the "Voltar para a
  versão anterior" button under it;
* `version_notes`: the status strip's lines (held, coming back from the
  archive, a removed version the studio has not deleted yet).

Every sentence comes from the pt-BR catalog (catalog/versions.py).
"""

from dataclasses import dataclass
from datetime import datetime

from review_ui.catalog import text
from shared.models import ClipVersion, ClipVersionState, Job, JobState, StudioWithdrawalState
from shared.state_machine import REPROCESSABLE_STATES


@dataclass(frozen=True)
class HeldBox:
    version: int
    # The held clip as the VPS keeps it (the outbox, served to reviewers);
    # None when that copy is gone.
    video_url: str | None
    # The version still on air while this one waits; None for a first rendering.
    previous_on_air: int | None


@dataclass(frozen=True)
class VersionRow:
    version: int
    is_current: bool
    rendered_at: datetime
    who: str
    status: str
    # Extra words: who removed it, the studio's deletion, missing review data.
    notes: list[str]


@dataclass(frozen=True)
class RollBackOffer:
    version: int
    # Said next to the button when that version's review data was not kept.
    review_note: str | None


def hold_toggle_shown(state: JobState) -> bool:
    """The toggle goes with the actions that start a render: "Pronto", "Salvar e reprocessar"."""
    return state == JobState.AWAITING_REVIEW or state in REPROCESSABLE_STATES


def held_box(job: Job) -> HeldBox | None:
    """The box for a version waiting for "Publicar"; None when nothing waits."""
    if job.held_version is None:
        return None
    video_url = job.clip.download_url if job.clip is not None and job.clip.in_outbox else None
    earlier_live = [
        version.version
        for version in job.clip_versions
        if version.version < job.held_version and version.state != ClipVersionState.REMOVED
    ]
    return HeldBox(
        version=job.held_version,
        video_url=video_url,
        previous_on_air=earlier_live[-1] if earlier_live else None,
    )


def version_rows(job: Job) -> list[VersionRow]:
    """Every version, newest first (the one a reviewer looks for is usually the last)."""
    return [_row(version) for version in reversed(job.clip_versions)]


def _row(version: ClipVersion) -> VersionRow:
    notes = []
    if version.state == ClipVersionState.REMOVED and version.removal is not None:
        name = version.removed_by or text("versions.history.unknown_reviewer")
        notes.append(text(f"versions.removed.{version.removal.value}", name=name))
    withdrawal = version.studio_withdrawal
    if withdrawal is not None:
        notes.append(text(f"versions.withdrawal.{withdrawal.state.value}"))
        if withdrawal.state == StudioWithdrawalState.PENDING and withdrawal.studio_needs_update:
            notes.append(text("versions.withdrawal.studio_needs_update"))
    if not version.review_data_kept:
        notes.append(text("versions.review_not_kept"))
    who = (
        text("versions.history.requested_by", name=version.requested_by)
        if version.requested_by
        else text("versions.history.unknown_reviewer")
    )
    return VersionRow(
        version=version.version,
        is_current=version.current,
        rendered_at=version.rendered_at,
        who=who,
        status=_status(version),
        notes=notes,
    )


def _status(version: ClipVersion) -> str:
    if version.state == ClipVersionState.PUBLISHED and version.delivered_at is not None:
        return text("versions.state.delivered")
    return text(f"versions.state.{version.state.value}")


def roll_back_offer(job: Job) -> RollBackOffer | None:
    """ "Voltar para a versão anterior (vN)"; None when the orchestrator does not offer it."""
    target = job.roll_back_to_version
    if target is None:
        return None
    version = next((v for v in job.clip_versions if v.version == target), None)
    review_kept = version is not None and version.review_data_kept
    note = None if review_kept else text("versions.roll_back.review_not_restored", version=target)
    return RollBackOffer(version=target, review_note=note)


@dataclass(frozen=True)
class VersionNote:
    # "info" or "warning" (the status strip's colours).
    level: str
    text: str


def version_notes(job: Job) -> list[VersionNote]:
    """The status strip's lines about versions, most important first."""
    notes = []
    if job.held_version is not None:
        notes.append(VersionNote("warning", text("explain.held_for_review")))
    returning = job.kept_copy_return
    if returning is not None:
        key = (
            "explain.kept_copy_no_source"
            if returning.no_source_online
            else ("explain.kept_copy_returning")
        )
        level = "warning" if returning.no_source_online else "info"
        notes.append(VersionNote(level, text(key, version=returning.version)))
    for version in job.clip_versions:
        withdrawal = version.studio_withdrawal
        if withdrawal is not None and withdrawal.state == StudioWithdrawalState.PENDING:
            notes.append(
                VersionNote(
                    "info", text("explain.removed_version_pending", version=version.version)
                )
            )
            if withdrawal.studio_needs_update:
                needs_update = text("versions.withdrawal.studio_needs_update")
                notes.append(VersionNote("warning", needs_update))
    return notes
