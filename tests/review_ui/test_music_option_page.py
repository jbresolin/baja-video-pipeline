"""The review UI's side of "Música: manter / reduzir / remover" (LIVESTACK-87).

What this module is for: a reviewer chooses per video what happens to the
background music. The job page shows the choice with its risks, sends it
with the review, warns when a delivered clip no longer matches it, offers
a way out when no PC can do it, and lets the reviewer compare the clip's
sound with the original.

What these tests prove:
  * the job page shows the three choices (the saved one ticked) and says
    the risks in Portuguese, including that reduced music can still be
    recognised by platforms and that nothing is guaranteed about copyright;
  * the choice travels to the orchestrator with the review;
  * a clip that no longer matches says so in words;
  * a job waiting for a PC with the music pack says so in Portuguese and
    offers "Processar sem remover a música", which saves "manter";
  * "Ouvir: resultado / original" appears only for a clip whose music was
    reduced or removed, and only when both can be played;
  * the script that plays the original keeps it in step with the clip.

What they do not cover: the orchestrator's rules
(tests/orchestrator/test_music_removal_*.py), and a real browser.

Setup (conftest.py): `ui` is a signed-in browser against a fake
orchestrator holding a few jobs.
"""

import json
import shutil
import subprocess

import pytest

from orchestrator.domain.music_removal import NO_HOLDER_HAS_MUSIC_PACK
from review_ui.clip_inputs_view import difference_sentence
from review_ui.job_view import describe_waiting_reason
from review_ui.music_removal_view import NO_HOLDER_HAS_MUSIC_PACK_REASON, listen_switch
from review_ui.templating import STATIC_DIR
from shared.models import JobState, MusicChoice, RenderInputField, RenderInputs
from tests.review_ui.sample_data import comparison, make_job, previewed_job, rendered_inputs


def job_page(ui, fake_orchestrator, job) -> str:
    """Put `job` in the fake orchestrator and open its page."""
    fake_orchestrator.add_job(job)
    return ui.get(f"/review/jobs/{job.id}").text


def clip_with_music(job_id: str, clip_music: MusicChoice, *, cut_in_s: float = 1.0):
    """A delivered clip, with its preview, whose music was treated as `clip_music`."""
    clip = rendered_inputs(music=clip_music, cut_in_s=cut_in_s)
    now = rendered_inputs(music=clip_music, cut_in_s=cut_in_s, reported_by_worker=False)
    return previewed_job(job_id).model_copy(update={"clip_inputs": comparison(clip, now)})


# --- The choice on the job page ---


def test_a_new_video_shows_the_three_choices_with_manter_ticked(ui, fake_orchestrator):
    # Arrange: a video nobody reviewed yet.
    job = make_job("job-com-musica")

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: three radio buttons named "music", "keep" ticked by default.
    assert "Música de fundo" in html, "the choice has its own heading"
    assert 'name="music" value="keep" checked' in html, "'Manter' is the default"
    assert 'name="music" value="reduce" >' in html, "'Reduzir' is offered, not ticked"
    assert 'name="music" value="remove" >' in html, "'Remover' is offered, not ticked"


def test_the_saved_choice_is_the_one_ticked(ui, fake_orchestrator):
    # Arrange: a video saved with "remover".
    job = make_job("job-sem-musica", music=MusicChoice.REMOVE)

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: "remove" is ticked and "keep" is not.
    assert 'name="music" value="remove" checked' in html, "the saved choice is shown"
    assert 'name="music" value="keep" checked' not in html, "and only that one"


def test_the_page_says_the_risks_and_promises_nothing_about_copyright(ui, fake_orchestrator):
    # Arrange and act: any job page.
    html = job_page(ui, fake_orchestrator, make_job("job-avisos"))

    # Assert: the honest limits the brief asks for, in the page's own words.
    assert "Nunca é automático" in html, "it only happens when chosen"
    assert "Fala baixa sob música alta pode sumir" in html, "the risk, in one line"
    assert "ainda pode ser reconhecida pelas plataformas" in html, "reduced music is still music"
    assert "mas não garante" in html, "no promise about copyright claims"
    assert "Com “Sem áudio” marcado esta escolha não tem efeito" in html, "'Sem áudio' wins"


