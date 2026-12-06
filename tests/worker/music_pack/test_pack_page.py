"""The music pack on the worker's own page, http://localhost:8700 (LIVESTACK-87).

What this module is for: a volunteer sees one section, "Remoção de música
(opcional)", at the bottom of the worker's status page: what it is, how
big, where the pack is now, and the one button that makes sense. The
same page links to "Licenças e créditos".

What these tests prove:
  * each state of the pack (not available, not installed, installing,
    ready, stopped with a problem) shows the right words and buttons, all
    in Portuguese;
  * the section always has the same rows, in the same order, whatever the
    state: numbers changing during an install move nothing on the page;
  * the attribution of the model and its weights is on the install screen;
  * the buttons call the pack; pages from other sites cannot press them;
  * the licences page shows the third-party notices that ship with the worker.

What they do not cover: Frota (tests/review_ui/test_fleet_music_pack.py).
"""

import threading

import httpx
import pytest

from shared.models import MusicPackState
from shared.music_pack_notice import INSTALL_SCREEN_ATTRIBUTION
from shared.testing.asgi_transport import SyncAsgiTransport
from tests.worker.music_pack.pack_fakes import NO_GPU, build_test_pack
from worker.config import WorkerConfig, save_config
from worker.music_pack.page_section import (
    INSTALL_LABEL,
    REMOVE_LABEL,
    REPAIR_LABEL,
    render_music_pack_section,
)
from worker.setup_page import build_setup_app
from worker.status import StatusBoard

PAGE_PORT = 8700
ROW_LABELS = ["Estado", "Etapa", "Placa de vídeo", "Velocidade medida", "Aviso"]


def section_for(**pack_fields) -> str:
    """The section as the page draws it for a status document with this pack."""
    pack = {
        "state": "absent",
        "step": None,
        "percent": None,
        "problem": None,
        "gpu_name": "NVIDIA GeForce RTX 3060",
        "speed_x_realtime": None,
        **pack_fields,
    }
    return render_music_pack_section({"music_pack": pack})


def row_labels_in(section_html: str) -> list[str]:
    """The first cell of every table row, in page order."""
    rows = section_html.split("<tr><td>")[1:]
    return [row.split("</td>")[0] for row in rows]


def test_a_pc_that_can_have_the_pack_is_offered_the_install_with_its_size(tmp_path):
    # Arrange and act: the section for a PC with a GPU and no pack.
    html = section_for(state="absent")

    # Assert: it says what this is, that it is optional and how big, and
    # offers exactly one button: install.
    assert "Remoção de música (opcional)" in html, "the section's title"
    assert "É opcional" in html, "nobody should think they must install it"
    assert "5,4 GB" in html, "the size on disk must be said before installing"
    assert "Não instalada" in html, "the state, in Portuguese"
    assert INSTALL_LABEL in html, "the install button"
    assert REMOVE_LABEL not in html and REPAIR_LABEL not in html, "and no other button"


def test_the_install_screen_carries_the_attribution(tmp_path):
    # Arrange and act: the same section.
    html = section_for(state="absent")

    # Assert: every paragraph of the attribution (who made the model, where
    # the weights come from, their licence, "sem nenhuma modificação") is
    # on the screen, with a link to the full licence texts.
    for paragraph in INSTALL_SCREEN_ATTRIBUTION:
        assert paragraph.split("(")[0].strip() in html, "each attribution paragraph is shown"
    assert "CC BY-SA 4.0" in html, "the weights' licence is named"
    assert "https://zenodo.org/records/12701995" in html, "the weights' source is linked"
    assert "sem nenhuma modificação" in html, "it says the weights are used unmodified"
    assert "href='/licencas'" in html, "the full texts are one click away"


def test_a_pc_without_an_nvidia_gpu_sees_why_and_no_button():
    # Arrange and act: the section for an office laptop.
    html = section_for(
        state="unsupported",
        gpu_name=None,
        problem="Este PC não tem uma placa de vídeo NVIDIA.",
    )

    # Assert: the reason is shown where a button would be; nothing to press.
    assert "Não disponível neste PC" in html, "the state, in Portuguese"
    assert "Este PC não tem uma placa de vídeo NVIDIA." in html, "the reason must be said"
    assert "<button" not in html, "an install that cannot work is not offered"


