"""The small rules inside the music pack's script that need no PyTorch (LIVESTACK-87).

What this module is for: the pack's script (worker/music_pack/runtime/)
runs with PyTorch on a PC with a GPU, which CI does not have. Its
decisions that are plain arithmetic or dictionary work are kept in
functions that import nothing heavy, so they can be tested everywhere:

  * how many 8-second pieces go to the GPU at once, from its free memory;
  * where each piece of a long clip starts, and how pieces fade at their edges;
  * which entries of the published checkpoint are the model's weights, and
    under which names;
  * that reading a checkpoint never imports or runs foreign code.

What these tests do not cover: the model, the audio, the GPU
(test_runtime_with_torch.py runs the script where PyTorch is installed;
test_separate_stems_real.py runs it for real on a PC with the weights).
"""

import io
import pickle

import pytest

from tests.worker.music_pack.runtime_scripts import load_runtime_script

batch_size = load_runtime_script("batch_size")
chunked_separation = load_runtime_script("chunked_separation")
checkpoint_weights = load_runtime_script("checkpoint_weights")
bandit_v2_settings = load_runtime_script("bandit_v2_settings")

GIGABYTE = 1024**3

# Each row: (free GPU memory in GB, pieces per batch, why this row exists).
BATCH_SIZES = [
    # The smallest card allowed (4 GB): one piece at a time, as João's
    # brief asks for small cards.
    pytest.param(4, 1, id="4-gb-card"),
    # 6 GB free: 1 GB model + 1 GB reserve leaves 4 GB, one 2.5 GB piece fits.
    pytest.param(6, 1, id="6-gb-free"),
    # 8 GB free: 6 GB usable, two pieces.
    pytest.param(8, 2, id="8-gb-free"),
    # The test PC (16 GB): 14 GB usable would fit five; never more than 4,
    # because a wrapper that sent 8 at once overflowed this very card.
    pytest.param(16, 4, id="16-gb-card-is-capped"),
    # A card busy with a game: hardly anything free. Still try one piece
    # (if it does not fit, the script fails with "out of memory", honestly).
    pytest.param(1, 1, id="almost-nothing-free"),
]


@pytest.mark.parametrize(("free_gigabytes", "expected_pieces"), BATCH_SIZES)
def test_the_batch_size_follows_the_free_gpu_memory(free_gigabytes, expected_pieces):
    # Arrange: a GPU with the row's free memory. Act: choose the batch size.
    pieces = batch_size.batch_size_for_free_memory(free_gigabytes * GIGABYTE)

    # Assert: the row's number.
    assert pieces == expected_pieces, "1 on small cards, never more than 4"


def test_pieces_start_every_step_until_the_audio_ends():
    # Arrange: 10 seconds of audio at 48 kHz; a new piece every 2 seconds.
    ten_seconds, two_seconds = 480_000, 96_000

    # Act: plan where the pieces start.
    starts = chunked_separation.plan_piece_starts(ten_seconds, two_seconds)

    # Assert: at 0, 2, 4, 6 and 8 seconds: every sample is inside a piece.
    assert starts == [0, 96_000, 192_000, 288_000, 384_000], "one piece every two seconds"


def test_empty_audio_is_refused_rather_than_planned():
    # Arrange, act and assert: nothing to cut into pieces is a mistake of
    # the caller, said out loud.
    with pytest.raises(ValueError):
        chunked_separation.plan_piece_starts(0, 96_000)


def test_a_piece_counts_less_at_its_edges_and_fully_in_the_middle():
    # Arrange and act: the weights of a 10-sample piece fading over 3 samples.
    weights = chunked_separation.edge_fade_weights_list(10, 3)

    # Assert: rising at the start, 1 in the middle, falling at the end, the
    # same on both sides, and never zero (a sample covered by one piece
    # only must still be divided by something).
    assert weights == [0.25, 0.5, 0.75, 1.0, 1.0, 1.0, 1.0, 0.75, 0.5, 0.25]
    assert min(weights) > 0, "no weight may be zero"


