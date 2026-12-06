"""How the tests reach the music pack's scripts (LIVESTACK-87). Not a test file.

The scripts in worker/src/worker/music_pack/runtime/ are not part of the
worker: the pack's own Python runs them from that folder, where they
import each other by plain names (`import batch_size`). The tests do the
same: put the folder on Python's search path, then import by plain name.
"""

import importlib
import sys
from pathlib import Path

RUNTIME_FOLDER = (
    Path(__file__).resolve().parents[3] / "worker" / "src" / "worker" / "music_pack" / "runtime"
)


def load_runtime_script(name: str):
    """The script `name`.py from the runtime folder, as the pack's Python would import it."""
    if str(RUNTIME_FOLDER) not in sys.path:
        sys.path.insert(0, str(RUNTIME_FOLDER))
    return importlib.import_module(name)
