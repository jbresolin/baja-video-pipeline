# worker/music_pack

The optional "music pack" (LIVESTACK-87, design §52): a second Python
environment with PyTorch and the Bandit v2 model, installed only on PCs
with an NVIDIA GPU, used to turn down or remove background music in a clip.

Start reading at `manager.py` (what the rest of the worker talks to), then
`install_steps.py` (what an install does, step by step) and
`clip_audio.py` (what a render does with it).

- `manager.py`: one `MusicPack` per worker; install/repair/remove in a
  background thread, the status for the page and the heartbeat.
- `gpu_check.py`: is there an NVIDIA GPU with 4 GB and a recent driver?
- `pack_lock.py` + `pack.lock.json` + `requirements-*.lock`: exactly what
  is downloaded, pinned.
- `pack_folder.py`, `pack_record.py`: where things are on disk, and the
  small JSON file that remembers how far an install got.
- `downloads.py`: resumable, SHA-256-checked downloads.
- `install_steps.py`, `installer.py`: the steps and the loop that runs them.
- `self_test.py`: the short separation that proves the pack works and
  measures its speed.
- `separation.py`: running the pack's script as a subprocess (the narrow
  interface a render uses; tests replace it with a fake).
- `clip_audio.py`: a render's sound with the music reduced or removed.
- `page_section.py`: the pack's part of the localhost page (pt-BR).
- `runtime/`: **not Python the worker imports.** The script and the
  vendored model code the pack's own Python runs. See `runtime/VENDORED.md`.

The model weights are never in this repository: each PC downloads them
from Zenodo at install (`THIRD_PARTY_NOTICES.md` at the repository root).
