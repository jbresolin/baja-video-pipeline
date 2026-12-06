"""The music pack's files that must ship inside every worker build.

They are not Python modules of the worker (the pack's own Python runs the
script), so nothing fails at import time when a build leaves them out:
the first install on a volunteer's PC would. `BajaWorker.exe --check`
therefore asks this module, and CI runs that on the frozen exe.
"""

from pathlib import Path

from worker.music_pack.pack_lock import (
    PACK_LOCK_FILE_NAME,
    PYPI_REQUIREMENTS_FILE_NAME,
    TORCH_REQUIREMENTS_FILE_NAME,
    shipped_files_folder,
)

# Relative to the worker.music_pack package folder.
SHIPPED_FILES = (
    PACK_LOCK_FILE_NAME,
    TORCH_REQUIREMENTS_FILE_NAME,
    PYPI_REQUIREMENTS_FILE_NAME,
    "runtime/separate_stems.py",
    "runtime/chunked_separation.py",
    "runtime/checkpoint_weights.py",
    "runtime/batch_size.py",
    "runtime/bandit_v2_settings.py",
    "runtime/bandit_v2/bandit.py",
    "runtime/bandit_v2/bandsplit.py",
    "runtime/bandit_v2/film.py",
    "runtime/bandit_v2/maskestim.py",
    "runtime/bandit_v2/tfmodel.py",
    "runtime/bandit_v2/utils.py",
    "runtime/licences/THIRD_PARTY_NOTICES.md",
    "runtime/licences/MSST-LICENSE-MIT.txt",
    "runtime/licences/bandit-v2-LICENSE-Apache-2.0.txt",
)


def missing_shipped_files(folder: Path | None = None) -> list[str]:
    """The files of SHIPPED_FILES this build does not have (empty = complete)."""
    folder = folder or shipped_files_folder()
    return [name for name in SHIPPED_FILES if not (folder / name).is_file()]
