"""The optional "music pack": removing background music on a worker PC (LIVESTACK-87).

See README.md in this folder for what lives where. What other parts of the
worker may use (everything else is internal to this package):
"""

# The pack as the rest of the worker sees it: status, install, remove, separate.
from worker.music_pack.manager import MusicPack, build_music_pack

# What a render needs to split a clip's sound, and the error it raises.
from worker.music_pack.separation import MusicSeparationError, StemFiles, StemSeparator

__all__ = [
    "MusicPack",
    "MusicSeparationError",
    "StemFiles",
    "StemSeparator",
    "build_music_pack",
]
