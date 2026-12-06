"""Installing, repairing and removing the music pack on a worker PC (LIVESTACK-87).

What this module is for: the optional "music pack" is a 5 GB install that
happens on volunteers' PCs, over home internet, while nobody watches. It
must survive everything that goes wrong there and always say truthfully
where it is.

What these tests prove, with fake downloads and fake commands
(pack_fakes.py), so nothing real is downloaded:
  * a full install goes through its seven steps and ends "ready", and
    only then does the PC say it can remove music;
  * each thing that goes wrong (connection lost, corrupt file, disk full,
    a failing command, a failing self-test, weights without a pinned
    SHA-256) ends in "failed" with a sentence a volunteer can act on, and
    "Reparar" continues from where it stopped without redoing the rest;
  * a restart half way is resumed;
  * a PC without an NVIDIA GPU is never offered the install;
  * removing deletes the files.

What they do not cover: real downloads (test_downloads.py), the real
separation (test_separation_contract.py and the slow real test).
"""

from shared.models import MusicPackState
from tests.worker.music_pack.pack_fakes import (
    GIGABYTE,
    MEASURED_SPEED,
    NO_GPU,
    build_test_pack,
    test_lock,
)
from worker.music_pack.install_steps import (
    DISK_FULL,
    DOWNLOAD_CORRUPT,
    DOWNLOAD_INTERRUPTED,
    INSTALL_STEP_NAMES,
    NOT_ENOUGH_DISK,
    WEIGHTS_NOT_PINNED,
)
from worker.music_pack.pack_record import load_record

WEIGHTS_FILE = "checkpoint-multi.ckpt"


def test_a_pc_with_a_gpu_and_no_pack_starts_as_absent(tmp_path):
    # Arrange: a PC with a supported NVIDIA card where nobody installed anything.
    test = build_test_pack(tmp_path)

    # Act: ask where the pack is.
    status = test.pack.status()

    # Assert: it could be installed and is not; the PC cannot remove music yet.
    assert status.state == MusicPackState.ABSENT, "nothing is installed yet"
    assert status.gpu_name == "NVIDIA GeForce RTX 3060", "the page shows which GPU was found"
    assert test.pack.render_features() == [], "without the pack the PC must not claim the ability"


def test_a_full_install_runs_every_step_and_ends_ready(tmp_path):
    # Arrange: the same PC.
    test = build_test_pack(tmp_path)

    # Act: the volunteer presses "Instalar remoção de música".
    started = test.pack.start_install()

    # Assert: it started; every step is recorded as finished, in order; the
    # pack is ready with the speed the self-test measured; and from now on
    # the PC declares that it can remove music.
    status = test.pack.status()
    record = load_record(test.pack.folder.record_file)
    assert started is True, "the install must start"
    assert record.finished_steps == INSTALL_STEP_NAMES, "all seven steps, in order"
    assert status.state == MusicPackState.READY, "a finished install is ready"
    assert status.speed_x_realtime == MEASURED_SPEED, "the measured speed is kept"
    assert test.pack.render_features() == ["music_removal"], "a ready pack is declared"


def test_the_install_downloads_only_the_pinned_files_and_keeps_uv_inside_the_pack(tmp_path):
    # Arrange: a PC about to install.
    test = build_test_pack(tmp_path)

    # Act: install.
    test.pack.start_install()

    # Assert: exactly two downloads (the installer tool, then the weights);
    # three commands (create the Python environment, install PyTorch from
    # its index, install the rest from PyPI); and every command was told to
    # keep its files inside the pack's folder, not in the volunteer's profile.
    pack_root = str(test.pack.folder.root)
    assert test.downloader.downloaded == ["uv.zip", WEIGHTS_FILE], "two downloads, in this order"
    command_lines = [" ".join(command) for command in test.commands.commands]
    assert len(command_lines) == 3, "three commands: python, torch, packages"
    assert " venv " in command_lines[0], "first the pack's own Python environment"
    assert "torch.example.test" in command_lines[1], "then PyTorch from its own index"
    assert "pypi.example.test" in command_lines[2], "then the other packages from PyPI"
    assert "--require-hashes" in command_lines[2], "hash-pinned packages are installed as such"
    assert all("--no-deps" in line for line in command_lines[1:]), (
        "nothing that is not in the lock files may be installed"
    )
    for environment in test.commands.environments:
        assert environment["UV_CACHE_DIR"].startswith(pack_root), "the cache stays in the pack"
        assert environment["UV_PYTHON_INSTALL_DIR"].startswith(pack_root), "so does its Python"


def test_the_licences_are_kept_in_the_packs_folder(tmp_path):
    # Arrange and act: a finished install.
    test = build_test_pack(tmp_path)
    test.pack.start_install()

    # Assert: the notices that ship with the worker were copied next to the pack.
    kept = test.pack.folder.licences_folder / "THIRD_PARTY_NOTICES.md"
    assert kept.is_file(), "the attribution must be kept with the pack (CC BY-SA 4.0)"


