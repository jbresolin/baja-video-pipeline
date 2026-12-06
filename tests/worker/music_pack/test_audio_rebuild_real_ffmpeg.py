"""The rebuild maths on real (synthetic) sound, with the real ffmpeg (LIVESTACK-87).

What this module is for: test_music_audio.py checks the command lines;
this one runs them. Three made-up "stems" stand in for what the model
would give: a 300 Hz tone for speech, a 1000 Hz tone for music and a
3000 Hz tone for effects. Pure tones are used because each can then be
measured on its own in the result, with a narrow filter around its pitch.

What these tests prove, by measuring the rebuilt file:
  * "remover": the music's tone is gone, speech and effects are intact;
  * "reduzir" at -18 dB: the music's tone is 18 dB quieter than it was,
    speech and effects are intact;
  * in both cases the result is as loud as the original mix, within 1 dB.

What they do not cover: the model itself (a fake separator hands over the
three tones), and the picture.

Skipped when ffmpeg is not installed; CI installs the workers' build.
"""

import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from shared.ffmpeg import X264_ENCODER
from shared.models import MusicChoice
from worker.leases import CancelToken
from worker.media_tools import MediaTools
from worker.music_pack.clip_audio import MusicRequest, rebuild_clip_audio
from worker.music_pack.separation import StemFiles

ffmpeg_missing = shutil.which("ffmpeg") is None
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(ffmpeg_missing, reason="ffmpeg not installed"),
]

REAL_MEDIA = MediaTools("ffmpeg", "ffprobe", X264_ENCODER)
CLIP_SECONDS = 6
SPEECH_HZ, MUSIC_HZ, EFFECTS_HZ = 300, 1000, 3000
# How loud each made-up stem is (ffmpeg's "volume" of a full-scale tone).
# The music is the loudest part, as in a clip filmed next to a PA speaker.
SPEECH_LEVEL, MUSIC_LEVEL, EFFECTS_LEVEL = 0.10, 0.30, 0.15


def write_tone(path: Path, frequency_hz: int, level: float) -> None:
    """A 6-second stereo tone at 48 kHz, as loud as `level` says."""
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-y",
            "-f", "lavfi",
            "-i", f"sine=frequency={frequency_hz}:sample_rate=48000:duration={CLIP_SECONDS}",
            "-af", f"volume={level}",
            "-ac", "2", "-c:a", "pcm_f32le",
            str(path),
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip


def tone_level_db(audio: Path, frequency_hz: int) -> float:
    """How loud the tone at `frequency_hz` is inside `audio`, in dB (RMS level).

    A narrow band-pass filter keeps only that pitch (applied twice, so the
    other two tones are pushed far down); ffmpeg's volumedetect then prints
    the level of what is left as "mean_volume: -23.1 dB".
    """
    keep_only_that_pitch = f"bandpass=frequency={frequency_hz}:width_type=h:width=100"
    finished = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin",
            "-i", str(audio),
            "-af", f"{keep_only_that_pitch},{keep_only_that_pitch},volumedetect",
            "-f", "null", "-",
        ],
        check=True,
        capture_output=True,
        text=True,
    )  # fmt: skip
    for line in finished.stderr.splitlines():
        if "mean_volume:" in line:
            return float(line.split("mean_volume:")[1].split("dB")[0])
    raise AssertionError("ffmpeg printed no mean_volume line")


class SeparatorGivingTheThreeTones:
    """Stands in for the model: "separates" the mix into the tones it was made of."""

    def separate(self, audio, output_folder, *, time_limit_seconds, cancel) -> StemFiles:
        output_folder.mkdir(parents=True, exist_ok=True)
        stems = StemFiles(
            speech=output_folder / "speech.wav",
            music=output_folder / "music.wav",
            effects=output_folder / "effects.wav",
        )
        write_tone(stems.speech, SPEECH_HZ, SPEECH_LEVEL)
        write_tone(stems.music, MUSIC_HZ, MUSIC_LEVEL)
        write_tone(stems.effects, EFFECTS_HZ, EFFECTS_LEVEL)
        return stems


@pytest.fixture
def raw_with_the_three_tones(tmp_path) -> Path:
    """A "raw video" (sound only is enough here) holding the three tones mixed together."""
    raw = tmp_path / "raw.wav"
    inputs = []
    for frequency_hz, level in (
        (SPEECH_HZ, SPEECH_LEVEL),
        (MUSIC_HZ, MUSIC_LEVEL),
        (EFFECTS_HZ, EFFECTS_LEVEL),
    ):
        inputs += [
            "-f", "lavfi",
            "-i", f"sine=frequency={frequency_hz}:sample_rate=48000:duration={CLIP_SECONDS},"
            f"volume={level}",
        ]  # fmt: skip
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-y", *inputs,
            "-filter_complex", "amix=inputs=3:normalize=0",
            "-ac", "2", "-c:a", "pcm_f32le", str(raw),
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return raw


