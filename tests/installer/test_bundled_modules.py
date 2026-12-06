"""The frozen exe's module list (installer/baja_installer/bundled_modules.py).

PyInstaller only bundles modules it can see being imported. The build
passes this list as hidden imports and `BajaWorker.exe --check` imports
every entry, so these tests make sure, on Linux, that the list is complete
and that every entry really imports.
"""

import importlib
from pathlib import Path

from baja_installer import build_info
from baja_installer.bundled_modules import (
    RUNTIME_IMPORTED_MODULES,
    discover_bundled_modules,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
# Python files that ship with the worker but are never imported by it: the
# music pack's own Python runs them (LIVESTACK-87). The folder has no
# __init__.py, so it is not a package of the worker; the build copies it as
# plain files (installer/build.py, PLAIN_FILE_FOLDERS).
MUSIC_PACK_RUNTIME_FOLDER = ("worker", "music_pack", "runtime")


def module_names_on_disk(source_root: Path, package: str) -> set[str]:
    """Every .py file under source_root/package, as a dotted module name."""
    names = set()
    for path in (source_root / package).rglob("*.py"):
        parts = path.relative_to(source_root).with_suffix("").parts
        if parts[: len(MUSIC_PACK_RUNTIME_FOLDER)] == MUSIC_PACK_RUNTIME_FOLDER:
            continue
        if parts[-1] == "__init__":
            parts = parts[:-1]
        names.add(".".join(parts))
    return names


def test_every_module_in_the_frozen_list_imports():
    # This is the same list --check imports inside the exe. If one of them
    # fails here, the exe would fail on a volunteer's PC.
    failures = []
    for name in build_info.bundled_modules():
        try:
            importlib.import_module(name)
        except Exception as error:
            failures.append(f"{name}: {error!r}")
    assert failures == []


def test_every_worker_and_shared_module_is_in_the_list():
    # Walk the source folders independently of the code under test and
    # check nothing was left out (e.g. a new module added next month).
    on_disk = module_names_on_disk(REPO_ROOT / "worker" / "src", "worker")
    on_disk |= module_names_on_disk(REPO_ROOT / "shared" / "src", "shared")
    on_disk = {name for name in on_disk if not name.startswith("shared.testing")}

    assert on_disk - set(discover_bundled_modules()) == set()


def test_the_music_packs_scripts_are_not_modules_of_the_worker():
    # Arrange: the folder with the script and model code that the music
    # pack's own Python runs. It needs PyTorch, which the worker's exe
    # does not have.
    runtime_folder = REPO_ROOT.joinpath("worker", "src", *MUSIC_PACK_RUNTIME_FOLDER)

    # Act: ask for the list of modules the exe imports at its self-check.
    bundled = discover_bundled_modules()

    # Assert: the folder is not a package (no __init__.py), so nothing in
    # it is on that list. If it were, BajaWorker.exe --check would try to
    # import PyTorch and fail on every PC.
    assert not (runtime_folder / "__init__.py").exists(), (
        "runtime/ must not be a Python package of the worker"
    )
    assert not any("music_pack.runtime" in name for name in bundled), (
        "the pack's scripts must not be imported by the frozen worker"
    )


def test_test_helpers_are_not_bundled():
    # shared.testing holds fakes for the test suite; the exe does not need it.
    assert not any(name.startswith("shared.testing") for name in discover_bundled_modules())


def test_uvicorns_run_time_imports_are_listed():
    # uvicorn imports these by name from strings, which PyInstaller cannot
    # see; without them the setup page (port 8700) would not start.
    modules = set(discover_bundled_modules())
    assert set(RUNTIME_IMPORTED_MODULES) <= modules
    assert {"uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.lifespan.on"} <= modules


def test_the_generated_build_info_module_is_always_bundled():
    # build.py writes baja_installer/_build_info.py just before freezing;
    # it must be a hidden import even though it does not exist in git.
    assert "baja_installer._build_info" in discover_bundled_modules()


def test_from_source_the_build_info_says_it_is_not_a_build():
    # Running from the repo (not frozen), there is no stamped file.
    assert build_info.VERSION == "0.0.0+source"
    assert "baja_installer._build_info" not in build_info.bundled_modules()