def test_a_lost_connection_fails_with_a_sentence_and_repair_continues(tmp_path):
    # Arrange: the internet drops while the 446 MB weights are coming down.
    test = build_test_pack(tmp_path)
    test.downloader.fail_next[WEIGHTS_FILE] = "interrupted"

    # Act: install; then, once the page shows the problem, press "Reparar".
    test.pack.start_install()
    after_the_drop = test.pack.status()
    commands_before_repair = len(test.commands.commands)
    test.pack.start_install()
    after_the_repair = test.pack.status()

    # Assert: first "failed", saying it was the download and that Reparar
    # continues; the PC does not claim the ability meanwhile. After the
    # repair it is ready, and the repair did not reinstall PyTorch (no new
    # commands were run: only the weights were missing).
    assert after_the_drop.state == MusicPackState.FAILED, "an interrupted install is 'failed'"
    assert after_the_drop.problem == DOWNLOAD_INTERRUPTED.format(what="pesos do modelo (446 MB)")
    assert after_the_repair.state == MusicPackState.READY, "Reparar must finish the install"
    assert len(test.commands.commands) == commands_before_repair, (
        "the steps already done must not run again"
    )


def test_a_corrupt_download_is_refused(tmp_path):
    # Arrange: the weights arrive whole but are not the pinned file (their
    # SHA-256 differs): a damaged or tampered download.
    test = build_test_pack(tmp_path)
    test.downloader.fail_next[WEIGHTS_FILE] = "wrong_hash"

    # Act: install.
    test.pack.start_install()

    # Assert: failed with the "does not match" sentence; never ready.
    status = test.pack.status()
    assert status.state == MusicPackState.FAILED, "a file with the wrong hash is never used"
    assert status.problem == DOWNLOAD_CORRUPT.format(what="pesos do modelo (446 MB)")
    assert test.pack.render_features() == [], "the PC must not claim the ability"


def test_weights_without_a_pinned_sha256_are_never_downloaded(tmp_path):
    # Arrange: a worker build whose pack.lock.json has no SHA-256 for the
    # weights yet (nobody ran tools/pin_music_weights.py).
    test = build_test_pack(tmp_path, lock=test_lock(tmp_path, weights_sha256=None))

    # Act: install.
    test.pack.start_install()

    # Assert: it stops at the weights and says why; nothing unverified was fetched.
    status = test.pack.status()
    assert status.state == MusicPackState.FAILED, "unpinned weights stop the install"
    assert status.problem == WEIGHTS_NOT_PINNED, "the page must say the SHA-256 is missing"
    assert WEIGHTS_FILE not in test.downloader.downloaded, "nothing unverified is downloaded"


def test_too_little_free_disk_is_refused_before_anything_is_downloaded(tmp_path):
    # Arrange: only 3 GB free on the working folder's disk; the install needs 12.
    test = build_test_pack(tmp_path, free_disk_bytes=3 * GIGABYTE)

    # Act: install.
    test.pack.start_install()

    # Assert: failed at once with the space sentence; no download was started.
    status = test.pack.status()
    assert status.state == MusicPackState.FAILED, "an install that cannot fit must not start"
    assert status.problem == NOT_ENOUGH_DISK, "the page must say how much space is needed"
    assert test.downloader.downloaded == [], "nothing may be downloaded first"


def test_a_disk_that_fills_up_half_way_says_so_and_repair_works_after_cleaning(tmp_path):
    # Arrange: the disk fills up while PyTorch is being unpacked.
    test = build_test_pack(tmp_path)
    test.commands.raise_disk_full_on = "torch.example.test"

    # Act: install; the volunteer frees space; "Reparar".
    test.pack.start_install()
    while_full = test.pack.status()
    test.commands.raise_disk_full_on = None
    test.pack.start_install()

    # Assert: "disk full" first, ready after the repair.
    assert while_full.state == MusicPackState.FAILED, "a full disk fails the install"
    assert while_full.problem == DISK_FULL, "the page must say the disk filled up"
    assert test.pack.status().state == MusicPackState.READY, "Reparar finishes it afterwards"


def test_a_failing_command_shows_its_last_lines(tmp_path):
    # Arrange: installing PyTorch fails (say, the index is unreachable).
    test = build_test_pack(tmp_path)
    test.commands.exit_codes["torch.example.test"] = 2

    # Act: install.
    test.pack.start_install()

    # Assert: failed, naming the step, the exit code and the tool's last lines.
    status = test.pack.status()
    assert status.state == MusicPackState.FAILED, "a failing command fails the install"
    assert "torch" in status.problem, "the sentence must name the step"
    assert "código 2" in status.problem, "and the exit code"
    assert "something failed" in status.problem, "and what the tool said"


