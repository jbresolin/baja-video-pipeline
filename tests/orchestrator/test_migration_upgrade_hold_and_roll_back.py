"""Upgrading the database to the "hold for review, roll back" schema (LIVESTACK-92).

What this module is for: the migration adds columns to `jobs` (the
toggle, the claim's review data, a kept copy on its way back) and to
`clip_versions` (held, published, delivered, removed, withdrawn, the
review data per version). Clips made before it must come through the
upgrade unchanged and readable.

What the test proves: on a database as main leaves it, with car 14's
video delivered twice (version 1, then version 2 after a reprocess):

* the toggle is off, nothing is held or removed, nothing is withdrawn;
* the current version (2) gets its delivery copied from the job, so the
  history says it was delivered and where; version 1's delivery was never
  recorded per version, so it stays unknown;
* neither version has review data: a roll back to version 1 is possible
  but says the review could not be restored.

The migration's number is looked up by its name, so the test keeps
working when the number changes at merge time.

What it does not cover: what the columns do (test_hold_for_review.py,
test_roll_back.py).
"""

import sqlite3

from orchestrator.db.database import Database, list_migrations

MIGRATION_NAME_ENDING = "_hold_and_roll_back.sql"
WHEN = "2026-12-06T12:00:00.000000Z"
DELIVERED = "2026-12-06T12:20:00.000000Z"


def number_of_this_migration() -> int:
    return next(
        number for number, name, _ in list_migrations() if name.endswith(MIGRATION_NAME_ENDING)
    )


def database_before_the_upgrade(data_dir) -> None:
    """Car 14's video, versions 1 and 2 delivered, on the schema just before.

    The sender's phone number is an impossible one (its subscriber part
    starts with 0), as everywhere in these tests.
    """
    path = data_dir / "db" / "bvp.sqlite3"
    path.parent.mkdir(parents=True)
    connection = sqlite3.connect(path)
    for number, _, sql in list_migrations()[: number_of_this_migration() - 1]:
        connection.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    connection.execute(
        "INSERT INTO jobs (id, state, created_at, updated_at, message_id, sender_jid,"
        " sender_name, received_as, sha256, size_bytes, raw_extension, received_at, prova,"
        " car_number, passagem, cut_in_s, cut_out_s, clip_sha256, clip_size_bytes,"
        " clip_relative_path, clip_route, clip_rendered_by, clip_delivered_at)"
        " VALUES ('job-car-14', 'done', ?, ?, '3EB0ENDURO14', '5500900000014@s.whatsapp.net',"
        " 'Equipe de Filmagem Teste', 'document', ?, 1000, '.mp4', ?, 'Enduro', 14, 1, 2.0,"
        " 9.5, ?, 900, 'enduro/14/enduro-014-p1-v2.mp4', 'direct', 'w-master', ?)",
        (WHEN, WHEN, "e" * 64, WHEN, "2" * 64, DELIVERED),
    )
    insert_version = (
        "INSERT INTO clip_versions (job_id, version, sha256, size_bytes, relative_path,"
        " rendered_by, rendered_at) VALUES ('job-car-14', ?, ?, 900,"
        " 'enduro/14/enduro-014-p1.mp4', 'w-master', ?)"
    )
    connection.execute(insert_version, (1, "1" * 64, WHEN))
    connection.execute(insert_version, (2, "2" * 64, WHEN))
    connection.commit()
    connection.close()


def test_the_upgrade_keeps_old_clips_as_they_were(tmp_path):
    # Arrange: the database just before this migration.
    database_before_the_upgrade(tmp_path)

    # Act: open it with this code, as the orchestrator does at startup.
    database = Database(tmp_path / "db" / "bvp.sqlite3")
    applied = database.apply_migrations()

    # Assert: this migration ran; the job and both versions read as before.
    assert applied[0].endswith(MIGRATION_NAME_ENDING), "this migration must run first"
    with database.transaction() as connection:
        job = connection.execute("SELECT * FROM jobs WHERE id = 'job-car-14'").fetchone()
        versions = connection.execute(
            "SELECT * FROM clip_versions WHERE job_id = 'job-car-14' ORDER BY version"
        ).fetchall()
    assert job["hold_for_review"] == 0, "the toggle is off for every older job"
    assert job["kept_copy_requested_at"] is None, "nothing is on its way back"
    for version in versions:
        assert version["held_at"] is None, "nothing was ever held"
        assert version["removed_at"] is None, "nothing is removed"
        assert version["withdrawal_requested_at"] is None, "nothing is withdrawn"
        assert version["review_json"] is None, "older versions have no review data"
    assert versions[1]["delivered_at"] == DELIVERED, "the current version's delivery is copied"
    assert versions[1]["studio_relative_path"] == "enduro/14/enduro-014-p1-v2.mp4"
    assert versions[1]["route"] == "direct"
    assert versions[0]["delivered_at"] is None, "version 1's delivery was never recorded"
    database.close()
