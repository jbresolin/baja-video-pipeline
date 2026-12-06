"""Exactly what the music pack downloads, read from the files that ship with the worker.

`pack.lock.json` pins the installer tool (uv, by version and SHA-256), the
Python version, the two package indexes and the model weights (URL, size,
SHA-256). The two `requirements-*.lock` files pin every Python package.
Nothing about an install is decided at run time: two PCs with the same
worker version install the same bytes.

The weights are only ever downloaded from their published source (Zenodo
record 12701995), never from a copy of ours: João's answer 1 to the brief.
"""

import hashlib
import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

PACK_LOCK_FILE_NAME = "pack.lock.json"
TORCH_REQUIREMENTS_FILE_NAME = "requirements-torch-nvidia.lock"
PYPI_REQUIREMENTS_FILE_NAME = "requirements-pypi.lock"


@dataclass(frozen=True)
class PinnedDownload:
    """One file to download. `sha256` None = not pinned yet: it is then refused, not trusted."""

    url: str
    file_name: str
    sha256: str | None
    size_bytes: int | None

    @property
    def is_pinned(self) -> bool:
        return self.sha256 is not None


@dataclass(frozen=True)
class PackLock:
    pack_version: int
    uv_version: str
    uv_archive: PinnedDownload
    python_version: str
    torch_index_url: str
    pypi_index_url: str
    weights: PinnedDownload
    torch_requirements: Path
    pypi_requirements: Path

    def fingerprint(self) -> str:
        """Changes whenever anything pinned changes; an install made from other pins is redone."""
        digest = hashlib.sha256()
        digest.update(json.dumps([self.pack_version, self.uv_archive.sha256]).encode())
        digest.update(json.dumps([self.python_version, self.weights.sha256]).encode())
        digest.update(self.torch_requirements.read_bytes())
        digest.update(self.pypi_requirements.read_bytes())
        return digest.hexdigest()[:16]


def shipped_files_folder() -> Path:
    """The folder of this package on disk (also inside the frozen worker)."""
    return Path(str(resources.files("worker.music_pack")))


def requirements_have_hashes(requirements_file: Path) -> bool:
    """True when the lock file pins files by hash (then pip is told to require them)."""
    return "--hash=sha256:" in requirements_file.read_text(encoding="utf-8")


def load_pack_lock(folder: Path | None = None) -> PackLock:
    folder = folder or shipped_files_folder()
    pins = json.loads((folder / PACK_LOCK_FILE_NAME).read_text(encoding="utf-8"))
    uv_pins, weights_pins = pins["uv"], pins["weights"]
    return PackLock(
        pack_version=pins["pack_version"],
        uv_version=uv_pins["version"],
        uv_archive=PinnedDownload(
            url=uv_pins["url"],
            file_name=uv_pins["url"].rsplit("/", 1)[-1],
            sha256=uv_pins["sha256"],
            size_bytes=uv_pins["size_bytes"],
        ),
        python_version=pins["python_version"],
        torch_index_url=pins["torch_index_url"],
        pypi_index_url=pins["pypi_index_url"],
        weights=PinnedDownload(
            url=weights_pins["url"],
            file_name=weights_pins["file_name"],
            sha256=weights_pins["sha256"],
            size_bytes=weights_pins["size_bytes"],
        ),
        torch_requirements=folder / TORCH_REQUIREMENTS_FILE_NAME,
        pypi_requirements=folder / PYPI_REQUIREMENTS_FILE_NAME,
    )
