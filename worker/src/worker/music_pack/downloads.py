"""Download one pinned file: resumable, and checked by SHA-256 before it is trusted.

The pack's big downloads (the 446 MB weights above all) happen on
volunteers' home connections. So:

  * the bytes go into a hidden ".<name>.part" file; an interrupted
    download keeps it, and the next try asks the server only for the rest
    (HTTP Range);
  * the file gets its real name only after its size and SHA-256 match the
    pin. A file with its real name is therefore always the right file;
  * a wrong hash deletes the partial file (resuming a corrupt file would
    never end well) and says so;
  * a file that is not pinned (no SHA-256 in pack.lock.json) is refused
    outright: nothing unverified is ever installed.

Tests replace `HttpDownloader` with a fake, and test it against an
in-memory server.
"""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import httpx

from worker.music_pack.pack_lock import PinnedDownload

CHUNK_BYTES = 1024 * 1024
DOWNLOAD_TIMEOUT = httpx.Timeout(60.0, connect=20.0)

# Called with (bytes so far, total bytes or None when the server did not say).
ProgressCallback = Callable[[int, int | None], None]
# Returns True when the worker is shutting down and the download must stop.
StopCheck = Callable[[], bool]


class DownloadError(Exception):
    """A download did not end with a verified file."""


class DownloadInterruptedError(DownloadError):
    """The connection failed or the worker is stopping; the partial file is kept."""


class DownloadHashMismatchError(DownloadError):
    """The whole file arrived but is not the pinned one; the partial file was deleted."""


class DownloadNotPinnedError(DownloadError):
    """pack.lock.json has no SHA-256 for this file: it is not downloaded at all."""


class Downloader(Protocol):
    def download(
        self,
        pinned: PinnedDownload,
        destination: Path,
        on_progress: ProgressCallback,
        should_stop: StopCheck,
    ) -> None:
        """Leave the verified file at `destination`, or raise a DownloadError."""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def partial_path_for(destination: Path) -> Path:
    return destination.with_name(f".{destination.name}.part")


class HttpDownloader:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        """`transport` exists for tests (an in-memory server)."""
        self._transport = transport

    def download(
        self,
        pinned: PinnedDownload,
        destination: Path,
        on_progress: ProgressCallback,
        should_stop: StopCheck,
    ) -> None:
        if not pinned.is_pinned:
            raise DownloadNotPinnedError(f"{pinned.file_name} has no pinned SHA-256")
        if destination.exists() and sha256_of(destination) == pinned.sha256:
            return  # already here from an earlier install
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = partial_path_for(destination)
        try:
            self._fetch_rest(pinned, partial, on_progress, should_stop)
        except httpx.HTTPError as error:
            raise DownloadInterruptedError(f"{pinned.file_name}: {error}") from error
        self._check(pinned, partial)
        os.replace(partial, destination)

    def _fetch_rest(
        self,
        pinned: PinnedDownload,
        partial: Path,
        on_progress: ProgressCallback,
        should_stop: StopCheck,
    ) -> None:
        already_here = partial.stat().st_size if partial.exists() else 0
        if pinned.size_bytes is not None and already_here == pinned.size_bytes:
            return  # everything arrived last time; only the check is left
        headers = {"Range": f"bytes={already_here}-"} if already_here else {}
        client = httpx.Client(
            transport=self._transport, timeout=DOWNLOAD_TIMEOUT, follow_redirects=True
        )
        with client, client.stream("GET", pinned.url, headers=headers) as response:
            if response.status_code == 200:
                # The server sent the whole file (it ignored Range): start over.
                already_here = 0
                mode = "wb"
            elif response.status_code == 206:
                mode = "ab"
            else:
                raise DownloadInterruptedError(
                    f"{pinned.file_name}: the server answered {response.status_code}"
                )
            received = already_here
            with partial.open(mode) as file:
                for chunk in response.iter_bytes(CHUNK_BYTES):
                    if should_stop():
                        raise DownloadInterruptedError(f"{pinned.file_name}: worker stopping")
                    file.write(chunk)
                    received += len(chunk)
                    on_progress(received, pinned.size_bytes)

    @staticmethod
    def _check(pinned: PinnedDownload, partial: Path) -> None:
        size = partial.stat().st_size
        if pinned.size_bytes is not None and size < pinned.size_bytes:
            # The connection closed early without an error: resume next time.
            raise DownloadInterruptedError(
                f"{pinned.file_name}: {size} of {pinned.size_bytes} bytes arrived"
            )
        actual = sha256_of(partial)
        if actual != pinned.sha256:
            partial.unlink()
            raise DownloadHashMismatchError(
                f"{pinned.file_name}: SHA-256 {actual} is not the pinned {pinned.sha256}"
            )
