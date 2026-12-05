"""A deployed change to the pages' scripts and styles shows on the next page load.

What this module is for: the review UI's CSS and JavaScript are files the
browser keeps a copy of. On 2026-12-04 a fix to the overlay preview was
deployed and the page still drew the old way until a hard refresh: the
files' URLs only changed with a version number bumped by hand, and it had
not been bumped. Now every static file tells the browser to check back
with the server before reusing its copy (review_ui/static_files.py), and
the overlay theme's files carry a hash of their own content in the URL.

What these tests prove:
  * a script and a stylesheet are served with "Cache-Control: no-cache";
  * a browser that already has the current file gets "304 Not Modified"
    (no download), so checking back is cheap;
  * a script imported by another script (no version in its URL) gets the
    same header, so imports cannot go stale either;
  * the theme file's URL changes exactly when the file's content changes.

What they do not cover: a real browser's cache (there is no browser test
setup); the header and the 304 are what browsers are specified to obey.
"""

from review_ui import overlay_preview


def test_a_script_tells_the_browser_to_check_back_before_reusing_it(ui):
    # Arrange: the job page's overlay preview script, as the page links it.
    url = "/review/static/js/overlay_preview.js"

    # Act: fetch it like a browser loading the page for the first time.
    response = ui.get(url)

    # Assert: it arrives, with the header that makes the browser ask again next time.
    assert response.status_code == 200, "the script is served"
    assert response.headers["cache-control"] == "no-cache", (
        "the browser must check with the server before reusing its copy"
    )


def test_a_stylesheet_gets_the_same_header(ui):
    # Arrange: the overlay preview's stylesheet.
    url = "/review/static/css/overlay_preview.css"

    # Act: fetch it.
    response = ui.get(url)

    # Assert: same rule as the scripts.
    assert response.headers["cache-control"] == "no-cache", "styles must not go stale either"


def test_a_script_imported_by_another_script_gets_the_header_too(ui):
    # Arrange: pass_clock.js is only ever loaded through another script's
    # `import "./pass_clock.js"`, so its URL never carries a version.
    url = "/review/static/js/pass_clock.js"

    # Act: fetch it the way that import does.
    response = ui.get(url)

    # Assert: it is checked every time as well.
    assert response.headers["cache-control"] == "no-cache", (
        "an imported script has no version in its URL; only this header keeps it fresh"
    )


def test_an_unchanged_file_is_not_downloaded_again(ui):
    # Arrange: a browser that fetched the script once and kept its ETag
    # (the file's fingerprint the server sent along).
    url = "/review/static/js/overlay_preview.js"
    fingerprint = ui.get(url).headers["etag"]

    # Act: it checks back, saying which copy it has.
    response = ui.get(url, headers={"If-None-Match": fingerprint})

    # Assert: "you already have it": no body is sent, and the rule is repeated.
    assert response.status_code == 304, "an unchanged file must not be sent again"
    assert response.content == b"", "a 304 answer has no body"
    assert response.headers["cache-control"] == "no-cache", "the 304 keeps the rule"


def test_the_theme_urls_hash_follows_the_files_content(monkeypatch):
    # Arrange: the URL of the theme's tokens file as the pages link it today.
    overlay_preview._content_hash.cache_clear()
    overlay_preview._served_tokens_css.cache_clear()
    url_before = overlay_preview.overlay_theme_url("tokens.css")

    # Act: ask again with nothing changed, then pretend a deploy changed a colour.
    url_unchanged = overlay_preview.overlay_theme_url("tokens.css")
    overlay_preview._content_hash.cache_clear()
    monkeypatch.setattr(
        overlay_preview,
        "_served_tokens_css",
        lambda: ".overlay-preview { --text: #123456; }",
    )
    url_after_a_change = overlay_preview.overlay_theme_url("tokens.css")
    overlay_preview._content_hash.cache_clear()

    # Assert: same content, same URL (the day-long cache works); new content, new URL.
    assert url_unchanged == url_before, "an unchanged theme file keeps its URL"
    assert url_after_a_change != url_before, "a changed theme file must get a new URL"
    assert "?v=" in url_before, "the hash travels in the query"
