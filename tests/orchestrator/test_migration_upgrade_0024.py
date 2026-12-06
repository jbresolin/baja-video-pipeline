"""Upgrading the database from schema 23 to 24 (LIVESTACK-90, discard after processing).

What this module is for: main (with LIVESTACK-75's 0023) leaves a database
at version 23. 0024 adds two columns to `jobs`: when the studio was asked
to withdraw a discarded video's clip, and when it confirmed.

What the test proves: 0024 runs on such a database, and the jobs that
were there before (a delivered video, and one discarded before its
render) have both columns empty, so the upgrade asks the studio to
withdraw nothing.

What it does not cover: what the columns do (test_clip_withdrawal.py).
"""

import sqlite3

from orchestrator.db.database import Database, list_migrations

SCHEMA_ON_MAIN = 23
WHEN = "2026-12-06T12:00:00.000000Z"


def database_at_schema_23(data_dir):
    """A database as main leaves it: car 14's delivered video and car 9's discarded one.

    The sender's phone number is an impossible one (its subscriber part
    starts with 0), as everywhere in these tests.
    """
    path = data_dir / "db" / "bvp.sqlite3"
    path.parent.mkdir(parents=True)
    connection = sqlite3.connect(path)
    for number, _, sql in list_migrations()[:SCHEMA_ON_MAIN]:
        connection.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    insert_job = (
        "INSERT INTO jobs (id, state, created_at, updated_at, message_id, sender_jid,"
        " sender_name, received_as, sha256, size_bytes, raw_extension, received_at, prova,"
        " car_number, passagem, cut_in_s, cut_out_s) VALUES (?, ?, ?, ?, ?,"
        " '5500900000042@s.whatsapp.net', 'Equipe de Filmagem Teste', 'document', ?, 1000,"
        " '.mp4', ?, 'Enduro', ?, 1, 0.5, 9.5)"
    )
    connection.execute(
        insert_job, ("job-delivered", "done", WHEN, WHEN, "3EB0ENDURO14", "e" * 64, WHEN, 14)
    )
    connection.execute(
        insert_job, ("job-discarded", "discarded", WHEN, WHEN, "3EB0ENDURO09", "f" * 64, WHEN, 9)
    )
    connection.commit()
    connection.close()


def test_0024_runs_and_old_jobs_have_nothing_to_withdraw(tmp_path):
    # Arrange: a database at schema 23 with one delivered and one discarded video.
    database_at_schema_23(tmp_path)

    # Act: open it with this code, as the orchestrator does at startup.
    database = Database(tmp_path / "db" / "bvp.sqlite3")
    applied = database.apply_migrations()

    # Assert: 0024 ran first, and neither old job asks the studio for anything.
    later = [name for number, name, _ in list_migrations() if number > SCHEMA_ON_MAIN]
    assert applied == later, "0024 and every migration after it must run"
    assert applied[0] == "0024_clip_withdrawal.sql", "0024 must run first"
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT id, state, clip_withdrawal_requested_at, clip_withdrawn_at"
            " FROM jobs ORDER BY id"
        ).fetchall()
    assert [(row["id"], row["state"]) for row in rows] == [
        ("job-delivered", "done"),
        ("job-discarded", "discarded"),
    ], "the upgrade must keep both jobs as they were"
    for row in rows:
        assert row["clip_withdrawal_requested_at"] is None, "an upgraded job asks for no withdrawal"
        assert row["clip_withdrawn_at"] is None, "an upgraded job has no withdrawal confirmed"
    database.close()
