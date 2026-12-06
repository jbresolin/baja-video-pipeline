"""The workers' music pack on Frota, Admin → Workers and Configurações (LIVESTACK-87).

What this module is for: the team sees, per worker PC, whether the
optional music pack is installed, and an admin can ask a PC to install,
repair or remove it. The reduce level of "Reduzir" is a Settings value.

What these tests prove:
  * each state a PC can report is said in Portuguese, with the step, the
    speed, the problem or the waiting request beside it;
  * Frota shows the line for PCs that can render and never for the studio;
  * Admin → Workers shows the right button per state, always together
    with the model's attribution (who made it, the weights' source and
    licence, "sem nenhuma modificação");
  * pressing a button reaches the orchestrator, and a refusal is shown;
  * Configurações holds the reduce level.

What they do not cover: what the PC does with the request
(tests/worker/music_pack/).

Setup (conftest.py): `ui` is a signed-in browser against a fake
orchestrator; `admin` is an admin's browser against the real orchestrator
(`harness`).
"""

import pytest

from review_ui.music_removal_view import music_pack_line
from shared.models import MusicPackStatus, WorkerRole
from shared.music_pack_notice import INSTALL_SCREEN_ATTRIBUTION
from tests.review_ui.admin_browser import follow, post_form
from tests.review_ui.sample_data import make_fleet

# What a PC with a mid-range NVIDIA card reports in each situation.
GPU = "NVIDIA GeForce RTX 3060"
ABSENT = {"state": "absent", "gpu_name": GPU}
READY = {"state": "ready", "gpu_name": GPU, "speed_x_realtime": 8.5}
INSTALLING = {"state": "installing", "step": "weights", "percent": 62.4, "gpu_name": GPU}
FAILED = {"state": "failed", "problem": "O download foi interrompido. Clique em Reparar."}
UNSUPPORTED = {"state": "unsupported", "problem": "Este PC não tem uma placa de vídeo NVIDIA."}


def worker_reporting(pack: dict | None, role: WorkerRole = WorkerRole.WORKER):
    """A worker from the sample fleet whose last heartbeat reported `pack`."""
    worker = make_fleet().workers[0].worker
    status = None if pack is None else MusicPackStatus(**pack)
    return worker.model_copy(update={"role": role, "music_pack": status})


def enroll_pc_reporting(harness, name: str, pack: dict):
    """A worker PC on the real orchestrator whose heartbeat reports `pack`."""
    worker = harness.enroll(WorkerRole.WORKER, name, heartbeat=False)
    harness.heartbeat(worker, music_pack=pack)
    return worker


# Each row: (the PC's report, the state in words, the extra lines, the buttons offered).
PACK_LINES = [
    # Could have it, has not: offer the install.
    pytest.param(ABSENT, "não instalada", [], (True, False, False), id="absent"),
    # Installed: show the measured speed; it can be removed.
    pytest.param(
        READY,
        "instalada",
        ["8,5× o tempo real em NVIDIA GeForce RTX 3060"],
        (False, False, True),
        id="ready",
    ),
    # Half way: say the step and how far; nothing to press meanwhile.
    pytest.param(
        INSTALLING,
        "instalando",
        ["etapa: pesos do modelo (446 MB) (62%)"],
        (False, False, False),
        id="installing",
    ),
    # Stopped: say why; repair it or remove it.
    pytest.param(
        FAILED,
        "a instalação parou",
        ["O download foi interrompido. Clique em Reparar."],
        (False, True, True),
        id="failed",
    ),
    # No NVIDIA GPU: say why; nothing to press.
    pytest.param(
        UNSUPPORTED,
        "não disponível neste PC",
        ["Este PC não tem uma placa de vídeo NVIDIA."],
        (False, False, False),
        id="unsupported",
    ),
]


@pytest.mark.parametrize(("report", "state_text", "details", "buttons"), PACK_LINES)
def test_each_state_of_a_pcs_pack_is_said_in_words(report, state_text, details, buttons):
    # Arrange: a PC with the row's report. Act: shape it for the pages.
    line = music_pack_line(worker_reporting(report))

    # Assert: the row's words and buttons (install, repair, remove).
    assert line.state_text == state_text, "the state, in Portuguese"
    assert line.details == details, "what goes beside it"
    assert (line.can_install, line.can_repair, line.can_remove) == buttons, "the right buttons"


def test_a_request_the_pc_has_not_picked_up_yet_is_shown_as_sent():
    # Arrange: an admin asked for the install; the PC's next heartbeat has not come.
    report = {**ABSENT, "pending_action": "install"}

    # Act: shape it.
    line = music_pack_line(worker_reporting(report))

    # Assert: the page says the request is on its way.
    assert line.details == ["pedido de instalação enviado; o PC começa no próximo sinal"]


def test_a_worker_from_before_the_pack_says_which_version_it_needs():
    # Arrange: a PC still on an older Baja Worker (it reports no pack at all).
    line = music_pack_line(worker_reporting(None))

    # Act and assert: no state to show, no buttons, and what to do about it.
    assert line.state_text == "precisa do Baja Worker 0.13.0 ou mais novo", "what it needs"
    assert (line.can_install, line.can_repair, line.can_remove) == (False, False, False)


def test_the_studio_has_no_music_pack_line():
    # Arrange: the studio PC, which plays clips and renders none.
    line = music_pack_line(worker_reporting(READY, role=WorkerRole.STUDIO))

    # Act and assert: nothing to show.
    assert line is None, "a studio never has a music pack"


