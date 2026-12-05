"""Assets: the font and image files a layout uses, found by their content hash.

A layout and its theme never name a file path. They name an asset by the
SHA-256 of its bytes ("sha256:9f2c…"), so the same reference means the
same file on every PC, and a changed file is a different asset.

An AssetStore answers "where is the file with this hash?". FolderAssets
is the store used today: it hashes every file of one folder (the worker's
vendored theme folder) once and serves them from there. When assets move
to the VPS, a store that downloads and caches by hash takes its place and
nothing else changes.
"""

from pathlib import Path
from typing import Protocol

from shared.hashing import sha256_of_file
from shared.layout_engine.errors import MissingAssetError

HASH_PREFIX = "sha256:"


def asset_reference(path: Path) -> str:
    """The reference of a file: "sha256:" and the SHA-256 of its bytes in hex."""
    return HASH_PREFIX + sha256_of_file(path)


class AssetStore(Protocol):
    """Anything that can find an asset's file by its reference."""

    def path_of(self, reference: str) -> Path:
        """The file with this content hash; MissingAssetError when there is none."""
        ...


class FolderAssets:
    """The assets found in one folder, by the hash of each file in it."""

    def __init__(self, folder: Path):
        self.folder = folder
        self._paths: dict[str, Path] | None = None

    def path_of(self, reference: str) -> Path:
        """The file of the folder with this content hash."""
        if self._paths is None:
            # Hashed once, on first use: the folder is small (two fonts today).
            files = sorted(path for path in self.folder.iterdir() if path.is_file())
            self._paths = {asset_reference(path): path for path in files}
        if reference not in self._paths:
            raise MissingAssetError(f"no file in {self.folder} has the content hash {reference}")
        return self._paths[reference]
