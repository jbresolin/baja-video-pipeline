"""Rendering a clip with "Música: reduzir / remover" on a worker (LIVESTACK-87).

What this module is for: when the task says to reduce or remove the
music, the worker first rebuilds the clip's sound (cut the audio, split
it with the music pack, add the parts back together, match the loudness)
and then renders the clip with that sound instead of the raw's.

What these tests prove, with a fake ffmpeg (it records each command) and
a fake separator (it writes three small files), so no audio is processed:
  * the steps run in order and the final render takes its sound from the
    rebuilt file, still through the usual loudness normalisation;
  * "remover" leaves the music out; "reduzir" keeps it turned down by the
    task's level;
  * the rebuilt sound is brought back to the original's loudness;
  * every way the separation can fail (no pack on this PC, a crash, a
    timeout) fails the task with the reason, and no clip is delivered;
  * "Sem áudio", a raw without sound and "manter" never start a separation;
  * the temporary audio files are deleted, and the report says what was done.

What they do not cover: the real maths on real audio
(test_audio_rebuild_real_ffmpeg.py), and the real separation.
"""

from dataclasses import replace

from shared.models import MusicChoice, MusicPackState
from tests.worker.fakes import FULL_HD_WITH_AUDIO
from tests.worker.music_pack.pack_fakes import MEASURED_SPEED, FakeSeparator
from tests.worker.test_process import hold_raw, process_task
from worker.music_pack.manager import PackStatus


class ReadyPackWith:
    """Stands in for an installed music pack: ready, with the given separator."""

    def __init__(self, separator: FakeSeparator) -> None:
        self._separator = separator

    def render_features(self) -> list[str]:
        return ["music_removal"]

    def status(self) -> PackStatus:
        return PackStatus(MusicPackState.READY, speed_x_realtime=MEASURED_SPEED)

    def separator(self) -> FakeSeparator:
        return self._separator


def give_the_worker_a_ready_pack(harness, separator: FakeSeparator | None = None) -> FakeSeparator:
    separator = separator or FakeSeparator()
    harness.env.music_pack = ReadyPackWith(separator)
    return separator


def ffmpeg_steps(harness) -> list[str]:
    """What each ffmpeg command was for, in the order they ran."""
    return [what for what, _command in harness.media.commands]


def filter_graph_of(command: list[str]) -> str:
    return command[command.index("-filter_complex") + 1]


def test_remover_rebuilds_the_sound_and_renders_the_clip_with_it(harness, raw_bytes):
    # Arrange: a worker with the pack, holding car 42's Enduro video; the
    # task says "remover".
    separator = give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render it.
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: the audio steps ran in order before the render...
    assert ffmpeg_steps(harness)[:4] == [
        "music: cut audio",
        "music: rebuild",
        "music: match loudness",
        "final render",
    ], "cut the audio, rebuild it, match its loudness, then render"
    assert len(separator.calls) == 1, "the pack separated the cut exactly once"
    # ...the cut that was separated is the reviewer's cut (2.0 s to 9.5 s)...
    cut_command = harness.media.command_for("music: cut audio")
    assert cut_command[cut_command.index("-ss") + 1] == "2.000", "the audio starts at the cut-in"
    assert cut_command[cut_command.index("-t") + 1] == "7.500", "and lasts as long as the clip"
    # ...and the render reads its sound from the rebuilt file, through the
    # same loudnorm every clip gets, not from the raw (input 0).
    render = harness.media.command_for("final render")
    assert any(argument.endswith("rebuilt.wav") for argument in render), (
        "the render must take the rebuilt sound as an input"
    )
    graph = filter_graph_of(render)
    assert "[0:a:0]" not in graph, "the raw's own sound must not be used"
    assert "loudnorm" in graph, "the rebuilt sound still goes through loudnorm"
    assert harness.orchestrator.failures == [], "the task must succeed"


