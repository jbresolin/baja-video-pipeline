"""SQL for workers, enrollment tokens and the rolling stats samples."""

import json
import sqlite3
from datetime import datetime

from orchestrator.db.database import from_db_time, to_db_time
from shared.models import (
    EnrollmentToken,
    MeasurementKind,
    MusicPackStatus,
    Worker,
    WorkerCapabilities,
    WorkerRole,
    WorkerStats,
)

# Rolling stats average over this many newest samples of each kind.
STATS_WINDOW_SAMPLES = 10
BITS_PER_BYTE = 8
BYTES_PER_GB = 1_000_000_000


def insert_worker(
    connection: sqlite3.Connection,
    *,
    worker_id: str,
    name: str,
    role: WorkerRole,
    hostname: str | None,
    capabilities: WorkerCapabilities,
    bearer_token_sha256: str,
    storage_cap_bytes: int,
    now: datetime,
) -> None:
    connection.execute(
        """
        INSERT INTO workers (id, name, role, hostname, capabilities_json,
                             bearer_token_sha256, storage_cap_bytes, enrolled_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            worker_id,
            name,
            str(role),
            hostname,
            capabilities.model_dump_json(),
            bearer_token_sha256,
            storage_cap_bytes,
            to_db_time(now),
        ),
    )


def get_worker_row(connection: sqlite3.Connection, worker_id: str) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM workers WHERE id = ?", (worker_id,)).fetchone()


def find_worker_by_token_hash(
    connection: sqlite3.Connection, token_sha256: str
) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM workers WHERE bearer_token_sha256 = ?", (token_sha256,)
    ).fetchone()


def list_worker_rows(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute("SELECT * FROM workers ORDER BY enrolled_at, id").fetchall()


def record_heartbeat(
    connection: sqlite3.Connection,
    worker_id: str,
    now: datetime,
    *,
    free_bytes: int,
    storage_cap_bytes: int,
    tailnet_address: str | None,
    file_server_port: int | None,
    receiver_port: int | None,
    paused: bool = False,
    shared_tailnet: bool = False,
) -> None:
    """Store what the heartbeat reported. Addresses left out keep their old value."""
    connection.execute(
        """
        UPDATE workers SET
            free_bytes = ?, storage_cap_bytes = ?, last_heartbeat = ?, paused = ?,
            shared_tailnet = ?,
            tailnet_address = COALESCE(?, tailnet_address),
            file_server_port = COALESCE(?, file_server_port),
            receiver_port = COALESCE(?, receiver_port)
        WHERE id = ?
        """,
        (
            free_bytes,
            storage_cap_bytes,
            to_db_time(now),
            int(paused),
            int(shared_tailnet),
            tailnet_address,
            file_server_port,
            receiver_port,
            worker_id,
        ),
    )


def worker_from_row(connection: sqlite3.Connection, row: sqlite3.Row) -> Worker:
    return Worker(
        id=row["id"],
        name=row["name"],
        role=WorkerRole(row["role"]),
        capabilities=WorkerCapabilities.model_validate(json.loads(row["capabilities_json"])),
        free_bytes=row["free_bytes"],
        storage_cap_bytes=row["storage_cap_bytes"],
        stats=rolling_stats(connection, row["id"]),
        tailnet_address=row["tailnet_address"],
        file_server_port=row["file_server_port"],
        receiver_port=row["receiver_port"],
        hostname=row["hostname"],
        enrolled_at=from_db_time(row["enrolled_at"]),
        last_heartbeat=from_db_time(row["last_heartbeat"]),
        revoked_at=from_db_time(row["revoked_at"]),
        shared_tailnet=bool(row["shared_tailnet"]),
        music_pack=music_pack_status_from_row(row),
    )


def music_pack_status_from_row(row: sqlite3.Row) -> MusicPackStatus | None:
    """The worker's last music pack report with the admin's waiting request (LIVESTACK-87).

    None when the worker never reported one (a worker before 0.13.0).
    """
    if row["music_pack_json"] is None:
        return None
    report = json.loads(row["music_pack_json"])
    command = json.loads(row["music_pack_command_json"] or "null")
    return MusicPackStatus(
        **{key: value for key, value in report.items() if key != "last_command_id"},
        pending_action=None if command is None else command["action"],
    )


def save_music_pack_report(
    connection: sqlite3.Connection, worker_id: str, report_json: str | None
) -> None:
    connection.execute(
        "UPDATE workers SET music_pack_json = ? WHERE id = ?", (report_json, worker_id)
    )


def save_music_pack_command(
    connection: sqlite3.Connection, worker_id: str, command_json: str | None
) -> None:
    connection.execute(
        "UPDATE workers SET music_pack_command_json = ? WHERE id = ?", (command_json, worker_id)
    )


# --- Stats samples ---


def insert_stat_sample(
    connection: sqlite3.Connection,
    worker_id: str,
    kind: MeasurementKind,
    byte_count: int,
    seconds: float,
    now: datetime,
) -> None:
    connection.execute(
        "INSERT INTO worker_stat_samples (worker_id, kind, byte_count, seconds, recorded_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (worker_id, str(kind), byte_count, seconds, to_db_time(now)),
    )


def _window_totals(
    connection: sqlite3.Connection, worker_id: str, kind: MeasurementKind
) -> tuple[int, float] | None:
    """(total bytes, total seconds) over the newest samples, or None without samples."""
    rows = connection.execute(
        "SELECT byte_count, seconds FROM worker_stat_samples WHERE worker_id = ? AND kind = ?"
        " ORDER BY id DESC LIMIT ?",
        (worker_id, str(kind), STATS_WINDOW_SAMPLES),
    ).fetchall()
    if not rows:
        return None
    return sum(row["byte_count"] for row in rows), sum(row["seconds"] for row in rows)


def rolling_stats(connection: sqlite3.Connection, worker_id: str) -> WorkerStats:
    """Averages weighted by size: total bytes over total seconds of the newest samples.

    Weighting by size means one tiny transfer cannot swing the average.
    """
    stats = WorkerStats()
    download = _window_totals(connection, worker_id, MeasurementKind.DOWNLOAD)
    if download:
        stats.download_mbps = download[0] * BITS_PER_BYTE / 1_000_000 / download[1]
    upload = _window_totals(connection, worker_id, MeasurementKind.UPLOAD)
    if upload:
        stats.upload_mbps = upload[0] * BITS_PER_BYTE / 1_000_000 / upload[1]
    process = _window_totals(connection, worker_id, MeasurementKind.PROCESS)
    if process and process[0] > 0:
        stats.process_s_per_gb = process[1] / (process[0] / BYTES_PER_GB)
    return stats


# --- Enrollment tokens ---


def insert_enrollment_token(connection: sqlite3.Connection, token: EnrollmentToken) -> None:
    connection.execute(
        "INSERT INTO enrollment_tokens (token_sha256, volunteer_name, role, created_at,"
        " expires_at) VALUES (?, ?, ?, ?, ?)",
        (
            token.token_sha256,
            token.volunteer_name,
            str(token.role),
            to_db_time(token.created_at),
            to_db_time(token.expires_at),
        ),
    )


def get_enrollment_token(
    connection: sqlite3.Connection, token_sha256: str
) -> EnrollmentToken | None:
    row = connection.execute(
        "SELECT * FROM enrollment_tokens WHERE token_sha256 = ?", (token_sha256,)
    ).fetchone()
    if row is None:
        return None
    return EnrollmentToken(
        token_sha256=row["token_sha256"],
        volunteer_name=row["volunteer_name"],
        role=WorkerRole(row["role"]),
        created_at=from_db_time(row["created_at"]),
        expires_at=from_db_time(row["expires_at"]),
        used_at=from_db_time(row["used_at"]),
        used_by_worker_id=row["used_by_worker_id"],
        revoked_at=from_db_time(row["revoked_at"]),
    )


def list_enrollment_token_rows(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every token, newest first, with the name of the worker that used it."""
    return connection.execute(
        "SELECT enrollment_tokens.*, workers.name AS worker_name FROM enrollment_tokens"
        " LEFT JOIN workers ON workers.id = enrollment_tokens.used_by_worker_id"
        " ORDER BY enrollment_tokens.created_at DESC, enrollment_tokens.token_sha256"
    ).fetchall()


def find_enrollment_token_rows_by_prefix(
    connection: sqlite3.Connection, token_id: str
) -> list[sqlite3.Row]:
    """Tokens whose SHA-256 starts with token_id (normally exactly one)."""
    return connection.execute(
        "SELECT * FROM enrollment_tokens WHERE substr(token_sha256, 1, ?) = ?",
        (len(token_id), token_id),
    ).fetchall()


def revoke_enrollment_token(
    connection: sqlite3.Connection, token_sha256: str, now: datetime
) -> bool:
    """Revoke an unused token. False if it was used or revoked meanwhile."""
    cursor = connection.execute(
        "UPDATE enrollment_tokens SET revoked_at = ?"
        " WHERE token_sha256 = ? AND used_at IS NULL AND revoked_at IS NULL",
        (to_db_time(now), token_sha256),
    )
    return cursor.rowcount == 1


def set_worker_role(connection: sqlite3.Connection, worker_id: str, role: WorkerRole) -> None:
    connection.execute("UPDATE workers SET role = ? WHERE id = ?", (str(role), worker_id))


def list_active_master_ids(connection: sqlite3.Connection) -> list[str]:
    """Every non-revoked master (normally one)."""
    rows = connection.execute(
        "SELECT id FROM workers WHERE role = ? AND revoked_at IS NULL ORDER BY enrolled_at",
        (str(WorkerRole.MASTER),),
    ).fetchall()
    return [row["id"] for row in rows]


def rename_worker(connection: sqlite3.Connection, worker_id: str, name: str) -> None:
    """Set the display name (workers.name); the host name stays as reported."""
    connection.execute("UPDATE workers SET name = ? WHERE id = ?", (name, worker_id))


def revoke_worker(connection: sqlite3.Connection, worker_id: str, now: datetime) -> bool:
    """Mark the worker revoked (its bearer token stops working). False if it already was."""
    cursor = connection.execute(
        "UPDATE workers SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
        (to_db_time(now), worker_id),
    )
    return cursor.rowcount == 1


def mark_enrollment_token_used(
    connection: sqlite3.Connection,
    token_sha256: str,
    worker_id: str,
    tailscale_key_id: str | None,
    now: datetime,
) -> bool:
    """Spend the token. False if somebody else spent (or an admin revoked) it first."""
    cursor = connection.execute(
        "UPDATE enrollment_tokens SET used_at = ?, used_by_worker_id = ?, tailscale_key_id = ?"
        " WHERE token_sha256 = ? AND used_at IS NULL AND revoked_at IS NULL",
        (to_db_time(now), worker_id, tailscale_key_id, token_sha256),
    )
    return cursor.rowcount == 1
