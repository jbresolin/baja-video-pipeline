# What is in this folder, and where it came from

This folder is **not imported by the worker**. It is run by the music pack's
own Python (the one with PyTorch), as a separate program:
`python separate_stems.py --input cut.wav --output-dir stems/ ...`.
That is why it has no `__init__.py`: the frozen worker must never try to
import it (it has no PyTorch).

Start reading at `separate_stems.py`.

## Ours (same licence as the rest of this repository)

- `separate_stems.py`: the command line; reads a WAV, writes three stems.
- `chunked_separation.py`: cuts long audio into overlapping pieces and joins
  the results. The cross-fade scheme follows `demix()` in
  Music-Source-Separation-Training (`utils/model_utils.py`, MIT).
- `checkpoint_weights.py`: reads the published checkpoint without running
  code from it, and finds the model's weights inside.
- `batch_size.py`, `bandit_v2_settings.py`: small tables.

## Vendored: `bandit_v2/` (MIT)

The Bandit v2 model code as implemented in
**Music-Source-Separation-Training** by Roman Solovyev (ZFTurbo),
<https://github.com/ZFTurbo/Music-Source-Separation-Training>, folder
`models/bandit_v2/`, commit `a939b38dcf606c6e444aadacd133ef741e4df507`.
Licence: MIT, `licences/MSST-LICENSE-MIT.txt`.

That code is itself adapted from the original **bandit-v2** by Karn N.
Watcharasupat, <https://github.com/kwatcharasupat/bandit-v2>
(`src/models/bandit/`, commit `d5563d9031e95fdaa3e5a73d5020b9a0df61adb6`).
Licence: Apache-2.0, `licences/bandit-v2-LICENSE-Apache-2.0.txt`.

Changes made here, each marked in the file with a `baja-video-pipeline:`
comment (Apache-2.0 §4b asks that changed files say so):

1. `bandit.py`: `BaseEndToEndModule` derives from `torch.nn.Module` instead
   of `pytorch_lightning.LightningModule`, and the `pytorch_lightning` import
   is gone. Inference uses nothing Lightning adds; the pack is smaller and
   has one fragile Windows dependency less.
2. `utils.py`: `hz_to_midi` and `midi_to_hz` are written out (two lines
   each) instead of imported from `librosa`. Same formulas.

Nothing else was touched: not the layers, not their names (the published
weights are loaded by those names), not the formatting. Ruff does not lint
or format `bandit_v2/` so it stays comparable with its source
(`pyproject.toml`, `extend-exclude`).

## Not in this folder, never in this repository: the weights

The model weights (Bandit v2, by Karn N. Watcharasupat, Chih-Wei Wu and
Iroro Orife; CC BY-SA 4.0) are downloaded by each PC from Zenodo record
12701995 when the pack is installed, unmodified, and checked by SHA-256
(`../pack.lock.json`). See `THIRD_PARTY_NOTICES.md` at the repository root.