def test_remover_adds_speech_and_effects_and_leaves_the_music_out(harness, raw_bytes):
    # Arrange: as above.
    give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render with "remover".
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: the rebuild adds two files, speech and effects, and the
    # music file is not even an input.
    rebuild = harness.media.command_for("music: rebuild")
    inputs = [rebuild[index + 1] for index, word in enumerate(rebuild) if word == "-i"]
    assert [name.rsplit("/", 1)[-1] for name in inputs] == ["speech.wav", "effects.wav"], (
        "only speech and effects go into a clip without music"
    )
    assert "amix=inputs=2:normalize=0" in filter_graph_of(rebuild), "added as they are"


def test_reduzir_keeps_the_music_turned_down_by_the_tasks_level(harness, raw_bytes):
    # Arrange: the task says "reduzir" at the Settings' -18 dB.
    give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render it.
    harness.claim_and_run(process_task(job, music=MusicChoice.REDUCE, music_reduce_db=-18.0))

    # Assert: three inputs, and the music (the third) is turned down 18 dB
    # before the three are added.
    graph = filter_graph_of(harness.media.command_for("music: rebuild"))
    assert "[2:a]volume=-18.00dB[music]" in graph, "the music stem is turned down by 18 dB"
    assert "amix=inputs=3:normalize=0" in graph, "speech, effects and the quiet music are added"


def test_the_rebuilt_sound_is_turned_up_to_the_originals_loudness(harness, raw_bytes):
    # Arrange: the original cut measures -20 LUFS; with the music gone the
    # rest measures -26 LUFS: 6 dB quieter.
    give_the_worker_a_ready_pack(harness)
    harness.media.loudness_by_file_name = {"original.wav": -20.0, "unmatched.wav": -26.0}
    job = hold_raw(harness, raw_bytes)

    # Act: render with "remover".
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: the last rebuild adds exactly those 6 dB, so the clip is as
    # loud as it was and not quieter than its neighbours on the stream.
    graph = filter_graph_of(harness.media.command_for("music: match loudness"))
    assert graph.endswith("volume=6.00dB[rebuilt]"), "the missing 6 dB must be added back"


def test_the_time_limit_follows_the_clip_and_the_pcs_measured_speed(harness, raw_bytes):
    # Arrange: a 7.5-second cut on a PC that measured 8.5× real time.
    separator = give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render with "remover".
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: 180 s to start plus four times the expected 7.5 ÷ 8.5 seconds.
    [(_audio, time_limit)] = separator.calls
    assert round(time_limit, 2) == round(180 + 7.5 / MEASURED_SPEED * 4, 2), (
        "the separation's time limit comes from the clip length and the measured speed"
    )


def test_without_the_pack_the_task_fails_with_the_reason_and_no_clip(harness, raw_bytes):
    # Arrange: this PC has no music pack (it was removed a moment ago, say),
    # yet it was handed a "remover" task.
    job = hold_raw(harness, raw_bytes)

    # Act: try to render it.
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: the failure is reported with a sentence saying why, for
    # another PC to take over ("worker" scope), and nothing was rendered:
    # a clip with the music still in must never go out quietly.
    [(failed_job_id, failure)] = harness.orchestrator.failures
    assert failed_job_id == job.job_id, "the failure is about this job"
    assert "não tem a remoção de música instalada" in failure.message, "the reason must be said"
    assert failure.scope == "worker", "another PC with the pack may still do it"
    assert "final render" not in ffmpeg_steps(harness), "no clip may be rendered"
    assert not harness.storage.clip_path(job.job_id).exists(), "and none may be left on disk"


def test_a_separation_that_fails_fails_the_task_with_its_sentence(harness, raw_bytes):
    # Arrange: the pack's script runs past its time limit on this clip.
    timeout_sentence = "a separação da música passou do tempo limite de 184 s e foi interrompida"
    give_the_worker_a_ready_pack(harness, FakeSeparator(failure=timeout_sentence))
    job = hold_raw(harness, raw_bytes)

    # Act: try to render it.
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: the reviewer gets that sentence, and no clip was rendered.
    [(_job_id, failure)] = harness.orchestrator.failures
    assert failure.message == timeout_sentence, "the reason must reach the reviewer unchanged"
    assert "final render" not in ffmpeg_steps(harness), "no clip may be rendered"


