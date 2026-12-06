"""What ships with the worker for the music pack: pins, notices, and no weights (LIVESTACK-87).

What this module is for: João's conditions for using the Bandit v2
weights (CC BY-SA 4.0) are things a careless edit could silently break.
These tests read the real files in the repository and hold them to those
conditions.

What these tests prove:
  * the attribution is complete (model, authors, source URL, licence and
    its URL, "unmodified") in THIRD_PARTY_NOTICES.md, the copy that ships
    with the worker is identical, and the install screen's text is in it
    word for word;
  * both code licences (Apache-2.0 for the original, MIT for the vendored
    implementation) ship as full texts;
  * no model weights or audio are in the repository;
  * the weights are only ever fetched from their Zenodo record;
  * everything the pack installs is pinned to an exact version, and the
    installer tool by SHA-256;
  * every file the install needs is really in the package.

What they do not cover: whether the pinned versions work on a given GPU
(the install's self-test decides that on each PC).
"""

import re
import subprocess
from pathlib import Path

from shared.music_pack_notice import INSTALL_SCREEN_ATTRIBUTION
from worker.music_pack.pack_lock import load_pack_lock, requirements_have_hashes
from worker.music_pack.shipped_files import missing_shipped_files

REPO_ROOT = Path(__file__).resolve().parents[3]
NOTICES = REPO_ROOT / "THIRD_PARTY_NOTICES.md"
RUNTIME = REPO_ROOT / "worker" / "src" / "worker" / "music_pack" / "runtime"
SHIPPED_NOTICES = RUNTIME / "licences" / "THIRD_PARTY_NOTICES.md"
# File endings that would be model weights or recordings.
WEIGHTS_AND_AUDIO_ENDINGS = (".ckpt", ".pt", ".pth", ".chpt", ".safetensors", ".onnx", ".bin",
                             ".wav", ".mp3", ".flac", ".m4a", ".ogg")  # fmt: skip


def notices_text_on_one_line() -> str:
    """The notices with line breaks and quote marks removed, so wrapped sentences can be found."""
    text = NOTICES.read_text(encoding="utf-8").replace("\n> ", " ").replace("\n>", " ")
    return re.sub(r"\s+", " ", text)


def test_the_notices_name_the_model_its_authors_source_licence_and_unmodified():
    # Arrange and act: read the notices file at the repository root.
    notices = notices_text_on_one_line()

    # Assert: each thing João's answer 1(a) lists is there.
    assert "Bandit v2" in notices, "the model's name"
    assert "Karn N. Watcharasupat, Chih-Wei Wu and Iroro Orife" in notices, "its authors"
    assert "https://zenodo.org/records/12701995" in notices, "the weights' source URL"
    assert "CC BY-SA 4.0" in notices, "the weights' licence"
    assert "https://creativecommons.org/licenses/by-sa/4.0/" in notices, "the licence's URL"
    assert "used **unmodified**" in notices, "the statement that the weights are not changed"
    assert "does not host, bundle or redistribute" in notices, "and that we do not re-host them"


def test_the_notices_cover_both_code_licences():
    # Arrange and act: read the notices.
    notices = notices_text_on_one_line()

    # Assert: the original code (Apache-2.0) and the vendored implementation (MIT).
    assert "https://github.com/kwatcharasupat/bandit-v2" in notices, "the original repository"
    assert "Apache License 2.0" in notices, "its licence"
    assert "https://github.com/ZFTurbo/Music-Source-Separation-Training" in notices, (
        "the vendored one"
    )
    assert "MIT License, Copyright (c) 2024 Roman Solovyev (ZFTurbo)" in notices, "its licence"


def test_the_copy_that_ships_with_the_worker_is_the_same_file():
    # Arrange and act: read both copies.
    at_the_root = NOTICES.read_text(encoding="utf-8")
    shipped = SHIPPED_NOTICES.read_text(encoding="utf-8")

    # Assert: identical. (Two copies because the worker's installer only
    # packs files from inside the worker's package.) After editing one,
    # copy it over the other.
    assert shipped == at_the_root, "THIRD_PARTY_NOTICES.md and its shipped copy must not drift"


def test_the_install_screens_text_is_in_the_notices_word_for_word():
    # Arrange: the paragraphs the worker's page and Frota show before installing.
    notices = notices_text_on_one_line()

    # Act and assert: each one is in the notices exactly, so "the same text"
    # (João's answer 1b) stays true whichever one is edited.
    for paragraph in INSTALL_SCREEN_ATTRIBUTION:
        assert paragraph in notices, f"missing from the notices: {paragraph[:60]}…"


