"""Starting the music pack's programs so they do not inherit the frozen worker's Python.

The pack runs two kinds of program: `uv` (while installing) and its own
`python` (the separation script). The worker that starts them is a
PyInstaller build, and two things of a frozen program leak into the
programs it starts:

  * environment variables that point Python at the worker's own bundled
    library (PYTHONHOME, PYTHONPATH): the pack's Python must use its own;
  * on Windows, the bootloader's "look for DLLs in my _internal folder
    first" setting (SetDllDirectoryW), which child processes inherit.
    The pack's Python could then load the worker's copy of a DLL instead
    of its own. PyInstaller's documentation gives the remedy used here:
    clear the setting just before starting the child and put it back
    right after.

Nothing here matters when the worker runs from source (tests, Linux).
This could not be tried on a frozen Windows build when it was written
(design §53, "Not checked").
"""

import ctypes
import os
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager

VARIABLES_THAT_POINT_AT_THE_WORKERS_PYTHON = ("PYTHONHOME", "PYTHONPATH")
# Only one child may be started at a time while the DLL setting is cleared.
_start_lock = threading.Lock()


def environment_for_a_pack_program(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Our environment without the variables that would misdirect another Python."""
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in VARIABLES_THAT_POINT_AT_THE_WORKERS_PYTHON
    }
    # The volunteer's own "user site" packages must not leak into the pack either.
    environment["PYTHONNOUSERSITE"] = "1"
    environment.update(extra or {})
    return environment


def _is_frozen_on_windows() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


@contextmanager
def started_outside_the_frozen_worker() -> Iterator[None]:
    """Wrap the *start* of a child process (not its whole run).

    On a frozen Windows worker: clear the inherited DLL folder, let the
    caller start the process, restore the folder. Anywhere else: nothing.
    """
    if not _is_frozen_on_windows():
        yield
        return
    with _start_lock:
        kernel32 = ctypes.windll.kernel32
        kernel32.SetDllDirectoryW(None)
        try:
            yield
        finally:
            kernel32.SetDllDirectoryW(getattr(sys, "_MEIPASS", None))
