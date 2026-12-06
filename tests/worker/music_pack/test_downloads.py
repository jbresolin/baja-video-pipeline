"""Downloading one pinned file: resumable, and never trusted before its hash matches.

What this module is for: worker.music_pack.downloads fetches the music
pack's files (the 446 MB model weights above all) on home connections
that drop. A dropped download must continue, not start over, and a file
must never be used unless it is byte for byte the pinned one.

What these tests prove, against a tiny in-memory web server (no network):
  * a whole download ends with the file under its real name;
  * after a connection that broke half way, the next try asks the server
    only for the missing part and the result is the right file;
  * a file whose SHA-256 is not the pinned one is deleted and reported;
  * a file with no pinned SHA-256 is not even requested.

What they do not cover: Zenodo itself, or real network errors.
"""

import hashlib

import httpx
import pytest

from worker.music_pack.downloads import (
    DownloadHashMismatchError,
    DownloadInterruptedError,
    DownloadNotPinnedError,
    HttpDownloader,
    partial_path_for,
)
from worker.music_pack.pack_lock import PinnedDownload

# Stands in for the weights file: 300 KB of repeating bytes.
FILE_BYTES = bytes(range(256)) * 1200
FILE_URL = "https://weights.example.test/checkpoint-multi.ckpt"


def pinned_file(sha256: str | None = None) -> PinnedDownload:
    """The pin for FILE_BYTES, as pack.lock.json would hold it."""
    return PinnedDownload(
        url=FILE_URL,
        file_name="checkpoint-multi.ckpt",
        sha256=sha256 or hashlib.sha256(FILE_BYTES).hexdigest(),
        size_bytes=len(FILE_BYTES),
    )


class FileServer:
    """A web server holding FILE_BYTES that honours "send me the rest from byte N"."""

    def __init__(self) -> None:
        self.range_headers_seen: list[str | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        range_header = request.headers.get("range")
        self.range_headers_seen.append(range_header)
        if range_header is None:
            return httpx.Response(200, content=FILE_BYTES)
        first_byte = int(range_header.removeprefix("bytes=").removesuffix("-"))
        return httpx.Response(206, content=FILE_BYTES[first_byte:])


def no_progress(received_bytes, total_bytes) -> None:
    """These tests do not look at progress reports."""


def never_stop() -> bool:
    return False


def test_a_whole_download_leaves_the_verified_file(tmp_path):
    # Arrange: a server with the file, and nothing on disk.
    server = FileServer()
    downloader = HttpDownloader(httpx.MockTransport(server))
    destination = tmp_path / "weights" / "checkpoint-multi.ckpt"

    # Act: download it.
    downloader.download(pinned_file(), destination, no_progress, never_stop)

    # Assert: the file is there under its real name with the right bytes,
    # and the hidden partial file is gone.
    assert destination.read_bytes() == FILE_BYTES, "the downloaded file must be the pinned one"
    assert not partial_path_for(destination).exists(), "no partial file may be left behind"


def test_an_interrupted_download_continues_from_where_it_stopped(tmp_path):
    # Arrange: an earlier try got the first 100 000 bytes before the
    # connection broke; they wait in the hidden partial file.
    server = FileServer()
    downloader = HttpDownloader(httpx.MockTransport(server))
    destination = tmp_path / "weights" / "checkpoint-multi.ckpt"
    destination.parent.mkdir(parents=True)
    partial_path_for(destination).write_bytes(FILE_BYTES[:100_000])

    # Act: try again ("Reparar").
    downloader.download(pinned_file(), destination, no_progress, never_stop)

    # Assert: the server was asked only for the rest, and the joined file
    # is exactly the pinned one.
    assert server.range_headers_seen == ["bytes=100000-"], "only the missing part is requested"
    assert destination.read_bytes() == FILE_BYTES, "old part + new part must be the whole file"


def test_a_file_with_the_wrong_hash_is_deleted_and_reported(tmp_path):
    # Arrange: the pin names another SHA-256 than the server's file has (as
    # if the file had been swapped or damaged on the way).
    downloader = HttpDownloader(httpx.MockTransport(FileServer()))
    destination = tmp_path / "weights" / "checkpoint-multi.ckpt"
    wrong_pin = pinned_file(sha256="0" * 64)

    # Act: download it.
    with pytest.raises(DownloadHashMismatchError):
        downloader.download(wrong_pin, destination, no_progress, never_stop)

    # Assert: neither the file nor its partial copy exists: a later try
    # starts clean instead of "resuming" a bad file for ever.
    assert not destination.exists(), "an unverified file must never get its real name"
    assert not partial_path_for(destination).exists(), "the bad partial file must be deleted"


def test_a_connection_that_closes_early_keeps_the_part_for_next_time(tmp_path):
    # Arrange: a server that sends only the first 50 000 bytes and closes,
    # without any error, as flaky connections sometimes do.
    def half_a_file(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=FILE_BYTES[:50_000])

    downloader = HttpDownloader(httpx.MockTransport(half_a_file))
    destination = tmp_path / "weights" / "checkpoint-multi.ckpt"

    # Act: download it.
    with pytest.raises(DownloadInterruptedError):
        downloader.download(pinned_file(), destination, no_progress, never_stop)

    # Assert: reported as interrupted (not as corrupt), with the part kept.
    assert not destination.exists(), "half a file must not get the real name"
    assert partial_path_for(destination).stat().st_size == 50_000, "the part is kept to resume"


def test_a_file_without_a_pinned_hash_is_not_even_requested(tmp_path):
    # Arrange: a pin with no SHA-256 (pack.lock.json not filled in yet).
    server = FileServer()
    downloader = HttpDownloader(httpx.MockTransport(server))
    unpinned = PinnedDownload(
        url=FILE_URL, file_name="checkpoint-multi.ckpt", sha256=None, size_bytes=None
    )

    # Act: download it.
    with pytest.raises(DownloadNotPinnedError):
        downloader.download(unpinned, tmp_path / "checkpoint-multi.ckpt", no_progress, never_stop)

    # Assert: the server never heard from us.
    assert server.range_headers_seen == [], "an unpinned file must not be fetched at all"


def test_a_file_already_downloaded_and_verified_is_not_fetched_again(tmp_path):
    # Arrange: the right file is already in place from an earlier install.
    server = FileServer()
    downloader = HttpDownloader(httpx.MockTransport(server))
    destination = tmp_path / "checkpoint-multi.ckpt"
    destination.write_bytes(FILE_BYTES)

    # Act: download it "again" (a repair).
    downloader.download(pinned_file(), destination, no_progress, never_stop)

    # Assert: nothing was requested.
    assert server.range_headers_seen == [], "a verified file is reused"