def test_both_licence_texts_ship_in_full():
    # Arrange and act: read the two licence files next to the vendored code.
    mit = (RUNTIME / "licences" / "MSST-LICENSE-MIT.txt").read_text(encoding="utf-8")
    apache = (RUNTIME / "licences" / "bandit-v2-LICENSE-Apache-2.0.txt").read_text(encoding="utf-8")

    # Assert: they are the real texts (their well-known first and last lines).
    assert mit.startswith("MIT License"), "the MIT text"
    assert "Copyright (c) 2024 Roman Solovyev (ZFTurbo)" in mit, "with its copyright line"
    assert "Apache License" in apache and "Version 2.0, January 2004" in apache, "the Apache text"
    assert "END OF TERMS AND CONDITIONS" in apache, "whole, not an excerpt"


def test_the_changed_vendored_files_say_that_they_were_changed():
    # Arrange and act: read the two vendored files this project edited.
    bandit = (RUNTIME / "bandit_v2" / "bandit.py").read_text(encoding="utf-8")
    utils = (RUNTIME / "bandit_v2" / "utils.py").read_text(encoding="utf-8")

    # Assert: each carries a marked note of the change (Apache-2.0 §4b), and
    # the two libraries the changes were made to avoid are really gone.
    assert "baja-video-pipeline:" in bandit and "baja-video-pipeline:" in utils, (
        "changes are marked"
    )
    assert "pytorch_lightning" not in bandit.replace("no pytorch_lightning", ""), (
        "no Lightning import"
    )
    assert "from librosa" not in utils, "no librosa import"


def test_no_weights_and_no_audio_are_in_the_repository():
    # Arrange: every file git tracks or would add (not ignored).
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT, check=True, capture_output=True, text=True,
    )  # fmt: skip

    # Act: keep those that look like model weights or recordings.
    forbidden = [
        name
        for name in listed.stdout.splitlines()
        if name.lower().endswith(WEIGHTS_AND_AUDIO_ENDINGS)
    ]

    # Assert: none. The weights are downloaded by each PC, never committed;
    # and this public repository holds no audio from real events.
    assert forbidden == [], "weights and audio must never be committed"


def test_the_weights_come_only_from_their_zenodo_record():
    # Arrange and act: read the real lock file that ships with the worker.
    lock = load_pack_lock()

    # Assert: the download URL is on zenodo.org, in record 12701995.
    assert lock.weights.url.startswith("https://zenodo.org/records/12701995/files/"), (
        "the weights must be fetched from the authors' published record, never a copy of ours"
    )


def test_the_installer_tool_is_pinned_by_version_and_sha256():
    # Arrange and act: read the real lock file.
    lock = load_pack_lock()

    # Assert: an exact version in the URL and a full SHA-256.
    assert lock.uv_version in lock.uv_archive.url, "the URL names the pinned version"
    assert re.fullmatch(r"[0-9a-f]{64}", lock.uv_archive.sha256), "a whole SHA-256"
    assert lock.uv_archive.url.startswith("https://github.com/astral-sh/uv/releases/download/")


def test_every_python_package_is_pinned_to_an_exact_version():
    # Arrange: the two requirement files that ship with the worker.
    lock = load_pack_lock()

    # Act: collect every requirement line (not comments, not hash lines).
    requirement_lines = []
    for requirements_file in (lock.torch_requirements, lock.pypi_requirements):
        for line in requirements_file.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith(("#", " ")):
                requirement_lines.append(line.rstrip(" \\"))

    # Assert: each is "name==version": never "latest", never a range.
    for line in requirement_lines:
        assert re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+", line), f"not pinned: {line}"
    assert "torch==2.7.1+cu128" in requirement_lines, "PyTorch's NVIDIA (CUDA 12.8) build"
    assert requirements_have_hashes(lock.pypi_requirements), "the PyPI packages are hash-pinned"


def test_every_file_an_install_needs_is_in_the_package():
    # Arrange and act: ask which of the files the pack needs are missing
    # from the worker's package (the same question BajaWorker.exe --check asks).
    missing = missing_shipped_files()

    # Assert: none.
    assert missing == [], "the script, model code, lock files and licences must all ship"