def rebuild(raw: Path, tmp_path: Path, choice: MusicChoice, reduce_db: float = -18.0) -> Path:
    """Run the worker's real rebuild on the whole 6-second raw; returns rebuilt.wav."""
    return rebuild_clip_audio(
        REAL_MEDIA,
        SeparatorGivingTheThreeTones(),
        8.5,
        MusicRequest(choice=choice, reduce_db=reduce_db),
        raw=raw,
        cut_in_s=0.0,
        cut_out_s=float(CLIP_SECONDS),
        work_folder=tmp_path / "music-work",
        cancel=CancelToken(None, threading.Event()),
    )


def test_remover_takes_the_music_out_and_keeps_the_loudness(raw_with_the_three_tones, tmp_path):
    # Arrange: the raw with speech, music and effects tones.
    raw = raw_with_the_three_tones
    original_loudness = REAL_MEDIA.measure_integrated_loudness(raw)
    speech_before = tone_level_db(raw, SPEECH_HZ)
    effects_before = tone_level_db(raw, EFFECTS_HZ)
    music_before = tone_level_db(raw, MUSIC_HZ)

    # Act: rebuild with "remover".
    rebuilt = rebuild(raw, tmp_path, MusicChoice.REMOVE)

    # Assert: the whole is as loud as before (within 1 dB)...
    rebuilt_loudness = REAL_MEDIA.measure_integrated_loudness(rebuilt)
    assert abs(rebuilt_loudness - original_loudness) <= 1.0, (
        "a clip without its music must be as loud as the original, within 1 dB"
    )
    # ...the music's tone is gone (at least 40 dB down: inaudible)...
    assert tone_level_db(rebuilt, MUSIC_HZ) < music_before - 40, "the music must be gone"
    # ...and speech and effects were both turned up by the same amount (the
    # loudness match), so their balance is what it was.
    speech_change = tone_level_db(rebuilt, SPEECH_HZ) - speech_before
    effects_change = tone_level_db(rebuilt, EFFECTS_HZ) - effects_before
    assert speech_change > 0, "the rest is turned up to make up for the missing music"
    assert abs(speech_change - effects_change) <= 0.5, "speech and effects keep their balance"


def test_reduzir_turns_the_music_down_18_db_and_keeps_the_loudness(
    raw_with_the_three_tones, tmp_path
):
    # Arrange: the same raw.
    raw = raw_with_the_three_tones
    original_loudness = REAL_MEDIA.measure_integrated_loudness(raw)
    speech_before = tone_level_db(raw, SPEECH_HZ)
    music_before = tone_level_db(raw, MUSIC_HZ)

    # Act: rebuild with "reduzir" at -18 dB.
    rebuilt = rebuild(raw, tmp_path, MusicChoice.REDUCE, reduce_db=-18.0)

    # Assert: as loud as before, within 1 dB...
    rebuilt_loudness = REAL_MEDIA.measure_integrated_loudness(rebuilt)
    assert abs(rebuilt_loudness - original_loudness) <= 1.0, (
        "a clip with reduced music must be as loud as the original, within 1 dB"
    )
    # ...and, compared with the speech (which the loudness match turned up
    # together with everything else), the music is 18 dB quieter than it was.
    music_against_speech_before = music_before - speech_before
    music_against_speech_after = tone_level_db(rebuilt, MUSIC_HZ) - tone_level_db(
        rebuilt, SPEECH_HZ
    )
    reduction = music_against_speech_before - music_against_speech_after
    assert abs(reduction - 18.0) <= 0.5, "the music must end up 18 dB quieter, give or take 0.5"


def test_only_the_reviewers_cut_is_rebuilt(raw_with_the_three_tones, tmp_path):
    # Arrange: the 6-second raw; the reviewer cut from 1.0 s to 4.0 s.
    raw = raw_with_the_three_tones

    # Act: rebuild that cut.
    rebuilt = rebuild_clip_audio(
        REAL_MEDIA,
        SeparatorGivingTheThreeTones(),
        8.5,
        MusicRequest(choice=MusicChoice.REMOVE, reduce_db=-18.0),
        raw=raw,
        cut_in_s=1.0,
        cut_out_s=4.0,
        work_folder=tmp_path / "music-work",
        cancel=CancelToken(None, threading.Event()),
    )

    # Assert: the sound that went to the model is 3 seconds long (the fake
    # separator returns 6-second tones whatever it is given, so the cut is
    # checked on the extracted file).
    extracted = rebuilt.parent / "original.wav"
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
         str(extracted)],
        check=True, capture_output=True, text=True,
    )  # fmt: skip
    assert abs(float(probe.stdout.strip()) - 3.0) <= 0.05, "only the 3-second cut is separated"
