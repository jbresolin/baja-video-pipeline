"""The one REAL test: the pack's script with the real weights on a real GPU (LIVESTACK-87).

What this module is for: everything else around the music pack is tested
with fakes. This test runs the real thing once: the installed pack's
Python, the real script, the published Bandit v2 weights, the PC's NVIDIA
GPU, on a recording you choose.

It is skipped unless you ask for it, because it needs a PC with the pack
installed (CI has neither a GPU nor the 446 MB weights). To run it on a
PC where "Instalar remoção de música" finished:

    set BVP_MUSIC_PACK_FOLDER=D:\\BajaWorker\\music_pack
    set BVP_MUSIC_TEST_AUDIO=C:\\clipes\\entrevista-com-musica.wav
    uv run pytest tests/worker/music_pack/test_separate_stems_real.py -m slow -s

(On Linux: export instead of set.) The audio must be a 48 kHz WAV; make
one from any video with:
    ffmpeg -i video.mp4 -vn -ac 2 -ar 48000 -c:a pcm_f32le audio.wav

What the test proves: the script runs within its time limit, writes three
stems as long as the input, and the stems are not silence. Whether the
music is really gone is for your ears: the test prints where the stems
are so you can listen to them.

What it does not prove: anything about clips you did not try.
"""

import os
import subprocess
import threading
from pathlib import Path

import pytest

from worker.leases import CancelToken
from worker.music_pack.manager import SEPARATION_SCRIPT_NAME, runtime_folder
from worker.music_pack.pack_folder import PackFolder
from worker.music_pack.pack_lock import load_pack_lock
from worker.music_pack.separation import PackStemSeparator

PACK_FOLDER = os.environ.get("BVP_MUSIC_PACK_FOLDER")
TEST_AUDIO = os.environ.get("BVP_MUSIC_TEST_AUDIO")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not (PACK_FOLDER and TEST_AUDIO),
        reason="set BVP_MUSIC_PACK_FOLDER and BVP_MUSIC_TEST_AUDIO to run the real separation",
    ),
]


def duration_seconds(audio: Path) -> float:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
         str(audio)],
        check=True, capture_output=True, text=True,
    )  # fmt: skip
    return float(probe.stdout.strip())


def test_the_real_script_separates_a_real_recording_on_this_pcs_gpu(tmp_path):
    # Arrange: the installed pack and the recording named in the environment.
    folder = PackFolder(Path(PACK_FOLDER))
    audio = Path(TEST_AUDIO)
    separator = PackStemSeparator(
        python_program=folder.environment_python,
        script=runtime_folder() / SEPARATION_SCRIPT_NAME,
        weights=folder.weights_folder / load_pack_lock().weights.file_name,
        in_use=threading.Lock(),
    )
    clip_seconds = duration_seconds(audio)

    # Act: separate it, allowing ten minutes.
    stems = separator.separate(
        audio,
        tmp_path / "stems",
        time_limit_seconds=600.0,
        cancel=CancelToken(None, threading.Event()),
    )

    # Assert: three stems, each as long as the recording (within a frame of
    # video), none of them an empty file; and a measured speed.
    for stem in (stems.speech, stems.music, stems.effects):
        assert abs(duration_seconds(stem) - clip_seconds) < 0.04, f"{stem.name} must be as long"
        assert stem.stat().st_size > 1000, f"{stem.name} must hold audio"
    assert stems.speed_x_realtime and stems.speed_x_realtime > 0, "the speed must be measured"
    print(f"\nSeparated at {stems.speed_x_realtime:.1f}x real time on {stems.device_name}.")
    print(f"Listen to the stems in: {stems.speech.parent}")