def test_a_failing_self_test_means_not_ready(tmp_path):
    # Arrange: everything installs, but the trial separation fails on this
    # PC's GPU (an old card PyTorch no longer supports, for one).
    test = build_test_pack(tmp_path)
    test.self_test_problem.append("O teste da remoção de música neste PC falhou: CUDA error")

    # Act: install.
    test.pack.start_install()

    # Assert: failed with the test's sentence. Files on disk are not enough:
    # the PC must prove it can separate before it is offered such clips.
    status = test.pack.status()
    assert status.state == MusicPackState.FAILED, "no passing self-test, no ready pack"
    assert "CUDA error" in status.problem, "the reason must reach the page"
    assert test.pack.render_features() == [], "the PC must not claim the ability"


def test_an_install_cut_short_by_a_restart_is_resumed_at_the_next_start(tmp_path):
    # Arrange: an install that got as far as PyTorch when the PC restarted.
    # Simulated by a record that says "wanted, three steps done, no problem".
    test = build_test_pack(tmp_path)
    test.downloader.fail_next[WEIGHTS_FILE] = "interrupted"
    test.pack.start_install()
    record_file = test.pack.folder.record_file
    record = load_record(record_file)
    record.problem = None  # a restart leaves no problem behind, only missing steps
    from worker.music_pack.pack_record import save_record

    save_record(record_file, record)

    # Act: the worker starts again and looks for an interrupted install.
    test.pack.resume_interrupted_install()

    # Assert: it went on by itself and finished.
    assert test.pack.status().state == MusicPackState.READY, "the install must be resumed"


def test_an_install_that_failed_is_not_retried_by_itself_at_every_start(tmp_path):
    # Arrange: an install that failed with a problem (a corrupt download).
    test = build_test_pack(tmp_path)
    test.downloader.fail_next[WEIGHTS_FILE] = "wrong_hash"
    test.pack.start_install()
    downloads_so_far = list(test.downloader.downloaded)

    # Act: the worker restarts.
    test.pack.resume_interrupted_install()

    # Assert: still failed, nothing tried again. A person presses "Reparar"
    # when the cause is fixed; a loop of downloads at every start is not that.
    assert test.pack.status().state == MusicPackState.FAILED, "a failed install waits for a person"
    assert test.downloader.downloaded == downloads_so_far, "no new download by itself"


def test_a_pc_without_an_nvidia_gpu_is_unsupported_and_cannot_install(tmp_path):
    # Arrange: an office laptop with integrated graphics.
    test = build_test_pack(tmp_path, gpu=NO_GPU)

    # Act: look at the status, and try to install anyway (as Frota might).
    status = test.pack.status()
    started = test.pack.start_install()

    # Assert: "unsupported" with the reason; the install does not start and
    # nothing is downloaded.
    assert status.state == MusicPackState.UNSUPPORTED, "no NVIDIA GPU, no pack"
    assert "NVIDIA" in status.problem, "the page must say why"
    assert started is False, "the install must not start"
    assert test.downloader.downloaded == [], "nothing may be downloaded"


def test_removing_deletes_the_files_and_the_ability(tmp_path):
    # Arrange: an installed, ready pack.
    test = build_test_pack(tmp_path)
    test.pack.start_install()
    weights = test.pack.folder.weights_folder / WEIGHTS_FILE
    assert weights.is_file(), "the weights are on disk after the install"

    # Act: "Remover".
    test.pack.start_remove()

    # Assert: the weights and the environment are gone, the state is
    # "absent" again, and the PC no longer claims the ability.
    assert not weights.exists(), "the weights must be deleted"
    assert not test.pack.folder.environment.exists(), "the environment must be deleted"
    assert test.pack.status().state == MusicPackState.ABSENT, "back to 'not installed'"
    assert test.pack.render_features() == [], "the PC must stop claiming the ability"


def test_a_worker_update_with_new_pins_makes_the_pack_not_ready_until_redone(tmp_path):
    # Arrange: a pack installed by the previous worker version...
    test = build_test_pack(tmp_path)
    test.pack.start_install()
    assert test.pack.status().state == MusicPackState.READY
    # ...and a worker update that pins another PyTorch version.
    test.pack.lock.torch_requirements.write_text("torch==2.8.0+cu128\n", encoding="utf-8")

    # Act: the updated worker starts, sees the install no longer matches
    # its pins, and resumes.
    not_matching = test.pack.status()
    test.pack.resume_interrupted_install()

    # Assert: not ready while it does not match (a half-updated pack must
    # not be used), ready again after the automatic redo.
    assert not_matching.state == MusicPackState.ABSENT, "an install from other pins is not ready"
    assert test.pack.status().state == MusicPackState.READY, "the update redoes it by itself"