def test_frota_shows_each_rendering_pcs_pack(ui):
    # Arrange: the sample fleet (older workers that report no pack) on the fake orchestrator.

    # Act: open Frota.
    html = ui.get("/review/fleet").text

    # Assert: the line is there for the PCs that render, saying what they need.
    assert "data-music-pack" in html, "Frota has the music pack line"
    assert "Remoção de música: precisa do Baja Worker 0.13.0 ou mais novo" in html


# --- Admin → Workers, against the real orchestrator ---


def test_the_workers_page_offers_the_install_with_the_attribution(admin, harness):
    # Arrange: a PC that could have the pack.
    marina = enroll_pc_reporting(harness, "PC da Marina", ABSENT)

    # Act: open Admin → Workers.
    html = admin.get("/review/admin/workers").text

    # Assert: the state, the install button for that PC (asking first, with
    # the size), and every paragraph of the attribution on the same page.
    assert "não instalada" in html, "the PC's pack state"
    assert f'action="/review/admin/workers/{marina.worker_id}/music-pack"' in html
    assert "Instalar remoção de música" in html, "the install button"
    assert "cerca de 5,4 GB" in html, "the confirmation says the size"
    for paragraph in INSTALL_SCREEN_ATTRIBUTION:
        assert paragraph in html, f"the attribution must be on the install screen: {paragraph[:50]}"


def test_pressing_install_sends_the_request_to_that_pc(admin, harness):
    # Arrange: a PC that could have the pack.
    marina = enroll_pc_reporting(harness, "PC da Marina", ABSENT)

    # Act: press "Instalar remoção de música", then the PC's heartbeat comes in.
    page = follow(
        admin,
        post_form(admin, f"/review/admin/workers/{marina.worker_id}/music-pack", action="install"),
    )
    answer = harness.heartbeat(marina, music_pack=ABSENT)

    # Assert: the page confirms and shows the request as sent; the PC's
    # heartbeat answer carries it.
    assert "Pedido enviado." in page.text, "the page confirms the request"
    assert "pedido de instalação enviado" in page.text, "and shows it waiting for the PC"
    assert answer["music_pack_command"]["action"] == "install", "the PC is told to install"


def test_a_ready_pack_can_be_removed_from_the_page(admin, harness):
    # Arrange: a PC with the pack installed.
    marina = enroll_pc_reporting(harness, "PC da Marina", READY)

    # Act: open the page, then press "Remover".
    before = admin.get("/review/admin/workers").text
    post_form(admin, f"/review/admin/workers/{marina.worker_id}/music-pack", action="remove")
    answer = harness.heartbeat(marina, music_pack=READY)

    # Assert: the page offered "Remover" (not install) with the speed, and
    # the PC is told to remove.
    assert "8,5× o tempo real" in before, "the measured speed is shown"
    assert 'name="action" value="remove"' in before, "'Remover' is offered"
    assert 'name="action" value="install"' not in before, "install is not, it is installed"
    assert answer["music_pack_command"]["action"] == "remove", "the PC is told to remove"


def test_a_pc_without_an_nvidia_gpu_gets_the_reason_and_no_button(admin, harness):
    # Arrange: an office laptop that reported it cannot have the pack.
    laptop = enroll_pc_reporting(harness, "Notebook da secretaria", UNSUPPORTED)

    # Act: open the page.
    html = admin.get("/review/admin/workers").text

    # Assert: the reason is shown; no form for that PC's pack.
    assert "Este PC não tem uma placa de vídeo NVIDIA." in html, "the reason is shown"
    assert f'action="/review/admin/workers/{laptop.worker_id}/music-pack"' not in html


def test_a_refused_request_shows_the_page_again_with_an_error(admin, harness):
    # Arrange: the same laptop; somebody posts an install for it anyway.
    laptop = enroll_pc_reporting(harness, "Notebook da secretaria", UNSUPPORTED)

    # Act: the crafted request.
    response = post_form(
        admin, f"/review/admin/workers/{laptop.worker_id}/music-pack", action="install"
    )

    # Assert: the orchestrator's refusal (409) comes back as the page with an error banner.
    assert response.status_code == 409, "the orchestrator refuses it"
    assert 'class="banner error"' in response.text, "the page shows the refusal"


def test_an_action_that_does_not_exist_is_refused_by_the_page(admin, harness):
    # Arrange: a PC that could have the pack.
    marina = enroll_pc_reporting(harness, "PC da Marina", ABSENT)

    # Act: a form with a made-up action.
    response = post_form(
        admin, f"/review/admin/workers/{marina.worker_id}/music-pack", action="explode"
    )

    # Assert: refused before it reaches the orchestrator.
    assert response.status_code == 400, "an unknown action is a validation error"


# --- Configurações ---


def test_settings_show_and_save_the_reduce_level(admin, harness):
    # Arrange: the default level, -18 dB.
    page = admin.get("/review/admin/settings").text
    assert 'name="music_reduce_db"' in page and 'value="-18"' in page, "the field shows -18"

    # Act: an admin types -24 and saves the form (the other fields as shown).
    current = harness.context.admin_settings.current
    response = post_form(
        admin,
        "/review/admin/settings",
        intake_mode=current.intake_mode.value,
        inbox_hold_gb=str(current.inbox_hold_gb),
        proxy_evict_min_free_gb=str(current.proxy_evict_min_free_gb),
        installer_download_url=current.installer_download_url,
        event_id=current.event_id,
        results_api_base_url=current.results_api_base_url,
        music_reduce_db="-24",
    )

    # Assert: saved.
    assert response.status_code == 303, response.text
    assert harness.context.admin_settings.current.music_reduce_db == -24.0, "the level is stored"