def test_the_temporary_audio_is_deleted_after_a_render_and_after_a_failure(harness, raw_bytes):
    # Arrange: one job that renders fine and one whose separation fails.
    give_the_worker_a_ready_pack(harness)
    good_job = hold_raw(harness, raw_bytes)
    harness.claim_and_run(process_task(good_job, music=MusicChoice.REMOVE))
    give_the_worker_a_ready_pack(harness, FakeSeparator(failure="a separação da música falhou"))
    bad_job = hold_raw(harness, raw_bytes + b"another video")

    # Act: the second one fails.
    harness.claim_and_run(process_task(bad_job, music=MusicChoice.REMOVE))

    # Assert: neither left its WAV folder behind in tmp/ (minutes of
    # uncompressed sound are hundreds of megabytes).
    leftovers = [path.name for path in harness.storage.tmp_dir.iterdir() if "music" in path.name]
    assert leftovers == [], "the temporary audio must be deleted in both cases"


def test_manter_never_touches_the_pack(harness, raw_bytes):
    # Arrange: a worker with the pack; the task keeps the music (the default).
    separator = give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render it.
    harness.claim_and_run(process_task(job))

    # Assert: no separation, and the render is the one every clip gets:
    # the raw's own sound through loudnorm.
    assert separator.calls == [], "a clip that keeps its music is not separated"
    assert ffmpeg_steps(harness)[0] == "final render", "no audio steps before the render"
    assert "[0:a:0]loudnorm" in filter_graph_of(harness.media.command_for("final render"))


def test_sem_audio_wins_over_remover(harness, raw_bytes):
    # Arrange: a task that says both "Sem áudio" and "remover" (an older
    # orchestrator might send that; the current one sends "keep").
    separator = give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render it.
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE, no_audio=True))

    # Assert: nothing is separated and the clip has no sound at all.
    assert separator.calls == [], "with no sound there is nothing to separate"
    assert "-an" in harness.media.command_for("final render"), "the clip goes out without sound"


def test_a_raw_without_sound_is_rendered_without_separation(harness, raw_bytes):
    # Arrange: the camera's microphone was off: ffprobe finds no audio.
    separator = give_the_worker_a_ready_pack(harness)
    harness.media.info = replace(FULL_HD_WITH_AUDIO, has_audio=False)
    job = hold_raw(harness, raw_bytes)

    # Act: render with "remover".
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: no separation, no failure.
    assert separator.calls == [], "a raw without sound has nothing to separate"
    assert harness.orchestrator.failures == [], "and that is not an error"


def test_the_report_says_what_was_done_with_the_music(harness, raw_bytes):
    # Arrange: a "reduzir" render at -18 dB.
    give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)

    # Act: render it.
    harness.claim_and_run(process_task(job, music=MusicChoice.REDUCE, music_reduce_db=-18.0))

    # Assert: the render-inputs report (what the job page later compares
    # the review against) carries the choice and the level.
    [(_job_id, report)] = harness.orchestrator.render_inputs
    assert report.music == MusicChoice.REDUCE, "the report must say the music was reduced"
    assert report.music_reduce_db == -18.0, "and by how much"


def test_a_changed_music_choice_renders_again_instead_of_reusing_the_clip(harness, raw_bytes):
    # Arrange: a clip rendered with its music whose lease was lost before
    # delivery; the clip is still on disk.
    give_the_worker_a_ready_pack(harness)
    job = hold_raw(harness, raw_bytes)
    harness.claim_and_run(process_task(job))
    renders_before = ffmpeg_steps(harness).count("final render")

    # Act: the same job comes back with "remover".
    harness.claim_and_run(process_task(job, music=MusicChoice.REMOVE))

    # Assert: it rendered again; reusing the old clip would deliver the music.
    assert ffmpeg_steps(harness).count("final render") == renders_before + 1, (
        "a different music choice must never reuse the earlier clip"
    )
