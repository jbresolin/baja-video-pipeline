# Third-party notices

This file lists third-party material that Baja Video Pipeline uses and the
licence of each. The repository's own licence is unchanged by anything here.

It ships with the worker (the same text is at
`worker/src/worker/music_pack/runtime/licences/THIRD_PARTY_NOTICES.md`, shown
on the worker's "Licenças e créditos" page and copied into the music pack's
folder at install).

## Music removal (optional "music pack", LIVESTACK-87)

Only PCs where someone chose "Instalar remoção de música" have any of this
beyond the vendored model code.

### Model weights: Bandit v2 (CC BY-SA 4.0), downloaded, unmodified

- **Model:** Bandit v2, from "Remastering Divide and Remaster: A Cinematic
  Audio Source Separation Dataset with Multilingual Support".
- **Authors:** Karn N. Watcharasupat, Chih-Wei Wu and Iroro Orife.
- **Source:** <https://zenodo.org/records/12701995> (Zenodo record 12701995).
- **Licence:** Creative Commons Attribution-ShareAlike 4.0 International
  (CC BY-SA 4.0), <https://creativecommons.org/licenses/by-sa/4.0/>.
- **Changes:** none. The weights are used **unmodified**.
- **Distribution:** this project does not host, bundle or redistribute the
  weights. They are not in this repository and not in the installer. Each PC
  downloads the published file directly from Zenodo when the music pack is
  installed, and checks it against a pinned SHA-256.

### Model code, original: bandit-v2 (Apache-2.0)

- <https://github.com/kwatcharasupat/bandit-v2>, by Karn N. Watcharasupat.
- Licence: Apache License 2.0. Full text:
  `worker/src/worker/music_pack/runtime/licences/bandit-v2-LICENSE-Apache-2.0.txt`.
- The upstream repository has no NOTICE file.
- Used here through the implementation below, which adapted it; the files
  changed further in this repository say so at each change
  (`worker/src/worker/music_pack/runtime/VENDORED.md`).

### Model code, vendored: Music-Source-Separation-Training (MIT)

- <https://github.com/ZFTurbo/Music-Source-Separation-Training>, folder
  `models/bandit_v2/`, vendored at
  `worker/src/worker/music_pack/runtime/bandit_v2/`.
- Licence: MIT License, Copyright (c) 2024 Roman Solovyev (ZFTurbo). Full
  text: `worker/src/worker/music_pack/runtime/licences/MSST-LICENSE-MIT.txt`.
- The chunked overlap-add in `chunked_separation.py` follows `demix()` of the
  same project.

### Downloaded onto a PC by the music pack, not distributed by this project

The pack's installer (uv, by Astral, MIT or Apache-2.0), a standalone CPython
(PSF licence), PyTorch and torchaudio (BSD-3-Clause; the NVIDIA CUDA runtime
libraries inside the CUDA build are under NVIDIA's own licence terms), NumPy
(BSD-3-Clause), soundfile (BSD-3-Clause) with libsndfile (LGPL-2.1-or-later),
and their dependencies, each from its own publisher and under its own licence.
The exact versions are pinned in `worker/src/worker/music_pack/pack.lock.json`
and the two `requirements-*.lock` files next to it.

### Texto mostrado na instalação (the install screen's text)

Shown before installing on the worker's page and on Admin → Workers:

> A remoção de música usa o modelo Bandit v2, de Karn N. Watcharasupat, Chih-Wei Wu e Iroro Orife.
>
> Os pesos do modelo são baixados por este PC da fonte publicada pelos autores (https://zenodo.org/records/12701995) e usados sem nenhuma modificação. Licença dos pesos: Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0), https://creativecommons.org/licenses/by-sa/4.0/.
>
> O código do modelo é do projeto bandit-v2 (https://github.com/kwatcharasupat/bandit-v2, Apache License 2.0), na implementação do Music-Source-Separation-Training (https://github.com/ZFTurbo/Music-Source-Separation-Training, MIT License, Copyright (c) 2024 Roman Solovyev (ZFTurbo)), que acompanha o Baja Worker.
