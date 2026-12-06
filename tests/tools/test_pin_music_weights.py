"""tools/pin_music_weights.py: writing the weights' SHA-256 into the lock file (LIVESTACK-87).

What this module is for: the music pack refuses to install model weights
whose SHA-256 is not pinned. The tool pins it from a copy of the file a
maintainer trusts.

What these tests prove, on a throwaway lock file and a small stand-in for
the weights: the tool records the file's name, size and SHA-256, builds
the Zenodo download URL from the name, leaves every other pin alone, and
`--check` tells pinned from not pinned.

What they do not cover: the real 446 MB file.
"""

import hashlib
import json

from tools import pin_music_weights

# Stands in for the weights file (the real one is 446 MB).
STAND_IN_WEIGHTS = b"stand-in for the Bandit v2 checkpoint " * 100


def lock_file_without_a_weights_pin(tmp_path):
    """A lock file like the real one before anybody pinned the weights."""
    lock_path = tmp_path / "pack.lock.json"
    lock_path.write_text(
        json.dumps(
            {
                "pack_version": 1,
                "uv": {
                    "version": "0.9.17",
                    "url": "https://example.test/uv.zip",
                    "sha256": "ab" * 32,
                },
                "weights": {"file_name": "checkpoint-multi.ckpt", "url": "", "sha256": None},
            }
        ),
        encoding="utf-8",
    )
    return lock_path


def test_pinning_records_the_name_size_hash_and_zenodo_url(tmp_path):
    # Arrange: an unpinned lock file and a maintainer's copy of the weights.
    lock_path = lock_file_without_a_weights_pin(tmp_path)
    weights = tmp_path / "checkpoint-multi.ckpt"
    weights.write_bytes(STAND_IN_WEIGHTS)

    # Act: run the tool on that file.
    exit_code = pin_music_weights.main([str(weights), "--lock", str(lock_path)])

    # Assert: the lock file now names the file, its size and SHA-256, and a
    # download URL inside the authors' Zenodo record; the other pins are untouched.
    pins = json.loads(lock_path.read_text(encoding="utf-8"))
    assert exit_code == 0, "the tool must succeed"
    assert pins["weights"] == {
        "file_name": "checkpoint-multi.ckpt",
        "url": "https://zenodo.org/records/12701995/files/checkpoint-multi.ckpt?download=1",
        "size_bytes": len(STAND_IN_WEIGHTS),
        "sha256": hashlib.sha256(STAND_IN_WEIGHTS).hexdigest(),
    }, "the weights block must describe exactly this file"
    assert pins["uv"]["version"] == "0.9.17", "other pins must not be touched"


def test_check_tells_pinned_from_not_pinned(tmp_path):
    # Arrange: an unpinned lock file.
    lock_path = lock_file_without_a_weights_pin(tmp_path)
    weights = tmp_path / "checkpoint-multi.ckpt"
    weights.write_bytes(STAND_IN_WEIGHTS)

    # Act: check, pin, check again.
    before = pin_music_weights.main(["--check", "--lock", str(lock_path)])
    pin_music_weights.main([str(weights), "--lock", str(lock_path)])
    after = pin_music_weights.main(["--check", "--lock", str(lock_path)])

    # Assert: exit code 1 while not pinned (so a release script can stop), 0 after.
    assert before == 1, "--check must fail while the weights are not pinned"
    assert after == 0, "--check must pass once they are"
