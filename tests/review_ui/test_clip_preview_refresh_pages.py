""" "Ver clipe" while the job page stays open: the server side of the refresh.

What this module is for: a clip's 480p preview reaches the server a little
after the clip itself (the PC delivers the clip, then makes and sends the
preview). Until 2026-12-19 the job page polled only the status strip and
the event log, so a page opened in between said "A prévia está sendo
feita…" for as long as it stayed open (João saw it on three videos). Now
the polled panel carries the "Ver clipe" box too, and the page script
(js/clip_preview_refresh.js) decides how to show the change.

What these tests prove: the panel the page polls has the box; the box
carries a key that changes when its preview changes; the one line the
script may rewrite is marked; the "being made" sentence no longer tells the
reviewer to reload.

What they do not cover: the swap itself in a browser (the page script is
run in Node in test_clip_preview_refresh_js.py; there is no browser test
setup). Setup is in conftest.py: `ui` is a signed-in browser on the review
UI, wired to the fake orchestrator.
"""

from review_ui.catalog import text
from shared.models import ClipPreviewState
from tests.review_ui.sample_data import previewed_job


def test_the_polled_panel_brings_the_ver_clipe_box(fake_orchestrator, ui):
    # Arrange: Baja UFPR's video has a clip whose preview is ready.
    fake_orchestrator.add_job(previewed_job("job-ufpr-7"))

    # Act: the page's poll asks for the panel.
    panel = ui.get("/review/jobs/job-ufpr-7/panel").text

    # Assert: the box is in it, next to the status strip and event log.
    assert 'id="clip-preview"' in panel, "the poll must bring the 'Ver clipe' box"
    assert 'id="status-strip"' in panel, "the status strip must still come"


def test_the_box_key_changes_when_the_preview_arrives(fake_orchestrator, ui):
    # Arrange: version 2 was just rendered; its preview is still being made.
    fake_orchestrator.add_job(previewed_job("job-ufpr-7", state=ClipPreviewState.MAKING, version=2))
    before = ui.get("/review/jobs/job-ufpr-7/panel").text

    # Act: the preview of version 2 arrives, and the page polls again.
    fake_orchestrator.add_job(previewed_job("job-ufpr-7", version=2))
    after = ui.get("/review/jobs/job-ufpr-7/panel").text

    # Assert: the key went from "being made" to "ready", which is what the
    # page script compares.
    assert 'data-preview-key="making:2"' in before, "the key while it is being made"
    assert 'data-preview-key="ready:2"' in after, "the key once it arrived"


def test_the_one_line_the_script_may_rewrite_is_marked_in_both_cases(fake_orchestrator, ui):
    # Arrange: one video with its preview, one still waiting for it.
    fake_orchestrator.add_job(previewed_job("job-ufpr-7"))
    fake_orchestrator.add_job(
        previewed_job("job-unicamp-12", state=ClipPreviewState.MAKING, version=2)
    )

    # Act: open both job pages.
    ready_page = ui.get("/review/jobs/job-ufpr-7").text
    making_page = ui.get("/review/jobs/job-unicamp-12").text

    # Assert: each has exactly one marked line (the "480p" hint, or the
    # sentence saying why there is no preview): that line is replaced by
    # "a newer preview came" while the box is open, so nothing else moves.
    assert ready_page.count("data-preview-note") == 1, "the ready box has one note line"
    assert making_page.count("data-preview-note") == 1, "the waiting box has one note line"


def test_being_made_no_longer_asks_for_a_reload(fake_orchestrator, ui):
    # Arrange: version 2's preview is still on its way.
    fake_orchestrator.add_job(previewed_job("job-ufpr-7", state=ClipPreviewState.MAKING, version=2))

    # Act: open the job page.
    html = ui.get("/review/jobs/job-ufpr-7").text

    # Assert: the sentence says the preview will show up by itself.
    sentence = text("clip_preview.state.making")
    assert sentence in html, "the 'being made' sentence must be on the page"
    assert "Recarregue" not in sentence, "the page updates by itself now"
    assert "aparece aqui quando chegar" in sentence, "it must say the preview will appear"


def test_the_box_carries_the_listen_switch_on_the_page_and_in_the_panel(fake_orchestrator, ui):
    # Arrange: a ready preview (whether "Ouvir" shows depends on the music
    # choice; this only checks both places get the same answer).
    fake_orchestrator.add_job(previewed_job("job-ufpr-7"))

    # Act: the page and the panel.
    page = ui.get("/review/jobs/job-ufpr-7").text
    panel = ui.get("/review/jobs/job-ufpr-7/panel").text

    # Assert: the same "Ouvir" decision in both, so a swap never loses it.
    assert ('id="clip-listen"' in page) == ('id="clip-listen"' in panel), (
        "the polled box must match the page's box"
    )
