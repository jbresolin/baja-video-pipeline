"""Upgrading the database from schema 22 to 23 (LIVESTACK-75, the result line from a mark).

What this module is for: main (with LIVESTACK-74's 0022) leaves a database
at version 22. 0023 adds one column to `jobs`, `result_mark_s`: where the
reviewer marked the car crossing the line or getting stuck ("Resultado").

What the test proves: 0023 runs on such a database, and a job reviewed
before it (a delivered Suspensão video) has no result mark, so its result
stays on the whole clip and the upgrade flags no clip as out of date.

What it does not cover: what the mark does (test_result_from_time_*.py).
"""

import sqlite3

from orchestrator.db.database import Database, list_migrations

SCHEMA_ON_MAIN = 22
WHEN = "2026-12-03T12:00:00.000000Z"


def database_at_schema_22(data_dir):
    """A database as main leaves it, with one delivered Suspensão video (an impossible number)."""
    path = data_dir / "db" / "bvp.sqlite3"
    path.parent.mkdir(parents=True)
    connection = sqlite3.connect(path)
    for number, _, sql in list_migrations()[:SCHEMA_ON_MAIN]:
        connection.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    connection.execute(
        "INSERT INTO jobs (id, state, created_at, updated_at, message_id, sender_jid,"
        " sender_name, received_as, sha256, size_bytes, raw_extension, received_at, prova,"
        " car_number, passagem, cut_in_s, cut_out_s) VALUES ('job-1', 'done', ?, ?,"
        " '3EB0SUSPENSAO', '5500900000042@s.whatsapp.net', 'Equipe de Filmagem Teste',"
        " 'document', ?, 1000, '.mp4', ?, 'Suspensão 1', 14, 1, 0.5, 9.5)",
        (WHEN, WHEN, "e" * 64, WHEN),
    )
    connection.commit()
    connection.close()


def test_0023_runs_and_old_jobs_have_no_result_mark(tmp_path):
    # Arrange: a database at schema 22 with car 14's delivered Suspensão 1 video.
    database_at_schema_22(tmp_path)

    # Act: open it with this code, as the orchestrator does at startup.
    database = Database(tmp_path / "db" / "bvp.sqlite3")
    applied = database.apply_migrations()

    # Assert: 0023 ran first, and the old job kept its cuts and has no result mark.
    later = [name for number, name, _ in list_migrations() if number > SCHEMA_ON_MAIN]
    assert applied == later, "0023 and every migration after it must run"
    assert applied[0] == "0023_result_mark.sql", "0023 must run first"
    with database.transaction() as connection:
        row = connection.execute("SELECT cut_in_s, cut_out_s, result_mark_s FROM jobs").fetchone()
    assert (row["cut_in_s"], row["cut_out_s"]) == (0.5, 9.5), "the upgrade must keep the cuts"
    assert row["result_mark_s"] is None, "an upgraded job must have no result mark"
    database.close()
