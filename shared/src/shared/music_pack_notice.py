"""Who made the music-removal model, and under which licences (LIVESTACK-87).

One place for the attribution every screen shows, so the worker's page,
Frota and THIRD_PARTY_NOTICES.md can never disagree (a test checks the
notices file carries every line below).

The weights are licensed CC BY-SA 4.0, which asks for exactly this: name
the authors, link the source and the licence, and say whether the material
was changed. It was not: each PC downloads the published file as it is,
and this project neither hosts nor modifies a copy.
"""

MODEL_NAME = "Bandit v2"
MODEL_AUTHORS = "Karn N. Watcharasupat, Chih-Wei Wu e Iroro Orife"
WEIGHTS_SOURCE_URL = "https://zenodo.org/records/12701995"
WEIGHTS_LICENCE_NAME = "Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)"
WEIGHTS_LICENCE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"

ORIGINAL_CODE_NAME = "bandit-v2"
ORIGINAL_CODE_URL = "https://github.com/kwatcharasupat/bandit-v2"
ORIGINAL_CODE_LICENCE = "Apache License 2.0"
VENDORED_CODE_NAME = "Music-Source-Separation-Training"
VENDORED_CODE_URL = "https://github.com/ZFTurbo/Music-Source-Separation-Training"
VENDORED_CODE_LICENCE = "MIT License, Copyright (c) 2024 Roman Solovyev (ZFTurbo)"

# The text of the install screen, one paragraph per entry, in pt-BR (the
# volunteers and the team read it). Shown before installing on the
# worker's page and on Admin → Workers, and kept in the pack's folder. The
# paper's (English) title is in THIRD_PARTY_NOTICES.md, not here: the
# review UI's pages are checked for stray English sentences.
INSTALL_SCREEN_ATTRIBUTION = [
    f"A remoção de música usa o modelo {MODEL_NAME}, de {MODEL_AUTHORS}.",
    (
        f"Os pesos do modelo são baixados por este PC da fonte publicada pelos autores "
        f"({WEIGHTS_SOURCE_URL}) e usados sem nenhuma modificação. "
        f"Licença dos pesos: {WEIGHTS_LICENCE_NAME}, {WEIGHTS_LICENCE_URL}."
    ),
    (
        f"O código do modelo é do projeto {ORIGINAL_CODE_NAME} ({ORIGINAL_CODE_URL}, "
        f"{ORIGINAL_CODE_LICENCE}), na implementação do {VENDORED_CODE_NAME} "
        f"({VENDORED_CODE_URL}, {VENDORED_CODE_LICENCE}), que acompanha o Baja Worker."
    ),
]
