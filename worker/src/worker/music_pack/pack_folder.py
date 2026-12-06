"""Where the music pack keeps its files: <working folder>/music_pack/.

    music_pack/
        record.json        how far the install got (worker.music_pack.pack_record)
        uv/uv.exe          the pinned installer tool
        python/            the Python that uv downloaded for the pack
        cache/             uv's download cache (what makes "Reparar" quick)
        venv/              the pack's environment: PyTorch and friends
        weights/<file>     the Bandit v2 weights, exactly as published
        licences/          the notices, kept with the pack
        selftest/          the self-test's audio, rewritten at each test

It lives in the working folder because that is the disk the volunteer
chose for big files (the pack is about 5.4 GB). It does not count against
the storage cap, which is about videos; the install button says the size.
"""

import os
from dataclasses import dataclass
from pathlib import Path

MUSIC_PACK_FOLDER_NAME = "music_pack"


@dataclass(frozen=True)
class PackFolder:
    root: Path

    @property
    def record_file(self) -> Path:
        return self.root / "record.json"

    @property
    def uv_folder(self) -> Path:
        return self.root / "uv"

    @property
    def uv_program(self) -> Path:
        return self.uv_folder / ("uv.exe" if os.name == "nt" else "uv")

    @property
    def python_installs(self) -> Path:
        return self.root / "python"

    @property
    def download_cache(self) -> Path:
        return self.root / "cache"

    @property
    def environment(self) -> Path:
        return self.root / "venv"

    @property
    def environment_python(self) -> Path:
        """The pack's own python: Scripts\\python.exe on Windows, bin/python elsewhere."""
        if os.name == "nt":
            return self.environment / "Scripts" / "python.exe"
        return self.environment / "bin" / "python"

    @property
    def weights_folder(self) -> Path:
        return self.root / "weights"

    @property
    def licences_folder(self) -> Path:
        return self.root / "licences"

    @property
    def self_test_folder(self) -> Path:
        return self.root / "selftest"


def pack_folder_in(working_folder: Path) -> PackFolder:
    return PackFolder(working_folder / MUSIC_PACK_FOLDER_NAME)
