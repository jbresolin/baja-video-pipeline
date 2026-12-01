"""Upgrading the database from schema 21 to 22 (LIVESTACK-74, general videos).

What this module is for: main (with LIVESTACK-67's 0021) leaves a database
at version 21. 0022 adds five columns to `jobs`: the "Vídeo geral" box, its
title and second line, "Sem tarja", and the studio name promised at a
general video's claim.

What the test proves: 0022 runs on such a database, and a job reviewed
before it stays a car's video with a lower third: not general, no title,
no promised name. So nothing changes for old jobs and no clip is flagged.

What it does not cover: what the columns do (test_general_video_*.py).
"""

import sqlite3

from orchestrator.db.database import Database, list_migrations

SCHEMA_ON_MAIN = 21
WHEN = "2026-12-01T12:00:00.000000Z"


def database_at_schema_21(data_dir):
    """A database as main leaves it, with one delivered car video (an impossible number)."""
    path = data_dir / "db" / "bvp.sqlite3"
    path.parent.mkdir(parents=True)
    connection = sqlite3.connect(path)
    for number, _, sql in list_migrations()[:SCHEMA_ON_MAIN]:
        connection.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    connection.execute(
        "INSERT INTO jobs (id, state, created_at, updated_at, message_id, sender_jid,"
        " sender_name, received_as, sha256, size_bytes, raw_extension, received_at, prova,"
        " car_number, passagem) VALUES ('job-1', 'done', ?, ?, '3EB0ENDURO',"
        " '5500900000042@s.whatsapp.net', 'Equipe de Filmagem Teste', 'document', ?, 1000,"
        " '.mp4', ?, 'Enduro', 42, 3)",
        (WHEN, WHEN, "e" * 64, WHEN),
    )
    connection.commit()
    connection.close()


def test_0022_runs_and_old_jobs_stay_car_videos(tmp_path):
    # Arrange: a database at schema 21 with car 42's delivered Enduro video.
    database_at_schema_21(tmp_path)

    # Act: open it with this code, as the orchestrator does at startup.
    database = Database(tmp_path / "db" / "bvp.sqlite3")
    applied = database.apply_migrations()

    # Assert: 0022 ran first, and the old job is still car 42's, not general.
    later = [name for number, name, _ in list_migrations() if number > SCHEMA_ON_MAIN]
    assert applied == later, "0022 and every migration after it must run"
    assert applied[0] == "0022_general_videos.sql", "0022 must run first"
    with database.transaction() as connection:
        row = connection.execute(
            "SELECT car_number, passagem, general_video, general_title, general_second_line,"
            " no_lower_third, general_clip_path FROM jobs"
        ).fetchone()
    assert (row["car_number"], row["passagem"]) == (42, 3), "the upgrade must keep car and passagem"
    assert row["general_video"] == 0, "an upgraded job must not be a general video"
    assert row["no_lower_third"] == 0, "an upgraded job keeps its lower third"
    assert (row["general_title"], row["general_second_line"], row["general_clip_path"]) == (
        None,
        None,
        None,
    ), "an upgraded job has no title, second line or promised general name"
    database.close()