def test_the_choice_goes_to_the_orchestrator_with_the_review(ui, fake_orchestrator):
    # Arrange: a video on the fake orchestrator (its version is 3).
    fake_orchestrator.add_job(make_job("job-enviar"))

    # Act: what the page's form sends when the reviewer saves "reduzir".
    response = ui.patch(
        "/review/api/jobs/job-enviar/review",
        json={"expected_version": 3, "action": "save", "music": "reduce"},
    )

    # Assert: accepted, and the orchestrator's job now says "reduce".
    assert response.status_code == 200, response.text
    assert fake_orchestrator.jobs["job-enviar"].music == MusicChoice.REDUCE, (
        "the choice must reach the orchestrator"
    )


def test_a_choice_that_does_not_exist_is_refused_before_the_orchestrator(ui, fake_orchestrator):
    # Arrange: a video on the fake orchestrator.
    fake_orchestrator.add_job(make_job("job-errado"))

    # Act: something sends a word that is not one of the three.
    response = ui.patch(
        "/review/api/jobs/job-errado/review",
        json={"expected_version": 3, "action": "save", "music": "louder"},
    )

    # Assert: a validation error, and nothing changed.
    assert response.status_code == 400, "an unknown choice is a validation error"
    assert fake_orchestrator.jobs["job-errado"].music == MusicChoice.KEEP, "nothing was saved"


# --- A clip that no longer matches ---


# Each row: (how the clip on air was made, what the review says now, the sentence).
MUSIC_CHANGES = [
    # The usual story: delivered with its music, then somebody heard a song in it.
    pytest.param(
        RenderInputs(music=MusicChoice.KEEP),
        RenderInputs(music=MusicChoice.REMOVE),
        "O clipe no ar está com a música “mantida”; a revisão agora diz “removida”.",
        id="kept-then-remove",
    ),
    # An admin changed the Settings' reduce level after the clip was made.
    pytest.param(
        RenderInputs(music=MusicChoice.REDUCE, music_reduce_db=-18.0),
        RenderInputs(music=MusicChoice.REDUCE, music_reduce_db=-24.0),
        "O clipe no ar está com a música “reduzida em 18 dB”; "
        "a revisão agora diz “reduzida em 24 dB”.",
        id="reduce-level-changed",
    ),
    # A clip from before this feature has no record: its music was kept.
    pytest.param(
        RenderInputs(),
        RenderInputs(music=MusicChoice.REDUCE, music_reduce_db=-18.0),
        "O clipe no ar está com a música “mantida”; a revisão agora diz “reduzida em 18 dB”.",
        id="clip-from-before-the-feature",
    ),
]


@pytest.mark.parametrize(("clip", "now", "expected_sentence"), MUSIC_CHANGES)
def test_a_changed_music_choice_is_said_in_words(clip, now, expected_sentence):
    # Arrange: the row's clip and review. Act: ask for the sentence.
    sentence = difference_sentence(RenderInputField.MUSIC, clip, now)

    # Assert: the row's sentence.
    assert sentence == expected_sentence, "the warning must say what was done and what is asked"


# --- Waiting for a PC with the music pack ---


def test_the_ui_knows_the_orchestrators_waiting_sentence():
    # Arrange and act: compare the sentence the orchestrator writes with the
    # one the review UI looks for (they live in two packages).
    described = describe_waiting_reason(NO_HOLDER_HAS_MUSIC_PACK)

    # Assert: the same sentence, shown in Portuguese with no English left over.
    assert NO_HOLDER_HAS_MUSIC_PACK_REASON == NO_HOLDER_HAS_MUSIC_PACK, (
        "the two copies of the sentence must stay equal"
    )
    assert described.text.startswith("Esperando um PC com o original que tenha a remoção"), (
        "the reviewer reads it in Portuguese"
    )
    assert described.detail is None, "nothing is left in English"


