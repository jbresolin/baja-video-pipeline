"""Pin the Bandit v2 weights' SHA-256 in the music pack's lock file (LIVESTACK-87).

The music pack only installs weights whose SHA-256 is written in
worker/src/worker/music_pack/pack.lock.json. This tool writes it, from a
copy of the weights you trust: the file you downloaded from the authors'
Zenodo record (https://zenodo.org/records/12701995) and tested.

    uv run python tools/pin_music_weights.py D:\\modelos\\checkpoint-multi.ckpt

It records the file's name, size and SHA-256, and builds the download URL
from the name (Zenodo's "files/<name>?download=1" form). Nothing is
downloaded and nothing is uploaded; the weights never enter the
repository. Commit the changed pack.lock.json.

`--check` only reports whether the weights are pinned (exit code 1 when
they are not), without changing anything.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACK_LOCK_PATH = REPO_ROOT / "worker" / "src" / "worker" / "music_pack" / "pack.lock.json"
ZENODO_FILE_URL = "https://zenodo.org/records/12701995/files/{file_name}?download=1"
READ_CHUNK_BYTES = 1024 * 1024


def sha256_and_size_of(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as file:
        while chunk := file.read(READ_CHUNK_BYTES):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def pinned_weights_entry(weights_file: Path) -> dict:
    """The "weights" block of pack.lock.json for this file."""
    sha256, size_bytes = sha256_and_size_of(weights_file)
    return {
        "file_name": weights_file.name,
        "url": ZENODO_FILE_URL.format(file_name=weights_file.name),
        "size_bytes": size_bytes,
        "sha256": sha256,
    }


def write_pin(lock_path: Path, weights_file: Path) -> dict:
    """Replace the lock file's "weights" block; returns the new block."""
    pins = json.loads(lock_path.read_text(encoding="utf-8"))
    pins["weights"] = pinned_weights_entry(weights_file)
    lock_path.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8")
    return pins["weights"]


def weights_are_pinned(lock_path: Path) -> bool:
    pins = json.loads(lock_path.read_text(encoding="utf-8"))
    return bool(pins["weights"].get("sha256"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("weights_file", nargs="?", type=Path, help="your copy of the weights")
    parser.add_argument("--check", action="store_true", help="only say whether they are pinned")
    parser.add_argument("--lock", type=Path, default=PACK_LOCK_PATH, help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)

    if arguments.check:
        pinned = weights_are_pinned(arguments.lock)
        print("the weights are pinned" if pinned else "the weights are NOT pinned yet")
        return 0 if pinned else 1
    if arguments.weights_file is None or not arguments.weights_file.is_file():
        parser.error("give the path of your copy of the weights file")
    entry = write_pin(arguments.lock, arguments.weights_file)
    print(f"pinned {entry['file_name']}: {entry['size_bytes']} bytes, sha256 {entry['sha256']}")
    print(f"download URL: {entry['url']}")
    print(f"now commit {arguments.lock}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
