"""The small JSON file that remembers the music pack across restarts.

    {"lock_fingerprint": "…",        which pins the install was made from
     "finished_steps": ["uv", …],    install steps already done with those pins
     "install_wanted": true,         an install was asked for and not undone
     "problem": "…" | null,          why the last install stopped (pt-BR)
     "speed_x_realtime": 8.5 | null, from the self-test
     "gpu_name": "…" | null,
     "last_command_id": "…" | null}  the newest Frota request taken on

An install interrupted by a restart is seen here (`install_wanted` with
steps missing and no problem) and resumed at the next start. A step is
listed only after it finished, and the file is replaced atomically, so
killing the worker at any moment leaves a record that is true.
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from worker.config import write_text_atomically


@dataclass
class PackRecord:
    lock_fingerprint: str | None = None
    finished_steps: list[str] = field(default_factory=list)
    install_wanted: bool = False
    problem: str | None = None
    speed_x_realtime: float | None = None
    gpu_name: str | None = None
    last_command_id: str | None = None


def load_record(record_file: Path) -> PackRecord:
    """The record on disk; a missing or damaged file is an empty record (nothing installed)."""
    try:
        stored = json.loads(record_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return PackRecord()
    if not isinstance(stored, dict):
        return PackRecord()
    known = {key: stored[key] for key in asdict(PackRecord()) if key in stored}
    return PackRecord(**known)


def save_record(record_file: Path, record: PackRecord) -> None:
    record_file.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(record_file, json.dumps(asdict(record), indent=2))