def test_an_install_in_progress_shows_the_step_and_how_far_it_is():
    # Arrange and act: the section while the weights are 62% downloaded.
    html = section_for(state="installing", step="weights", percent=62.4)

    # Assert: "step 5 of 7", what the step is, and the percentage; no button
    # (pressing install twice would do nothing useful).
    assert "Instalando…" in html, "the state, in Portuguese"
    assert "etapa 5 de 7: baixando os pesos do modelo (446 MB) (62%)" in html
    assert "<button" not in html, "nothing to press while it installs"


def test_a_ready_pack_shows_its_speed_and_can_be_removed():
    # Arrange and act: the section for an installed pack that measured 8.5×.
    html = section_for(state="ready", speed_x_realtime=8.5)

    # Assert: the speed in words a volunteer understands, and one button: remove.
    assert "Instalada e pronta" in html, "the state, in Portuguese"
    assert "8,5× o tempo real (um clipe de 60 s em cerca de 7 s)" in html
    assert REMOVE_LABEL in html and INSTALL_LABEL not in html, "only 'Remover' is offered"


def test_an_install_that_stopped_shows_the_problem_and_offers_repair():
    # Arrange and act: the section after a download broke.
    html = section_for(state="failed", problem="O download foi interrompido. Clique em Reparar.")

    # Assert: the problem's sentence and both ways out: repair, or remove.
    assert "A instalação parou" in html, "the state, in Portuguese"
    assert "O download foi interrompido." in html, "the problem must be shown"
    assert REPAIR_LABEL in html and REMOVE_LABEL in html, "repair it or remove it"


# Each row: one state of the pack, with the fields that state fills in.
EVERY_STATE = [
    pytest.param({"state": "unsupported", "problem": "sem placa NVIDIA"}, id="unsupported"),
    pytest.param({"state": "absent"}, id="absent"),
    pytest.param({"state": "installing", "step": "torch", "percent": None}, id="installing"),
    pytest.param({"state": "ready", "speed_x_realtime": 8.5}, id="ready"),
    pytest.param({"state": "failed", "problem": "disco cheio"}, id="failed"),
    pytest.param({"state": "removing"}, id="removing"),
]


@pytest.mark.parametrize("pack_fields", EVERY_STATE)
def test_the_section_has_the_same_rows_in_every_state(pack_fields):
    # Arrange and act: the section in the row's state.
    html = section_for(**pack_fields)

    # Assert: the same five rows in the same order. The page refreshes
    # itself every few seconds; a row that came and went would make
    # everything under it jump while somebody is reading.
    assert row_labels_in(html) == ROW_LABELS, "rows must never appear or disappear"


def test_a_worker_without_a_pack_object_shows_no_section():
    # Arrange and act: the status document of a studio PC (no pack at all).
    html = render_music_pack_section({"music_pack": None})

    # Assert: nothing is drawn.
    assert html == "", "a studio has no music pack section"


# --- The page and its buttons, through the real localhost app ---


@pytest.fixture
def page_with_a_pack(tmp_path):
    """The localhost page of an enrolled worker whose music pack is built on fakes."""
    config_path = tmp_path / "worker.json"
    save_config(
        config_path,
        WorkerConfig(
            worker_id="worker-da-marina",
            worker_name="PC da Marina",
            role="worker",
            bearer_token="placeholder-token-for-tests",
            working_folder=tmp_path / "trabalho",
            storage_cap_bytes=10 * 1024**3,
        ),
    )
    test = build_test_pack(tmp_path)
    app = build_setup_app(
        config_path,
        StatusBoard(),
        threading.Event(),
        PAGE_PORT,
        current_music_pack=lambda: test.pack,
    )
    client = httpx.Client(
        transport=SyncAsgiTransport(app), base_url=f"http://localhost:{PAGE_PORT}"
    )
    return client, test


