"""The music pack's part of the localhost page, and the licences page (pt-BR).

`render_music_pack_section(document)` is the last block of the status
page's live region: what the pack is, its state, and the one button that
makes sense now. It is the *last* block and always has the same five rows,
so its numbers changing during an install never push anything else on the
page around.

`render_licences_page()` is the worker's "about/licences" view
(GET /licencas): the third-party notices and the licence texts that ship
with the worker.

Both are plain functions of data, like worker.status_page.
"""

import html
from pathlib import Path

from shared.music_pack_notice import INSTALL_SCREEN_ATTRIBUTION

LICENCES_PAGE_PATH = "/licencas"
LICENCES_PAGE_TITLE = "Licenças e créditos - Baja Worker"
SECTION_TITLE = "Remoção de música (opcional)"
SECTION_INTRODUCTION = (
    "Permite que os revisores tirem ou abaixem a música de fundo de um clipe. É opcional: "
    "o Baja Worker funciona normalmente sem ela. A instalação baixa cerca de 4 GB da internet "
    "e ocupa cerca de 5,4 GB no disco da pasta de trabalho; só funciona em PCs com placa de "
    "vídeo NVIDIA com pelo menos 4 GB."
)
INSTALL_LABEL = "Instalar remoção de música"
REPAIR_LABEL = "Reparar"
REMOVE_LABEL = "Remover"
INSTALL_QUESTION = (
    "Instalar a remoção de música neste PC? É opcional. Baixa cerca de 4 GB e ocupa cerca "
    "de 5,4 GB no disco. Os pesos do modelo Bandit v2 (licença CC BY-SA 4.0) são baixados "
    "do Zenodo, sem modificação; os créditos e as licenças estão nesta página."
)
REMOVE_QUESTION = (
    "Remover a remoção de música deste PC? Libera cerca de 5,4 GB. Dá para instalar de novo depois."
)
STATE_WORDS = {
    "unsupported": "Não disponível neste PC",
    "absent": "Não instalada",
    "installing": "Instalando…",
    "ready": "Instalada e pronta",
    "failed": "A instalação parou",
    "removing": "Removendo…",
}
# The install steps in order (worker.music_pack.install_steps.INSTALL_STEP_NAMES).
STEP_WORDS = {
    "uv": "baixando o instalador",
    "python": "preparando o Python",
    "torch": "baixando e instalando o PyTorch (a etapa mais demorada, cerca de 3 GB)",
    "packages": "instalando os outros pacotes",
    "weights": "baixando os pesos do modelo (446 MB)",
    "licences": "guardando as licenças",
    "self_test": "testando neste PC e medindo a velocidade",
}
NOTHING = "—"
LICENCES_LINK_TEXT = "Licenças e créditos de terceiros"
SECTION_STYLE = (
    ".music-pack{margin-top:2em;border-top:1px solid #ccc;padding-top:1em}"
    ".music-pack .credits{color:#555;font-size:.9em}"
    ".music-pack td{vertical-align:top}"
)


def _step_text(pack: dict) -> str:
    step = pack.get("step")
    if not step:
        return NOTHING
    step_names = list(STEP_WORDS)
    words = STEP_WORDS.get(step, step)
    if step in step_names:
        words = f"etapa {step_names.index(step) + 1} de {len(step_names)}: {words}"
    if pack.get("percent") is not None:
        words += f" ({pack['percent']:.0f}%)"
    return words


def _speed_text(pack: dict) -> str:
    speed = pack.get("speed_x_realtime")
    if not speed:
        return NOTHING
    one_minute_clip_seconds = 60 / speed
    speed_words = f"{speed:.1f}".replace(".", ",")
    return (
        f"{speed_words}× o tempo real "
        f"(um clipe de 60 s em cerca de {one_minute_clip_seconds:.0f} s)"
    )


def _button(action: str, label: str, question: str | None = None) -> str:
    """A button that POSTs to /api/music-pack/<action> (page.js `actFrom`)."""
    question_attribute = f" data-question='{html.escape(question, quote=True)}'" if question else ""
    return (
        f"<button type='button' data-action='music-pack/{action}'{question_attribute} "
        f"onclick='actFrom(this)'>{html.escape(label)}</button>"
    )


def _buttons_for(state: str) -> str:
    if state == "absent":
        return _button("install", INSTALL_LABEL, INSTALL_QUESTION)
    if state == "failed":
        return _button("install", REPAIR_LABEL) + _button("remove", REMOVE_LABEL, REMOVE_QUESTION)
    if state == "ready":
        return _button("remove", REMOVE_LABEL, REMOVE_QUESTION)
    return ""  # unsupported, installing, removing: nothing to press


def render_music_pack_section(document: dict) -> str:
    """The section for GET /api/status's document; "" when this worker has no pack object."""
    pack = document.get("music_pack")
    if not pack:
        return ""
    escape = html.escape
    state = pack.get("state") or "absent"
    rows = [
        ("Estado", STATE_WORDS.get(state, state)),
        ("Etapa", _step_text(pack)),
        ("Placa de vídeo", pack.get("gpu_name") or NOTHING),
        ("Velocidade medida", _speed_text(pack)),
        ("Aviso", pack.get("problem") or NOTHING),
    ]
    table = "".join(
        f"<tr><td>{escape(label)}</td><td>{escape(str(value))}</td></tr>" for label, value in rows
    )
    credits = "".join(f"<p>{escape(paragraph)}</p>" for paragraph in INSTALL_SCREEN_ATTRIBUTION)
    return (
        f"<section class='music-pack'><h2>{escape(SECTION_TITLE)}</h2>"
        f"<p>{escape(SECTION_INTRODUCTION)}</p>"
        f"<table class='facts'>{table}</table>"
        f"<p class='actions'>{_buttons_for(state)}</p>"
        f"<div class='credits'>{credits}"
        f"<p><a href='{LICENCES_PAGE_PATH}'>{escape(LICENCES_LINK_TEXT)}</a></p></div>"
        "</section>"
    )


def render_licences_page(licences_folder: Path) -> str:
    """The whole "Licenças e créditos" document: the notices first, then each licence text."""
    escape = html.escape
    texts = sorted(licences_folder.iterdir(), key=lambda path: (path.suffix != ".md", path.name))
    blocks = "".join(
        f"<h2>{escape(path.name)}</h2><pre>{escape(path.read_text(encoding='utf-8'))}</pre>"
        for path in texts
        if path.is_file()
    )
    return (
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
        f"<title>{escape(LICENCES_PAGE_TITLE)}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:60em;margin:2em auto;"
        "padding:0 1em}pre{white-space:pre-wrap;background:#f4f4f4;padding:1em}</style>"
        f"</head><body><h1>Licenças e créditos</h1><p><a href='/'>Voltar</a></p>{blocks}"
        "</body></html>"
    )
