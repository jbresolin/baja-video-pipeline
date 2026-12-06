"""The music pack's script, run for real on the CPU with made-up weights (LIVESTACK-87).

What this module is for: CI has no PyTorch, and no NVIDIA GPU, so the
script cannot run there. On a machine where PyTorch happens to be
installed this file runs the whole script end to end on the CPU: it
builds the real model with random (untrained) weights, saves them in the
shape of the published checkpoint, and separates two seconds of noise.

What these tests prove (where they run): the vendored model code builds
and loads with our settings, the checkpoint reader finds the weights, the
piece-by-piece separation returns stems exactly as long as the input, the
three files are written, and a checkpoint that does not fit is refused.

What they do not prove: that the result sounds right. Random weights give
noise; only the real weights on a real clip can show that
(test_separate_stems_real.py).

Skipped entirely where PyTorch, torchaudio or soundfile are missing (CI).
Run them with:
    uv run --with torch==2.7.1 --with torchaudio==2.7.1 --with soundfile \
        pytest tests/worker/music_pack/test_runtime_with_torch.py
They take a few minutes on a laptop CPU.
"""

import json

import pytest

torch = pytest.importorskip("torch", reason="PyTorch is not installed here")
pytest.importorskip("torchaudio", reason="torchaudio is not installed here")
soundfile = pytest.importorskip("soundfile", reason="soundfile is not installed here")

from tests.worker.music_pack.runtime_scripts import load_runtime_script  # noqa: E402

separate_stems = load_runtime_script("separate_stems")
bandit_v2_settings = load_runtime_script("bandit_v2_settings")

SAMPLE_RATE = 48000


@pytest.fixture(scope="module")
def checkpoint_with_random_weights(tmp_path_factory):
    """A file shaped like the published checkpoint, holding an untrained model."""
    from bandit_v2.bandit import Bandit

    torch.manual_seed(7)
    model = Bandit(**bandit_v2_settings.MODEL_ARGUMENTS)
    checkpoint = {
        "epoch": 0,
        "state_dict": {f"model.{name}": value for name, value in model.state_dict().items()},
    }
    path = tmp_path_factory.mktemp("weights") / "checkpoint-random.ckpt"
    torch.save(checkpoint, path)
    return path


def write_two_seconds_of_stereo_noise(path) -> int:
    """A quiet 2-second stereo WAV; returns its length in samples."""
    samples = torch.randn(2 * SAMPLE_RATE, 2) * 0.05
    soundfile.write(path, samples.numpy(), SAMPLE_RATE, subtype="FLOAT")
    return samples.shape[0]


def run_script(tmp_path, weights, audio) -> tuple[int, dict]:
    """Run the script as the worker does, but on the CPU; returns (exit code, result)."""
    result_file = tmp_path / "stems" / "result.json"
    exit_code = separate_stems.main(
        [
            "--input", str(audio),
            "--output-dir", str(tmp_path / "stems"),
            "--weights", str(weights),
            "--result", str(result_file),
            "--device", "cpu",
        ]
    )  # fmt: skip
    return exit_code, json.loads(result_file.read_text(encoding="utf-8"))


def test_the_script_writes_three_stems_as_long_as_the_input(
    tmp_path, checkpoint_with_random_weights
):
    # Arrange: two seconds of stereo noise.
    audio = tmp_path / "cut.wav"
    input_samples = write_two_seconds_of_stereo_noise(audio)

    # Act: run the script.
    exit_code, result = run_script(tmp_path, checkpoint_with_random_weights, audio)

    # Assert: success, and three stereo files of exactly the input's length
    # at 48 kHz (a stem one sample short would drift against the picture).
    assert exit_code == 0 and result["ok"] is True, f"the script must succeed: {result}"
    for name in ("speech.wav", "music.wav", "effects.wav"):
        stem, sample_rate = soundfile.read(tmp_path / "stems" / name, always_2d=True)
        assert sample_rate == SAMPLE_RATE, f"{name} must be 48 kHz"
        assert stem.shape == (input_samples, 2), f"{name} must be as long as the input, in stereo"
    assert result["audio_seconds"] == 2.0, "the result reports how much audio it separated"


def test_weights_that_do_not_fit_the_model_are_refused(tmp_path):
    # Arrange: a "checkpoint" with one made-up entry: the wrong file.
    wrong = tmp_path / "wrong.ckpt"
    torch.save({"state_dict": {"model.not_a_layer.weight": torch.zeros(3)}}, wrong)
    audio = tmp_path / "cut.wav"
    write_two_seconds_of_stereo_noise(audio)

    # Act: run the script.
    exit_code, result = run_script(tmp_path, wrong, audio)

    # Assert: it fails and says the weights do not fit, and writes no stem.
    # (Loading "what fits" and going on would produce noise instead of speech.)
    assert exit_code != 0 and result["ok"] is False, "wrong weights must fail the run"
    assert "do not fit the model" in result["error"], "the reason must be said"
    assert not (tmp_path / "stems" / "speech.wav").exists(), "no stem may be written"


def test_audio_at_another_sample_rate_is_refused(tmp_path, checkpoint_with_random_weights):
    # Arrange: a 44.1 kHz file (the worker always sends 48 kHz).
    audio = tmp_path / "cut.wav"
    soundfile.write(audio, (torch.randn(44100, 2) * 0.05).numpy(), 44100, subtype="FLOAT")

    # Act: run the script.
    exit_code, result = run_script(tmp_path, checkpoint_with_random_weights, audio)

    # Assert: refused with the two rates named, rather than separated at
    # the wrong pitch.
    assert exit_code != 0, "the wrong sample rate must fail the run"
    assert "44100" in result["error"] and "48000" in result["error"], "both rates are named"
