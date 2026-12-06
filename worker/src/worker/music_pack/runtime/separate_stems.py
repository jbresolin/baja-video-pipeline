"""Split one WAV file into speech, music and effects with Bandit v2.

Run by the worker (worker.music_pack.separation) with the music pack's own
Python, never imported by it:

    python separate_stems.py --input cut.wav --output-dir stems
                             --weights checkpoint.ckpt --result result.json

Input: a 48 kHz WAV (mono or stereo), as the worker's ffmpeg wrote it.
Output: speech.wav, music.wav and effects.wav in the output folder, each as
long as the input, 32-bit float; and a small JSON file saying what
happened. The stems are written under temporary names and renamed at the
very end, so three files with the final names always mean a finished run.

Exit code 0 only when all three stems were written. Anything else writes
{"ok": false, "error": "..."} and the same sentence on stderr: the worker
shows it to the reviewer. It never writes a stem it is not sure of.

The same run on the same PC gives the same samples: fixed pieces, no
random numbers, the model in evaluation mode.

`--device cpu` exists for a dry run on a PC without an NVIDIA GPU (and for
adding CPU-only PCs one day); the worker always asks for "cuda".
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from bandit_v2_settings import (
    CHUNK_SECONDS,
    CHUNKS_PER_MOMENT,
    MODEL_ARGUMENTS,
    MODEL_STEM_NAMES,
    SAMPLE_RATE_HZ,
    STEM_FILE_NAMES,
)
from batch_size import batch_size_for_free_memory
from checkpoint_weights import CheckpointError, model_weights_from, read_checkpoint
from chunked_separation import separate_in_pieces

EXIT_OK = 0
EXIT_FAILED = 1


class SeparationError(Exception):
    """Something the reviewer should read; the message is the whole explanation."""


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--input", required=True, help="48 kHz WAV to separate")
    parser.add_argument("--output-dir", required=True, help="folder for the three stems")
    parser.add_argument("--weights", required=True, help="the Bandit v2 checkpoint file")
    parser.add_argument("--result", required=True, help="where to write the JSON result")
    parser.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    return parser.parse_args(argv)


def read_audio(path: str):
    """The WAV as a (channels, samples) float32 tensor; refuses any other sample rate."""
    import soundfile
    import torch

    samples, sample_rate = soundfile.read(path, dtype="float32", always_2d=True)
    if sample_rate != SAMPLE_RATE_HZ:
        raise SeparationError(f"the audio is {sample_rate} Hz; the model needs {SAMPLE_RATE_HZ} Hz")
    if samples.shape[0] == 0:
        raise SeparationError("the audio file is empty")
    # soundfile gives (samples, channels); the model wants (channels, samples).
    return torch.from_numpy(samples.T.copy())


def build_model(weights_path: str, device: str):
    """The model with the published weights, ready to separate (evaluation mode)."""
    from bandit_v2.bandit import Bandit

    model = Bandit(**MODEL_ARGUMENTS)
    try:
        weights = model_weights_from(read_checkpoint(weights_path))
        # strict: a single missing or extra weight means the wrong file or
        # the wrong settings, and the result would be noise. Fail instead.
        model.load_state_dict(weights, strict=True)
    except (CheckpointError, RuntimeError) as error:
        raise SeparationError(f"the weights do not fit the model: {error}") from error
    return model.to(device).eval()


def choose_batch_size(device: str) -> int:
    if device != "cuda":
        return 1
    import torch

    free_bytes, _total_bytes = torch.cuda.mem_get_info()
    return batch_size_for_free_memory(free_bytes)


def write_stems(stems, output_dir: Path) -> None:
    """Write every stem under a temporary name, then rename them all."""
    import soundfile

    output_dir.mkdir(parents=True, exist_ok=True)
    finished = []
    for index, stem_name in enumerate(MODEL_STEM_NAMES):
        final_path = output_dir / STEM_FILE_NAMES[stem_name]
        temporary_path = output_dir / (STEM_FILE_NAMES[stem_name] + ".part")
        # (channels, samples) → soundfile's (samples, channels).
        # The format is named because ".part" hides the ".wav" ending.
        soundfile.write(
            temporary_path,
            stems[index].numpy().T,
            SAMPLE_RATE_HZ,
            subtype="FLOAT",
            format="WAV",
        )
        finished.append((temporary_path, final_path))
    for temporary_path, final_path in finished:
        os.replace(temporary_path, final_path)


def separate_file(arguments: argparse.Namespace) -> dict:
    """Do the whole job; returns the facts for the result file."""
    import torch

    if arguments.device == "cuda" and not torch.cuda.is_available():
        raise SeparationError("PyTorch does not see an NVIDIA GPU (CUDA is not available)")
    torch.manual_seed(0)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True

    started = time.monotonic()
    mix = read_audio(arguments.input)
    model = build_model(arguments.weights, arguments.device)
    batch_size = choose_batch_size(arguments.device)
    loaded = time.monotonic()

    stems = separate_in_pieces(
        model,
        mix,
        piece_samples=int(CHUNK_SECONDS * SAMPLE_RATE_HZ),
        pieces_per_moment=CHUNKS_PER_MOMENT,
        batch_size=batch_size,
        device=arguments.device,
    )
    if stems.shape[0] != len(MODEL_STEM_NAMES) or stems.shape[1:] != mix.shape:
        raise SeparationError(
            f"the model returned {tuple(stems.shape)} for audio shaped {tuple(mix.shape)}"
        )
    separated = time.monotonic()
    write_stems(stems, Path(arguments.output_dir))

    return {
        "ok": True,
        "audio_seconds": mix.shape[-1] / SAMPLE_RATE_HZ,
        "load_seconds": loaded - started,
        "separation_seconds": separated - loaded,
        "device": arguments.device,
        "device_name": torch.cuda.get_device_name(0) if arguments.device == "cuda" else "cpu",
        "batch_size": batch_size,
        "torch_version": torch.__version__,
    }


def write_result(path: str, result: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(result), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    try:
        result = separate_file(arguments)
    except Exception as error:  # every failure must reach the worker as a sentence
        # torch.cuda.OutOfMemoryError and friends carry long texts; the first line says it.
        message_lines = str(error).strip().splitlines()
        first_line = message_lines[0] if message_lines else "no message"
        sentence = f"{type(error).__name__}: {first_line}"
        write_result(arguments.result, {"ok": False, "error": sentence})
        print(sentence, file=sys.stderr)
        return EXIT_FAILED
    write_result(arguments.result, result)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
