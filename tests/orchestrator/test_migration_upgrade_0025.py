"""Upgrading the database from schema 24 to 25 (LIVESTACK-87, remove background music).

What this module is for: main leaves a database at version 24. 0025 adds
`jobs.music` (the reviewer's "Música" choice) and two columns on `workers`
for the optional music pack (its last report, and an admin's request
still waiting).

What the test proves: 0025 runs on such a database; a job reviewed before
it keeps its music (so the upgrade flags no clip as out of date), and a
worker enrolled before it has no music pack report and no request waiting.

What it does not cover: what the option and the pack do
(test_music_removal_*.py, test_music_pack_fleet.py).
"""

import sqlite3

from orchestrator.db.database import Database, list_migrations

SCHEMA_ON_MAIN = 24
WHEN = "2026-12-05T12:00:00.000000Z"


def database_at_schema_24(data_dir):
    """A database as main leaves it: one delivered Enduro video and one enrolled worker PC."""
    path = data_dir / "db" / "bvp.sqlite3"
    path.parent.mkdir(parents=True)
    connection = sqlite3.connect(path)
    for number, _, sql in list_migrations()[:SCHEMA_ON_MAIN]:
        connection.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    connection.execute(
        "INSERT INTO jobs (id, state, created_at, updated_at, message_id, sender_jid,"
        " sender_name, received_as, sha256, size_bytes, raw_extension, received_at, prova,"
        " car_number, passagem, cut_in_s, cut_out_s) VALUES ('job-1', 'done', ?, ?,"
        " '3EB0ENDURO', '5500900000042@s.whatsapp.net', 'Equipe de Filmagem Teste',"
        " 'document', ?, 1000, '.mp4', ?, 'Enduro', 42, 3, 0.5, 9.5)",
        (WHEN, WHEN, "e" * 64, WHEN),
    )
    connection.execute(
        "INSERT INTO workers (id, name, role, bearer_token_sha256, capabilities_json, enrolled_at)"
        " VALUES ('worker-1', 'PC da cabine', 'worker', ?, '{}', ?)",
        ("f" * 64, WHEN),
    )
    connection.commit()
    connection.close()


def test_0025_runs_and_old_jobs_keep_their_music(tmp_path):
    # Arrange: a database at schema 24 with car 42's delivered Enduro video
    # and a worker PC that enrolled before the music pack existed.
    database_at_schema_24(tmp_path)

    # Act: open it with this code, as the orchestrator does at startup.
    database = Database(tmp_path / "db" / "bvp.sqlite3")
    applied = database.apply_migrations()

    # Assert: 0025 ran first; the old job keeps its music and its cuts; the
    # old worker has no music pack report and no request waiting.
    later = [name for number, name, _ in list_migrations() if number > SCHEMA_ON_MAIN]
    assert applied == later, "0025 and every migration after it must run"
    assert applied[0] == "0025_music_removal.sql", "0025 must run first"
    with database.transaction() as connection:
        job = connection.execute("SELECT cut_in_s, cut_out_s, music FROM jobs").fetchone()
        worker = connection.execute(
            "SELECT music_pack_json, music_pack_command_json FROM workers"
        ).fetchone()
    assert (job["cut_in_s"], job["cut_out_s"]) == (0.5, 9.5), "the upgrade must keep the cuts"
    assert job["music"] == "keep", "an upgraded job must keep its music"
    assert worker["music_pack_json"] is None, "an old worker never reported a music pack"
    assert worker["music_pack_command_json"] is None, "and nobody asked it to install one"
    database.close()
