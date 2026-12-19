"""What the job page says about clip versions, from the Job record alone (LIVESTACK-92).

What this module is for: review_ui/versions_view.py turns the
orchestrator's Job into the "Versão N aguardando revisão" box, the
"Versões do clipe" list, the "Voltar" button and the status strip's
lines. These are plain functions, tested here on invented jobs
(tests/review_ui/versions_sample_data.py: car 7 of "Equipe Ipê").

What these tests prove:

* the held box: which version, the clip to watch, the version still on air;
  without the VPS copy there is no player;
* the list: newest first, the current one marked, delivered / held /
  removed (and by whom), the studio's deletion, and a version whose
  review data was not kept;
* "Voltar": offered only when the orchestrator offers it, with a note
  when the review cannot be restored;
* the status strip: a held clip says it waits for review instead of
  "waiting for the studio", and an older studio PC is named.

What they do not cover: the pages themselves (test_versions_page.py).
"""

from review_ui.catalog import text
from review_ui.job_view import explain_status
from review_ui.versions_view import held_box, roll_back_offer, version_notes, version_rows
from tests.review_ui.sample_data import delivered_job
from tests.review_ui.versions_sample_data import (
    held_second_version_job,
    rolled_back_job,
    two_delivered_versions_job,
)


def test_the_held_box_names_the_version_the_player_and_the_version_on_air():
    # Arrange: version 1 on air, version 2 held.
    job = held_second_version_job()

    # Act: build the box.
    box = held_box(job)

    # Assert: version 2, played from the VPS copy, version 1 still on air.
    assert box is not None
    assert box.version == 2
    assert box.video_url == "/clip-downloads/job-held-1.mp4"
    assert box.previous_on_air == 1


def test_without_the_vps_copy_the_box_has_no_player():
    # Arrange: the same job, but the outbox copy is gone.
    job = held_second_version_job()
    job = job.model_copy(update={"clip": job.clip.model_copy(update={"in_outbox": False})})

    # Act: build the box.
    box = held_box(job)

    # Assert: no player (the template then says so instead).
    assert box.video_url is None


def test_no_box_when_nothing_is_held():
    # Arrange: a plain delivered job.
    job = delivered_job()

    # Act + assert: nothing to show.
    assert held_box(job) is None


def test_the_list_is_newest_first_with_where_each_version_stands():
    # Arrange: version 2 removed by carla with "Voltar"; version 1 current.
    job = rolled_back_job()

    # Act: build the rows.
    rows = version_rows(job)

    # Assert: v2 first, removed by carla, the studio not done yet; v1 current, delivered.
    assert [row.version for row in rows] == [2, 1]
    assert rows[0].status == text("versions.state.removed")
    assert text("versions.removed.rolled_back", name="carla") in rows[0].notes
    assert text("versions.withdrawal.pending") in rows[0].notes
    assert rows[1].is_current and rows[1].status == text("versions.state.delivered")
    assert rows[1].who == text("versions.history.requested_by", name="ana")


def test_a_version_without_review_data_says_so_and_voltar_warns():
    # Arrange: version 1 from before review data was kept per version.
    job = two_delivered_versions_job(review_kept=False)

    # Act: the list and the "Voltar" offer.
    rows = version_rows(job)
    offer = roll_back_offer(job)

    # Assert: the row says it; the button towards v1 carries the note.
    assert text("versions.review_not_kept") in rows[1].notes
    assert offer is not None and offer.version == 1
    assert offer.review_note == text("versions.roll_back.review_not_restored", version=1)


def test_voltar_is_offered_only_when_the_orchestrator_offers_it():
    # Arrange: two versions with "Voltar" offered; a single delivered version.
    offered = two_delivered_versions_job()
    single = delivered_job()

    # Act + assert: an offer without a note for the first, none for the second.
    assert roll_back_offer(offered).review_note is None
    assert roll_back_offer(single) is None


def test_a_held_clip_says_it_waits_for_review_not_for_the_studio():
    # Arrange: version 2 held.
    job = held_second_version_job()

    # Act: the status strip's sentences.
    sentences = [note.text for note in explain_status(job, {})]

    # Assert: the held sentence first; neither "waiting for the studio" sentence.
    assert sentences[0] == text("explain.held_for_review")
    assert text("explain.uploaded") not in sentences


def test_an_older_studio_pc_is_named_while_the_removed_version_waits():
    # Arrange: version 2 removed, and no studio PC can delete clips.
    job = rolled_back_job(studio_needs_update=True)

    # Act: the status strip's lines about versions.
    sentences = [note.text for note in version_notes(job)]

    # Assert: the version that waits, and the update the studio PC needs.
    assert text("explain.removed_version_pending", version=2) in sentences
    assert text("versions.withdrawal.studio_needs_update") in sentences