def test_a_job_waiting_for_the_pack_offers_to_process_without_it(ui, fake_orchestrator):
    # Arrange: a ready video set to "remover" while no PC has the music pack.
    job = make_job(
        "job-esperando",
        state=JobState.READY,
        music=MusicChoice.REMOVE,
        waiting_reason=NO_HOLDER_HAS_MUSIC_PACK,
    )

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: the reason in Portuguese, and the button with the way out.
    assert "Esperando um PC com o original que tenha a remoção de música instalada" in html
    assert 'id="music-wait"' in html, "the banner with the offer"
    assert "Processar sem remover a música" in html, "the button"
    assert "data-keep-music" in html, "the button the page script listens for"


def test_a_job_waiting_for_something_else_gets_no_such_offer(ui, fake_orchestrator):
    # Arrange: a ready video waiting because its PC is offline; music kept.
    job = make_job(
        "job-pc-desligado",
        state=JobState.READY,
        waiting_reason="waiting for a holder of the raw to come back online (or be resumed)",
    )

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: no offer. Keeping the music would not help here.
    assert 'id="music-wait"' not in html, "the offer is only for the music pack wait"


def test_pressing_the_button_saves_manter_and_nothing_else(ui, fake_orchestrator):
    # Arrange: the waiting job, reviewed as car 42, passagem 3.
    waiting = make_job(
        "job-liberar",
        state=JobState.READY,
        music=MusicChoice.REMOVE,
        car_number=42,
        passagem=3,
        waiting_reason=NO_HOLDER_HAS_MUSIC_PACK,
    )
    fake_orchestrator.add_job(waiting)

    # Act: what the button does.
    response = ui.post("/review/api/jobs/job-liberar/keep-music", json={})

    # Assert: the music choice is "keep" now, the rest of the review is as
    # it was, and the answer carries the sentence the page shows.
    saved = fake_orchestrator.jobs["job-liberar"]
    assert response.status_code == 200, response.text
    assert saved.music == MusicChoice.KEEP, "the music is kept"
    assert (saved.car_number, saved.passagem) == (42, 3), "nothing else of the review changed"
    assert response.json()["message"].startswith("Música mantida"), "the page says what happened"


# --- "Ouvir: resultado / original" under "Ver clipe" ---


def test_a_clip_without_its_music_can_be_compared_with_the_original(ui, fake_orchestrator):
    # Arrange: a delivered clip whose music was removed, cut from second 12.5.
    job = clip_with_music("job-comparar", MusicChoice.REMOVE, cut_in_s=12.5)

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: the switch is under the preview, "resultado" chosen; the
    # original's sound comes from the review proxy, and the page knows the
    # cut-in so both can be played from the same moment.
    assert 'id="clip-listen" data-cut-in="12.5"' in html, "the switch, with the clip's cut-in"
    assert 'name="clip_listen" value="result" checked' in html, "what goes on air is the default"
    assert 'name="clip_listen" value="original"' in html, "the original can be chosen"
    assert 'id="clip-listen-original"' in html and "/proxies/job-comparar.mp4" in html, (
        "the original sound is the review proxy's"
    )
    assert "Compare para conferir se alguma fala sumiu" in html, "what the switch is for"


def test_a_clip_that_kept_its_music_has_no_switch(ui, fake_orchestrator):
    # Arrange: a delivered clip with its music as recorded.
    job = clip_with_music("job-sem-comparar", MusicChoice.KEEP)

    # Act: open its page.
    html = job_page(ui, fake_orchestrator, job)

    # Assert: no switch; the two sounds would be the same.
    assert 'id="clip-listen"' not in html, "nothing to compare when the music was kept"


def test_no_switch_when_the_original_cannot_be_played():
    # Arrange: the clip's music was removed, but the review proxy is gone
    # from the server (deleted to free disk).
    job = clip_with_music("job-sem-proxy", MusicChoice.REMOVE).model_copy(
        update={"proxy_available": False}
    )

    # Act: ask for the switch.
    switch = listen_switch(job)

    # Assert: none, rather than a switch whose "original" plays nothing.
    assert switch is None, "a switch that cannot play the original is not shown"


# --- The page script that plays the original in step with the clip ---

