"""Which PCs are offered the music pack: NVIDIA GPU, 4 GB, recent driver (LIVESTACK-87).

What this module is for: João decided the pack is for NVIDIA PCs only (on
a CPU a 60-second clip takes minutes). worker.music_pack.gpu_check asks
the NVIDIA driver's own tool, `nvidia-smi`, and turns its answer into
"supported" or a pt-BR sentence the page shows instead of the button.

What these tests prove, feeding the check the text nvidia-smi prints:
each kind of PC gets the right answer and the right sentence.

What they do not cover: running nvidia-smi itself, and whether PyTorch
really works on a given card (the install's self-test decides that).
"""

import pytest

from worker.music_pack.gpu_check import (
    DRIVER_TOO_OLD,
    NO_NVIDIA_GPU,
    NOT_ENOUGH_MEMORY,
    check_gpu,
)


def nvidia_smi_prints(text: str | None):
    """A stand-in for running nvidia-smi: it "prints" `text` (None = it could not run)."""
    return lambda: text


def test_a_gaming_pc_with_a_recent_driver_is_supported():
    # Arrange: what nvidia-smi prints on a PC with a 12 GB RTX 3060.
    output = "NVIDIA GeForce RTX 3060, 12288, 576.52\n"

    # Act: check it.
    check = check_gpu(nvidia_smi_prints(output))

    # Assert: supported, with the card's name for the page.
    assert check.supported is True, "12 GB and driver 576 are enough"
    assert check.gpu_name == "NVIDIA GeForce RTX 3060", "the page shows the card's name"
    assert check.problem is None, "a supported PC has no problem sentence"


# Each row: (what nvidia-smi prints, the sentence the page must show).
UNSUPPORTED_PCS = [
    # A laptop with integrated graphics: nvidia-smi does not exist there.
    pytest.param(None, NO_NVIDIA_GPU, id="no-nvidia-driver"),
    # nvidia-smi runs but lists no card (driver installed, card removed).
    pytest.param("", NO_NVIDIA_GPU, id="no-card-listed"),
    # An old 2 GB card: the model needs about 3 GB at the very least.
    pytest.param(
        "NVIDIA GeForce GTX 1050, 2048, 576.52\n",
        NOT_ENOUGH_MEMORY.format(name="NVIDIA GeForce GTX 1050", memory_gb="2"),
        id="two-gigabyte-card",
    ),
    # A good card whose driver is older than the pack's PyTorch needs.
    pytest.param(
        "NVIDIA GeForce RTX 3060, 12288, 531.14\n",
        DRIVER_TOO_OLD.format(driver="531.14", minimum=570),
        id="driver-too-old",
    ),
]


@pytest.mark.parametrize(("nvidia_smi_output", "expected_sentence"), UNSUPPORTED_PCS)
def test_pcs_that_cannot_have_the_pack_get_a_sentence_saying_why(
    nvidia_smi_output, expected_sentence
):
    # Arrange: a PC whose nvidia-smi prints the row's text.
    run = nvidia_smi_prints(nvidia_smi_output)

    # Act: check it.
    check = check_gpu(run)

    # Assert: not supported, with exactly the sentence for that case.
    assert check.supported is False, "this PC must not be offered the install"
    assert check.problem == expected_sentence, "the page must say why, in plain words"


def test_a_four_gigabyte_card_is_enough_even_if_it_reports_a_little_less():
    # Arrange: a "4 GB" card, which some drivers report as 4096 MiB and
    # others as a few MiB less.
    output = "NVIDIA GeForce GTX 1650, 4040, 572.83\n"

    # Act: check it.
    check = check_gpu(nvidia_smi_prints(output))

    # Assert: supported. João's rule is "at least 4 GB", meaning a 4 GB card.
    assert check.supported is True, "a nominal 4 GB card must be accepted"


def test_with_two_cards_the_bigger_one_decides():
    # Arrange: a workstation with an old 2 GB card for the screens and a
    # 16 GB card for the work.
    output = "NVIDIA GeForce GT 1030, 2048, 576.52\nNVIDIA GeForce RTX 4080, 16376, 576.52\n"

    # Act: check it.
    check = check_gpu(nvidia_smi_prints(output))

    # Assert: supported because of the big card.
    assert check.supported is True, "one card with enough memory is enough"
    assert check.gpu_name == "NVIDIA GeForce RTX 4080", "the bigger card is the one named"