def test_the_models_weights_are_found_under_the_training_programs_prefix():
    # Arrange: a checkpoint shaped like the published one: the training
    # program kept the model in an attribute called "model", next to its
    # own loss state and counters.
    checkpoint = {
        "epoch": 120,
        "state_dict": {
            "model.band_split.norm_fc_modules.0.combined.0.weight": "tensor A",
            "model.mask_estim.speech.freq_weights.0": "tensor B",
            "loss_handler.window": "not a model weight",
        },
    }

    # Act: pick out the model's weights.
    weights = checkpoint_weights.model_weights_from(checkpoint)

    # Assert: the two model entries, without the "model." prefix (the names
    # a freshly built model uses), and the loss state left out.
    assert weights == {
        "band_split.norm_fc_modules.0.combined.0.weight": "tensor A",
        "mask_estim.speech.freq_weights.0": "tensor B",
    }, "only the model's weights, under the model's own names"


def test_the_marker_of_a_compiled_module_is_removed_from_weight_names():
    # Arrange: some PyTorch versions save a compiled part of the model
    # with "_orig_mod." in the middle of each name.
    checkpoint = {"state_dict": {"model.tf_model._orig_mod.seqband.0.weight": "tensor"}}

    # Act: pick out the model's weights.
    weights = checkpoint_weights.model_weights_from(checkpoint)

    # Assert: the name a freshly built model uses.
    assert list(weights) == ["tf_model.seqband.0.weight"], "the marker must be removed"


def test_a_file_holding_a_bare_model_is_used_as_it_is():
    # Arrange: a plain dictionary of weights, with no training program around it.
    bare = {"band_split.weight": "tensor A", "tf_model.weight": "tensor B"}

    # Act: pick out the model's weights.
    weights = checkpoint_weights.model_weights_from(bare)

    # Assert: unchanged.
    assert weights == bare, "nothing to strip from a bare model"


def test_a_file_that_is_not_a_checkpoint_is_refused_with_a_reason():
    # Arrange, act and assert: a list instead of a dictionary, and a
    # dictionary with no weights, both say what is wrong.
    with pytest.raises(checkpoint_weights.CheckpointError):
        checkpoint_weights.model_weights_from(["not", "a", "checkpoint"])
    with pytest.raises(checkpoint_weights.CheckpointError):
        checkpoint_weights.model_weights_from({"state_dict": {}})


class TrainingSettingsFromAnotherProgram:
    """Stands in for a class of the authors' training program found in the checkpoint."""

    was_ever_built = False

    def __init__(self) -> None:
        self.learning_rate = 0.001

    def __setstate__(self, state) -> None:
        type(self).was_ever_built = True


def test_reading_a_checkpoint_never_builds_objects_of_foreign_classes():
    # Arrange: a pickle (the format of a checkpoint) holding plain data
    # next to an object of a class from some other program.
    pickled = pickle.dumps(
        {
            "epoch": 120,
            "names": ["speech", "music"],
            "settings": TrainingSettingsFromAnotherProgram(),
        }
    )
    TrainingSettingsFromAnotherProgram.was_ever_built = False

    # Act: read it with the pack's data-only reader.
    loaded = checkpoint_weights.DataOnlyUnpickler(io.BytesIO(pickled)).load()

    # Assert: the plain data came out; the foreign object became an inert
    # placeholder and none of its class's code ran. This is what lets the
    # pack read the published file without installing (or trusting) the
    # authors' training libraries.
    assert loaded["epoch"] == 120 and loaded["names"] == ["speech", "music"], "plain data is read"
    assert isinstance(loaded["settings"], checkpoint_weights.IgnoredObject), (
        "a foreign class is replaced by a placeholder"
    )
    assert TrainingSettingsFromAnotherProgram.was_ever_built is False, "its code must not run"


def test_the_model_is_built_for_48_khz_with_the_three_stems_in_order():
    # Arrange and act: read the settings the script builds the model from.
    arguments = bandit_v2_settings.MODEL_ARGUMENTS

    # Assert: 48 kHz (the published weights only fit that; a copy of this
    # configuration elsewhere silently assumes 44.1 kHz), and the stems in
    # the model's output order, each with the file it is written to.
    assert arguments["fs"] == 48000, "the weights were trained at 48 kHz"
    assert arguments["stems"] == ["speech", "music", "sfx"], "the model's output order"
    assert bandit_v2_settings.STEM_FILE_NAMES == {
        "speech": "speech.wav",
        "music": "music.wav",
        "sfx": "effects.wav",
    }, "the worker looks for exactly these three files"