NODE_SCRIPT = """
const input = JSON.parse(process.env.CASES);
const { originalTimeFor, keepOriginalInStep, applyListenChoice } = await import(input.clip_listen);

// Stand-ins for the <video> (the clip's preview) and the hidden <audio>
// (the original sound): only what the script reads and sets.
function preview(currentTime, paused) { return { currentTime, paused, muted: false }; }
function original(currentTime) {
  return { currentTime, playing: false,
           play() { this.playing = true; }, pause() { this.playing = false; } };
}

// The clip was cut from second 12.5 of the raw.
const cutIn = 12.5;

// 1. Where the original must be when the clip is at 3 s.
const mapped = originalTimeFor(cutIn, 3);

// 2. Choosing "original" while the clip plays at 3 s.
const videoA = preview(3, false), audioA = original(0);
applyListenChoice("original", videoA, audioA, cutIn);

// 3. Choosing "original" while the clip is paused: nothing may start playing.
const videoB = preview(3, true), audioB = original(0);
applyListenChoice("original", videoB, audioB, cutIn);

// 4. Back to "result".
const videoC = preview(3, false), audioC = original(15.5);
audioC.playing = true; videoC.muted = true;
applyListenChoice("result", videoC, audioC, cutIn);

// 5. Drift: a tenth of a second is left alone, a whole second is corrected.
const small = original(15.6); keepOriginalInStep(preview(3, false), small, cutIn);
const large = original(16.5); keepOriginalInStep(preview(3, false), large, cutIn);

console.log(JSON.stringify({
  mapped,
  original_chosen: { muted: videoA.muted, at: audioA.currentTime, playing: audioA.playing },
  original_chosen_paused: { muted: videoB.muted, playing: audioB.playing },
  result_chosen: { muted: videoC.muted, playing: audioC.playing },
  small_drift_at: small.currentTime,
  large_drift_at: large.currentTime,
}));
"""


@pytest.fixture(scope="module")
def script_results():
    if shutil.which("node") is None:
        pytest.skip("Node.js is not installed")
    cases = {"clip_listen": (STATIC_DIR / "js" / "clip_listen.js").as_uri()}
    finished = subprocess.run(
        ["node", "--input-type=module", "-e", NODE_SCRIPT],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env={"CASES": json.dumps(cases), "PATH": shutil.os.environ["PATH"]},
    )
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)


def test_second_zero_of_the_clip_is_the_cut_in_of_the_original(script_results):
    # Arrange: a clip cut from second 12.5. Act (in Node): where is the
    # original when the clip is at 3 s?
    mapped = script_results["mapped"]

    # Assert: 12.5 + 3.
    assert mapped == 15.5, "the original plays from the cut-in on"


def test_choosing_original_mutes_the_clip_and_plays_the_original_from_the_same_moment(
    script_results,
):
    # Arrange and act (in Node): "original" chosen while the clip plays at 3 s.
    chosen = script_results["original_chosen"]

    # Assert: the clip is muted (one sound at a time) and the original
    # plays from second 15.5.
    assert chosen == {"muted": True, "at": 15.5, "playing": True}, (
        "the original takes over at the same moment of the video"
    )


def test_choosing_original_while_paused_starts_nothing(script_results):
    # Arrange and act (in Node): "original" chosen while the clip is paused.
    chosen = script_results["original_chosen_paused"]

    # Assert: muted and ready, but silent until the reviewer presses play.
    assert chosen == {"muted": True, "playing": False}, "sound must not start by itself"


def test_choosing_result_stops_the_original_and_unmutes_the_clip(script_results):
    # Arrange and act (in Node): back to "resultado".
    chosen = script_results["result_chosen"]

    # Assert: the clip's own sound again, the original stopped.
    assert chosen == {"muted": False, "playing": False}, "what goes on air is heard again"


def test_the_original_is_moved_back_in_step_only_when_it_really_drifted(script_results):
    # Arrange and act (in Node): the original a tenth of a second off, and
    # a whole second off, while the clip is at 3 s (original wanted at 15.5).
    small, large = script_results["small_drift_at"], script_results["large_drift_at"]

    # Assert: the small drift is left alone (correcting it constantly would
    # make the sound stutter); the large one is corrected.
    assert small == 15.6, "a tenth of a second is not corrected"
    assert large == 15.5, "a whole second is"
