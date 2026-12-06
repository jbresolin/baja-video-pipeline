"""The workers' optional music pack, seen from the orchestrator (LIVESTACK-87, design §53).

The pack itself lives on a worker PC (worker.music_pack). Here:

  * every heartbeat's report is stored on the worker row, for Frota;
  * an admin's "Instalar remoção de música" / "Remover" is stored as a
    command with a fresh id and repeated in every heartbeat answer until
    the worker's report names that id. So a lost answer loses nothing,
    and a worker never runs one request twice (it remembers the id).

Whether a worker may render a "remove the music" job is not decided
here: a worker whose pack is ready declares the render feature
`music_removal` like any other (domain/render_features.py).
"""

import json
import sqlite3
import uuid

from orchestrator.context import OrchestratorContext
from orchestrator.domain.audit import AdminActor, record_admin_change
from orchestrator.errors import ApiError, not_found
from orchestrator.repositories import workers as workers_repo
from shared.models import (
    ErrorCode,
    MusicPackAction,
    MusicPackCommand,
    MusicPackReport,
    MusicPackState,
    Worker,
)


def store_report_and_pick_command(
    connection: sqlite3.Connection, worker_row: sqlite3.Row, report: MusicPackReport | None
) -> MusicPackCommand | None:
    """A heartbeat's part: keep the report, answer the command still waiting.

    `report` None (a worker before 0.13.0, or one that left the field out
    for an older orchestrator) forgets any earlier report and gets no
    command: that worker would not understand one.
    """
    worker_id = worker_row["id"]
    if report is None:
        if worker_row["music_pack_json"] is not None:
            workers_repo.save_music_pack_report(connection, worker_id, None)
        return None
    report_json = report.model_dump_json()
    if worker_row["music_pack_json"] != report_json:
        workers_repo.save_music_pack_report(connection, worker_id, report_json)
    waiting = json.loads(worker_row["music_pack_command_json"] or "null")
    if waiting is None:
        return None
    if report.last_command_id == waiting["id"]:
        # The worker took it on: stop repeating it.
        workers_repo.save_music_pack_command(connection, worker_id, None)
        return None
    return MusicPackCommand(id=waiting["id"], action=waiting["action"])


def request_action(
    context: OrchestratorContext, actor: AdminActor, worker_id: str, action: MusicPackAction
) -> Worker:
    """Frota's "Instalar remoção de música" (also repair) and "Remover".

    Refused (409) for a revoked worker, for one that never reported a
    music pack (its version does not know it), and for an install on a PC
    that said it cannot have one (no supported NVIDIA GPU). A new request
    replaces one still waiting.
    """
    now = context.clock.now()
    with context.database.transaction() as connection:
        row = workers_repo.get_worker_row(connection, worker_id)
        if row is None:
            raise not_found("worker")
        refusal = _refusal(row, action)
        if refusal is not None:
            raise ApiError(409, ErrorCode.CONFLICT, refusal)
        command = {"id": uuid.uuid4().hex, "action": str(action)}
        workers_repo.save_music_pack_command(connection, worker_id, json.dumps(command))
        record_admin_change(
            connection,
            now,
            actor,
            "music_pack_requested",
            f"music pack: {action} asked of {row['role']} '{row['name']}'",
            before={"worker_id": worker_id, "action": None},
            after={"worker_id": worker_id, "action": str(action)},
            worker_id=worker_id,
        )
        return workers_repo.worker_from_row(
            connection, workers_repo.get_worker_row(connection, worker_id)
        )


def _refusal(worker_row: sqlite3.Row, action: MusicPackAction) -> str | None:
    if worker_row["revoked_at"] is not None:
        return "this worker was revoked"
    if worker_row["music_pack_json"] is None:
        return (
            "this worker never reported a music pack: it needs Baja Worker 0.13.0 or later"
            " and one heartbeat"
        )
    reported_state = json.loads(worker_row["music_pack_json"]).get("state")
    if action == MusicPackAction.INSTALL and reported_state == MusicPackState.UNSUPPORTED:
        return (
            "this PC cannot have the music pack: it needs an NVIDIA GPU with at least 4 GB"
            " and a recent driver"
        )
    return None
