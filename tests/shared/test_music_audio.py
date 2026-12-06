"""Putting a clip's sound back together without its music: the rules and commands (LIVESTACK-87).

What this module is for: shared.music_audio says how the three parts the
model gives (speech, music, effects) become the clip's sound again, and
how loud the result must be.

What these tests prove, with numbers and command lines only (no audio):
  * "remover" leaves the music out; "reduzir" keeps it at the given level;
  * the rebuilt sound is turned up to the original's loudness, but never
    by more than 12 dB, and not at all when nothing could be measured;
  * ffmpeg's loudness report is read correctly, silence included;
  * the final render can take its sound from the rebuilt file.

What they do not cover: that the commands do the right thing to real
sound (tests/worker/music_pack/test_audio_rebuild_real_ffmpeg.py).
"""

from pathlib import Path

import pytest

from shared.ffmpeg import X264_ENCODER, build_final_render_command
from shared.models import MusicChoice
from shared.music_audio import (
    MAX_MATCHING_GAIN_DB,
    build_extract_cut_audio_command,
    build_rebuild_command,
    matching_gain_db,
    music_gain_db,
    parse_integrated_loudness,
)

SPEECH = Path("stems/speech.wav")
EFFECTS = Path("stems/effects.wav")
MUSIC = Path("stems/music.wav")

# The end of what `ffmpeg -af ebur128` prints for a normal recording.
EBUR128_REPORT = """\
[Parsed_ebur128_0 @ 0x55d0c8a4b2c0] Summary:

  Integrated loudness:
    I:         -19.7 LUFS
    Threshold: -30.2 LUFS

  Loudness range:
    LRA:         6.3 LU
    Threshold: -40.1 LUFS
    LRA low:   -24.9 LUFS
    LRA high:  -18.6 LUFS
"""
# The same for a file of pure silence: the meter reports its floor.
EBUR128_REPORT_OF_SILENCE = EBUR128_REPORT.replace("-19.7 LUFS", "-70.0 LUFS")


def filter_graph_of(command: list[str]) -> str:
    return command[command.index("-filter_complex") + 1]


def test_remover_leaves_the_music_out_entirely():
    # Arrange and act: ask how loud the music is for "remover".
    gain = music_gain_db(MusicChoice.REMOVE, reduce_db=-18.0)

    # Assert: None means "not in the mix at all" (not "very quiet").
    assert gain is None, "'remover' must not keep any of the music stem"


def test_reduzir_keeps_the_music_at_the_settings_level():
    # Arrange and act: ask how loud the music is for "reduzir" at -18 dB.
    gain = music_gain_db(MusicChoice.REDUCE, reduce_db=-18.0)

    # Assert: turned down by exactly that much.
    assert gain == -18.0, "'reduzir' turns the music down by the Settings' level"


def test_manter_is_never_rebuilt():
    # Arrange, act and assert: a clip that keeps its music is not separated
    # at all, so asking is a programming mistake and says so.
    with pytest.raises(ValueError):
        music_gain_db(MusicChoice.KEEP, reduce_db=-18.0)


# Each row: (original loudness, rebuilt loudness, gain to add, why).
MATCHING_GAINS = [
    # The usual case: the music was a third of the sound; 4 dB went with it.
    pytest.param(-19.0, -23.0, 4.0, id="music-was-part-of-the-sound"),
    # A clip with no music: nothing changed, nothing to add.
    pytest.param(-21.0, -21.0, 0.0, id="no-music-in-the-clip"),
    # A clip that was almost only music: 30 dB is missing, but turning the
    # leftovers up that far would put the model's faint mistakes on air.
    pytest.param(-16.0, -46.0, MAX_MATCHING_GAIN_DB, id="almost-only-music-is-capped"),
    # Silence, or a clip too short for the meter: nothing sensible to match.
    pytest.param(None, -23.0, 0.0, id="original-not-measurable"),
    pytest.param(-19.0, None, 0.0, id="rebuilt-not-measurable"),
]


@pytest.mark.parametrize(("original_lufs", "rebuilt_lufs", "expected_gain_db"), MATCHING_GAINS)
def test_the_rebuilt_sound_is_brought_back_to_the_originals_loudness(
    original_lufs, rebuilt_lufs, expected_gain_db
):
    # Arrange: the row's two measurements. Act: work out the gain.
    gain = matching_gain_db(original_lufs, rebuilt_lufs)

    # Assert: the difference, within the limits.
    assert gain == expected_gain_db, "gain = original − rebuilt, at most +12 dB, 0 if unmeasured"


