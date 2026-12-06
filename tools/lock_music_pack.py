"""Regenerate the music pack's Python lock files (LIVESTACK-87).

The pack installs from two files next to worker/music_pack/pack.lock.json:

  requirements-pypi.lock           everything from PyPI, with SHA-256 hashes
  requirements-torch-nvidia.lock   torch and torchaudio for CUDA, from
                                   PyTorch's own index

Run this when changing a version in PACKAGES below:

    uv run python tools/lock_music_pack.py                  # the PyPI file
    uv run python tools/lock_music_pack.py --torch-hashes   # also hash-pin the torch file

`--torch-hashes` needs a machine that can reach download.pytorch.org. The
first version of the torch file was written without hashes because the
machine it was made on could not; versions are exact either way.

It only runs `uv pip compile` (resolving for Windows x86-64, Python 3.12)
and rewrites the two files with their explanatory headers. Review the
diff and commit it.
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACK_FOLDER = REPO_ROOT / "worker" / "src" / "worker" / "music_pack"
PYPI_LOCK = PACK_FOLDER / "requirements-pypi.lock"
TORCH_LOCK = PACK_FOLDER / "requirements-torch-nvidia.lock"

TORCH_VERSION = "2.7.1"
CUDA_BUILD = "cu128"
TORCH_INDEX_URL = f"https://download.pytorch.org/whl/{CUDA_BUILD}"
TORCH_PACKAGES = ("torch", "torchaudio")
# What the pack's script imports besides torch: numpy (below 2.4, the range
# torch 2.7 was tested with) and soundfile for reading and writing WAV.
PACKAGES = [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}", "numpy<2.4", "soundfile"]

PLATFORM_ARGUMENTS = [
    "--python-platform", "x86_64-pc-windows-msvc",
    "--python-version", "3.12",
    "--generate-hashes",
    "--no-header",
    "--no-annotate",
]  # fmt: skip

PYPI_HEADER = """\
# The music pack's Python packages that come from PyPI (LIVESTACK-87, design §52).
#
# Every package is pinned to one version with the SHA-256 of its files, so
# every PC installs exactly the same bytes: installed with
#   uv pip install --no-deps --require-hashes --index-url https://pypi.org/simple -r <this file>
# PyTorch itself is in requirements-torch-nvidia.lock (another index).
#
# Made with tools/lock_music_pack.py (uv pip compile for Windows x86-64,
# Python 3.12). Do not edit by hand.
"""
TORCH_HEADER = f"""\
# PyTorch for NVIDIA GPUs, for the music pack (LIVESTACK-87, design §52).
#
# From PyTorch's own index for CUDA 12.8, the build that also runs on RTX 50
# cards (the test PC was an RTX 5080):
#   uv pip install --no-deps --require-hashes --index-url {TORCH_INDEX_URL} -r <this file>
# Their other dependencies are pinned in requirements-pypi.lock.
#
# Made with tools/lock_music_pack.py --torch-hashes. Do not edit by hand.
"""


def compile_requirements(requirements: list[str], extra_arguments: list[str]) -> str:
    """`uv pip compile` of `requirements` for the pack's platform; returns the lock text."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "requirements.in"
        source.write_text("\n".join(requirements) + "\n", encoding="utf-8")
        finished = subprocess.run(
            ["uv", "pip", "compile", str(source), *PLATFORM_ARGUMENTS, *extra_arguments],
            check=True,
            capture_output=True,
            text=True,
        )
    return finished.stdout


def split_into_packages(lock_text: str) -> dict[str, str]:
    """Package name → its block of lines ("name==version \\" and its hashes)."""
    blocks: dict[str, str] = {}
    current_name = None
    for line in lock_text.splitlines():
        is_first_line_of_a_package = bool(line) and not line.startswith((" ", "#"))
        if is_first_line_of_a_package:
            current_name = line.split("==")[0]
            blocks[current_name] = line
        elif current_name is not None and line.strip():
            blocks[current_name] += "\n" + line
    return blocks


def write_pypi_lock() -> None:
    packages = split_into_packages(compile_requirements(PACKAGES, []))
    from_pypi = [block for name, block in packages.items() if name not in TORCH_PACKAGES]
    PYPI_LOCK.write_text(PYPI_HEADER + "\n".join(from_pypi) + "\n", encoding="utf-8")
    print(f"wrote {PYPI_LOCK}")


def write_torch_lock_with_hashes() -> None:
    wanted = [f"{name}=={TORCH_VERSION}+{CUDA_BUILD}" for name in TORCH_PACKAGES]
    lock_text = compile_requirements(wanted, ["--no-deps", "--index-url", TORCH_INDEX_URL])
    packages = split_into_packages(lock_text)
    blocks = [packages[name] for name in TORCH_PACKAGES]
    TORCH_LOCK.write_text(TORCH_HEADER + "\n".join(blocks) + "\n", encoding="utf-8")
    print(f"wrote {TORCH_LOCK}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--torch-hashes", action="store_true", help="also hash-pin the torch file")
    arguments = parser.parse_args(argv)
    write_pypi_lock()
    if arguments.torch_hashes:
        write_torch_lock_with_hashes()
    return 0


if __name__ == "__main__":
    sys.exit(main())