def press(client: httpx.Client, action: str, **extra_headers):
    """What the page's button does: a JSON POST to the localhost API."""
    return client.post(
        f"/api/music-pack/{action}",
        content="{}",
        headers={"Content-Type": "application/json", **extra_headers},
    )


def test_the_status_page_shows_the_section_and_a_link_to_the_licences(page_with_a_pack):
    # Arrange: the page of a worker with a pack that is not installed.
    client, _test = page_with_a_pack

    # Act: open the page.
    page = client.get("/").text

    # Assert: the section is on it, and "Detalhes" links to the licences page.
    assert "Remoção de música (opcional)" in page, "the section is on the status page"
    assert "Licenças e créditos de terceiros" in page, "the about/licences line"


def test_the_install_button_installs_and_the_remove_button_removes(page_with_a_pack):
    # Arrange: the page of a worker whose pack is not installed.
    client, test = page_with_a_pack

    # Act: press "Instalar remoção de música", then "Remover".
    after_install = press(client, "install")
    state_after_install = test.pack.status().state
    after_remove = press(client, "remove")

    # Assert: each press was accepted and did what it says; the answer is
    # the status document, which the page uses to redraw itself.
    assert after_install.status_code == 200, "the install press is accepted"
    assert state_after_install == MusicPackState.READY, "pressing install installs"
    assert after_remove.status_code == 200, "the remove press is accepted"
    assert after_remove.json()["music_pack"]["state"] == "absent", "pressing remove removes"


def test_a_page_from_another_site_cannot_press_the_install_button(page_with_a_pack):
    # Arrange: the volunteer has some other web site open, and that site
    # tries to POST to the worker's local page.
    client, test = page_with_a_pack

    # Act: the same POST, but saying it comes from another site.
    answer = press(client, "install", Origin="https://outro-site.example")

    # Assert: refused, and nothing was installed (5 GB of downloads must
    # only ever start because the volunteer pressed the button).
    assert answer.status_code == 403, "a foreign site must be refused"
    assert test.pack.status().state == MusicPackState.ABSENT, "nothing may be installed"


def test_the_licences_page_shows_the_notices_that_ship_with_the_worker(page_with_a_pack):
    # Arrange: the worker's page.
    client, _test = page_with_a_pack

    # Act: open "Licenças e créditos".
    page = client.get("/licencas")

    # Assert: the third-party notices are there with the model's authors,
    # the weights' licence and source, "unmodified", and both code licences.
    assert page.status_code == 200, "the licences page exists"
    assert "Karn N. Watcharasupat, Chih-Wei Wu and Iroro Orife" in page.text, "the authors"
    assert "CC BY-SA 4.0" in page.text, "the weights' licence"
    assert "https://zenodo.org/records/12701995" in page.text, "the weights' source"
    assert "unmodified" in page.text, "the weights are used unmodified"
    assert "Apache License" in page.text, "the original code's licence text"
    assert "MIT License" in page.text, "the vendored code's licence text"


def test_a_pc_without_a_gpu_shows_unsupported_on_the_real_page(tmp_path):
    # Arrange: the same page for an office laptop.
    config_path = tmp_path / "worker.json"
    save_config(
        config_path,
        WorkerConfig(
            worker_id="worker-da-secretaria",
            worker_name="Notebook da secretaria",
            role="worker",
            bearer_token="placeholder-token-for-tests",
            working_folder=tmp_path / "trabalho",
            storage_cap_bytes=10 * 1024**3,
        ),
    )
    test = build_test_pack(tmp_path, gpu=NO_GPU)
    app = build_setup_app(
        config_path,
        StatusBoard(),
        threading.Event(),
        PAGE_PORT,
        current_music_pack=lambda: test.pack,
    )
    client = httpx.Client(
        transport=SyncAsgiTransport(app), base_url=f"http://localhost:{PAGE_PORT}"
    )

    # Act: open the page.
    page = client.get("/").text

    # Assert: it says the pack is not available and why, with no install button.
    assert "Não disponível neste PC" in page, "the state for a PC without an NVIDIA GPU"
    assert INSTALL_LABEL not in page, "no install button on such a PC"