def test_the_loudness_report_is_read_from_ffmpegs_summary():
    # Arrange and act: read the report of a normal recording.
    loudness = parse_integrated_loudness(EBUR128_REPORT)

    # Assert: the "I:" line, not the threshold or the range lines.
    assert loudness == -19.7, "the integrated loudness is the 'I:' value"


def test_silence_and_missing_reports_measure_as_nothing():
    # Arrange and act: a report of pure silence, and no report at all.
    of_silence = parse_integrated_loudness(EBUR128_REPORT_OF_SILENCE)
    of_nothing = parse_integrated_loudness("ffmpeg printed something else entirely")

    # Assert: both are "not measurable", never a number to do sums with.
    assert of_silence is None, "the meter's floor (-70 LUFS) means silence"
    assert of_nothing is None, "no report, no number"


def test_the_cut_audio_command_takes_the_reviewers_cut_at_48_khz_stereo():
    # Arrange and act: the command for a cut from 2.0 s to 9.5 s.
    command = build_extract_cut_audio_command(Path("raw.mp4"), Path("original.wav"), 2.0, 9.5)

    # Assert: it starts at the cut-in, lasts 7.5 s, drops the picture and
    # writes 48 kHz stereo (what the model was trained on).
    assert command[command.index("-ss") + 1] == "2.000", "starts at the cut-in"
    assert command[command.index("-t") + 1] == "7.500", "lasts as long as the clip"
    assert "-vn" in command, "no picture"
    assert command[command.index("-ar") + 1] == "48000", "48 kHz"
    assert command[command.index("-ac") + 1] == "2", "stereo"


def test_the_rebuild_command_for_remover_adds_speech_and_effects_only():
    # Arrange and act: the rebuild for "remover" with a 4 dB loudness match.
    command = build_rebuild_command(
        SPEECH, EFFECTS, MUSIC, Path("rebuilt.wav"),
        choice=MusicChoice.REMOVE, reduce_db=-18.0, extra_gain_db=4.0,
    )  # fmt: skip

    # Assert: two inputs added as they are, then the 4 dB.
    graph = filter_graph_of(command)
    assert str(MUSIC) not in command, "the music file is not even read"
    assert graph == "[0:a][1:a]amix=inputs=2:normalize=0,volume=4.00dB[rebuilt]"


def test_the_rebuild_command_for_reduzir_turns_the_music_down_first():
    # Arrange and act: the rebuild for "reduzir" at -18 dB, no loudness match yet.
    command = build_rebuild_command(
        SPEECH, EFFECTS, MUSIC, Path("rebuilt.wav"), choice=MusicChoice.REDUCE, reduce_db=-18.0
    )

    # Assert: the third input (the music) is turned down, then all three are added.
    assert filter_graph_of(command) == (
        "[2:a]volume=-18.00dB[music];"
        "[0:a][1:a][music]amix=inputs=3:normalize=0,volume=0.00dB[rebuilt]"
    )


def test_the_final_render_can_take_its_sound_from_the_rebuilt_file():
    # Arrange and act: the render command with a replacement sound.
    command = build_final_render_command(
        Path("raw.mp4"), Path("clip.mp4"), 2.0, 9.5, X264_ENCODER,
        replacement_audio=Path("rebuilt.wav"),
    )  # fmt: skip

    # Assert: the rebuilt file is the second input (number 1; the raw is
    # number 0), the sound comes from it through the usual loudnorm, and
    # the raw's own sound is not used. It is not seeked (-ss belongs to the
    # raw only): the rebuilt file already starts at the cut-in.
    graph = filter_graph_of(command)
    assert command.count("-i") == 2, "the raw and the rebuilt sound"
    assert command[-1 - command[::-1].index("-i") + 1] == "rebuilt.wav", "the last input"
    assert "[1:a:0]loudnorm=" in graph, "the clip's sound is the rebuilt file's"
    assert "[0:a:0]" not in graph, "the raw's sound is not used"
    assert command.count("-ss") == 1, "only the raw is seeked"


def test_without_a_replacement_the_render_command_is_exactly_as_before():
    # Arrange and act: the same render with and without the new argument left at None.
    before = build_final_render_command(Path("raw.mp4"), Path("clip.mp4"), 2.0, 9.5, X264_ENCODER)
    explicit_none = build_final_render_command(
        Path("raw.mp4"), Path("clip.mp4"), 2.0, 9.5, X264_ENCODER, replacement_audio=None
    )

    # Assert: identical, and still reading the raw's sound: clips that keep
    # their music are rendered byte for byte as they always were.
    assert before == explicit_none, "the new option must not change existing renders"
    assert "[0:a:0]loudnorm=" in filter_graph_of(before), "the raw's own sound, as always"
