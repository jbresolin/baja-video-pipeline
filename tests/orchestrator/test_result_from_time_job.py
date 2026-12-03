"""Where the result line starts, as the job page and the live blocks see it (LIVESTACK-75).

What this module is for: for a prova without a clock the orchestrator
works out where the result line starts, in raw-video seconds, and puts it
on the job (Job.pass_result.result_start_s), with the prova's mode
(`seconds_before_end`, `from_mark`) and the reviewer's "Resultado" mark:

* from the mark: start = the job's `result_mark_s`; **no mark, the whole
  clip** (None), exactly as before;
* the last N seconds: start = the cut-out (or the video's duration
  without one) minus N, rounded down to the millisecond, never before the
  cut-in (the speed's rule, shared.pass_clock.start_before_clip_end);
* neither: the whole clip (None).

What these tests prove, through the HTTP API of a real orchestrator (the
test harness) with the real Suspensão table (car 14's first attempt:
"Passou · 1 cone"): the start in each mode (mark, mark missing, end mode
with a cut-out, without one, a clip shorter than N); the mark stored,
cleared, snapped to the end when a hair past it, refused when clearly
past it; a mark kept but unused when the prova is not in the mark mode;
the live blocks bringing the mode before a save; "Testar" naming the
mode; and a general video never having any of it.

What they do not cover: the render task and the render feature
(test_result_from_time_render.py), the "clip no longer matches" check
(test_result_from_time_inputs.py), the rule's arithmetic
(tests/shared/test_speed_before_end_rule.py) and the job page.
"""

import pytest

from tests.orchestrator.result_from_time_data import (
    FROM_MARK_CONFIG_TEXT,
    LAST_3_S_CONFIG_TEXT,
    ST1_LINE,
    VIDEO_DURATION_S,
    WHOLE_CLIP_CONFIG_TEXT,
    st1_job,
)
from tests.orchestrator.suspensao_data import set_up_suspensao
from tests.orchestrator.test_avf_speed import new_video
from tests.orchestrator.test_render_inputs import edit_review
from tests.orchestrator.test_suspensao_verdict_job import click_testar


def save_review(harness, job_id, **fields):
    """Press "Salvar" on the job page with these fields; the answer, whatever it is."""
    body = {"action": "save", "expected_version": harness.job(job_id)["version"], **fields}
    return harness.client.patch(f"/jobs/{job_id}/review", json=body, auth=harness.reviewer_auth)


# --- From the "Resultado" mark ---


def test_the_result_starts_at_the_reviewers_mark(harness):
    # Arrange: car 14's Suspensão 1 job, ST1 set to show its result from the mark.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)

    # Act: the reviewer cuts 0.5–9.5 s, marks the car crossing the line at
    # 6.2 s, and saves.
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Assert: the job knows the mode, the mark, the line, and the start is the mark.
    job = harness.job(job_id)
    result = job["pass_result"]
    assert result["from_mark"] is True, "the job page must know the mark mode"
    assert result["seconds_before_end"] is None, "not the end mode"
    assert result["text"] == ST1_LINE, "the line itself is unchanged"
    assert job["result_mark_s"] == 6.2, "the mark is stored on the job"
    assert result["result_mark_s"] == 6.2, "and repeated in the result for the page"
    assert result["result_start_s"] == 6.2, "the result starts at the mark"


def test_without_a_mark_the_result_is_on_the_whole_clip(harness):
    # Arrange: car 14's job in the mark mode.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)

    # Act: the reviewer saves the cuts and marks nothing.
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5)

    # Assert: the mode is known, but with no mark there is no start: the whole clip.
    result = harness.job(job_id)["pass_result"]
    assert result["from_mark"] is True, "the mode is the prova's, mark or not"
    assert result["result_mark_s"] is None, "nothing was marked"
    assert result["result_start_s"] is None, "no mark means the whole clip, as before"


def test_the_mark_can_be_removed(harness):
    # Arrange: car 14's job in the mark mode, marked at 6.2 s.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Act: the reviewer presses "Limpar" and saves (the page sends clear_result_mark).
    edit_review(harness, job_id, clear_result_mark=True)

    # Assert: no mark, so the result is on the whole clip again.
    job = harness.job(job_id)
    assert job["result_mark_s"] is None, "the mark is gone"
    assert job["pass_result"]["result_start_s"] is None, "back to the whole clip"


def test_leaving_the_mark_out_keeps_it(harness):
    # Arrange: car 14's job marked at 6.2 s.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Act: a later save that does not mention the mark (only the cut-out moves).
    edit_review(harness, job_id, cut_out_s=10.0)

    # Assert: "left out = keep", as for every other field.
    assert harness.job(job_id)["result_mark_s"] == 6.2, "a save without the mark must keep it"


@pytest.mark.parametrize(
    "typed_mark_s",
    [
        # The end rounded up to the next millisecond by the page.
        pytest.param(12.0004, id="rounded-up-to-the-millisecond"),
        # The proxy one frame (at 30 fps) longer than the raw.
        pytest.param(12.033, id="one-frame-past-the-end"),
    ],
)
def test_a_mark_a_hair_past_the_end_is_saved_as_the_end(harness, typed_mark_s):
    # Arrange: car 14's job in the mark mode, in a 12 s video.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)

    # Act: the reviewer marks the very last frame and the page rounds it past the end.
    response = save_review(harness, job_id, result_mark_s=typed_mark_s)

    # Assert: saved, and the mark is the video's last moment (the review.py rule).
    assert response.status_code == 200, response.text
    assert harness.job(job_id)["result_mark_s"] == VIDEO_DURATION_S, (
        "a result mark a hair past the end must be stored as the video's duration"
    )


def test_a_mark_clearly_past_the_end_is_refused(harness):
    # Arrange: car 14's job in the mark mode, in a 12 s video.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)

    # Act: a mark half a second past the end (a typing mistake).
    response = save_review(harness, job_id, result_mark_s=12.5)

    # Assert: refused with the reason, and nothing stored.
    assert response.status_code == 422, "half a second past the end is a mistake"
    assert "result_mark_s is past the end of the video" in response.text, "the error names it"
    assert harness.job(job_id)["result_mark_s"] is None, "a refused save stores nothing"


# --- The last N seconds of the clip ---


# Each row: the cuts saved, the start expected, and why the row exists.
END_MODE_CASES = [
    # The brief's example: 3 s before a cut-out at 9.5 s.
    pytest.param({"cut_in_s": 0.5, "cut_out_s": 9.5}, 6.5, id="before-the-cut-out"),
    # No cuts saved ("Salvar" leaves them empty): the clip ends with the 12 s video.
    pytest.param({}, 9.0, id="no-cut-out-the-videos-end"),
    # A clip shorter than 3 s: from its first frame, never before the cut-in.
    pytest.param({"cut_in_s": 7.5, "cut_out_s": 9.5}, 7.5, id="clip-shorter-than-n"),
    # A cut-out between milliseconds: the start is rounded down to the millisecond.
    pytest.param({"cut_in_s": 0.5, "cut_out_s": 9.5005}, 6.5, id="rounded-down"),
]


@pytest.mark.parametrize(("cuts", "start"), END_MODE_CASES)
def test_in_the_end_mode_the_result_starts_n_seconds_before_the_end(harness, cuts, start):
    # Arrange: car 14's job, ST1 set to show the result for the last 3 s.
    job_id = st1_job(harness, LAST_3_S_CONFIG_TEXT)

    # Act: the reviewer saves these cuts (and marks nothing).
    edit_review(harness, job_id, **cuts)

    # Assert: the job knows the mode, and the start is worked out from the cuts.
    result = harness.job(job_id)["pass_result"]
    assert result["seconds_before_end"] == 3, "the job page must know N"
    assert result["from_mark"] is False, "not the mark mode"
    assert result["result_start_s"] == start, f"the result must start at {start} s"


def test_moving_the_cut_out_moves_the_start(harness):
    # Arrange: car 14's job in the end mode, cut at 9.5 s (start 6.5 s).
    job_id = st1_job(harness, LAST_3_S_CONFIG_TEXT)
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5)

    # Act: the reviewer moves the cut-out to 8.25 s.
    edit_review(harness, job_id, cut_out_s=8.25)

    # Assert: the start follows it, still 3 s before the end.
    assert harness.job(job_id)["pass_result"]["result_start_s"] == 5.25, "it follows the cut-out"


def test_a_stored_mark_is_kept_but_not_used_outside_the_mark_mode(harness):
    # Arrange: car 14's job in the mark mode, marked at 6.2 s.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Act: the admin switches ST1 to the last 3 s (the mark mode's page sent the mark).
    set_up_suspensao(harness, config_text=LAST_3_S_CONFIG_TEXT)

    # Assert: the mark stays stored, the start is 3 s before the cut-out.
    job = harness.job(job_id)
    assert job["result_mark_s"] == 6.2, "switching the mode must not lose the mark"
    assert job["pass_result"]["result_start_s"] == 6.5, "the end mode ignores the mark"


def test_without_either_key_the_result_is_on_the_whole_clip_as_before(harness):
    # Arrange: ST1 as on main (neither key), car 14's job marked anyway.
    job_id = st1_job(harness, WHOLE_CLIP_CONFIG_TEXT)

    # Act: the reviewer saves cuts and a result mark (an API client may send one).
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Assert: no mode, no start: the line is on the whole clip.
    result = harness.job(job_id)["pass_result"]
    assert (result["seconds_before_end"], result["from_mark"]) == (None, False), "no mode"
    assert result["result_start_s"] is None, "the whole clip, as before LIVESTACK-75"


# --- The live blocks, "Testar", general videos ---


def test_choosing_the_prova_on_a_new_video_brings_the_mode_before_a_save(harness):
    # Arrange: ST1 in the mark mode; a new video with nothing typed.
    set_up_suspensao(harness, config_text=FROM_MARK_CONFIG_TEXT)
    job_id = new_video(harness)

    # Act: the form says Suspensão 1, car 14, passagem 1 (nothing saved).
    response = harness.client.get(
        f"/jobs/{job_id}/pass-preview",
        params={"prova": "Suspensão 1", "car_number": 14, "passagem": 1},
        auth=harness.reviewer_auth,
    )

    # Assert: the result block brings the mark mode, so the page can offer the mark.
    assert response.status_code == 200, response.text
    result = response.json()["pass_result"]
    assert result["from_mark"] is True, "the live block must bring the mark mode"
    assert result["text"] == ST1_LINE, "and the line"
    assert result["result_start_s"] is None, "no mark yet: the whole clip"


@pytest.mark.parametrize(
    ("config_text", "seconds", "from_mark"),
    [
        # The end mode: "Testar" says "(aparece 3 s antes do fim do clipe)".
        pytest.param(LAST_3_S_CONFIG_TEXT, 3, False, id="last-3-s"),
        # The mark mode: "(aparece na marca de resultado)".
        pytest.param(FROM_MARK_CONFIG_TEXT, None, True, id="from-the-mark"),
        # Neither: nothing more to say.
        pytest.param(WHOLE_CLIP_CONFIG_TEXT, None, False, id="whole-clip"),
    ],
)
def test_testar_says_the_mode(harness, config_text, seconds, from_mark):
    # Arrange: event 26SU with ST1 configured in this mode.
    set_up_suspensao(harness, config_text=config_text)

    # Act: the admin tests ST1 for car 14's first attempt.
    answer = click_testar(harness, "ST1", 14, 1)

    # Assert: the line, and the mode the Settings page will name.
    assert answer["text"] == ST1_LINE, "the line a render would burn in"
    assert answer["result_seconds_before_end"] == seconds, "N, or None"
    assert answer["result_from_mark"] is from_mark, "the mark mode, or not"


def test_a_general_video_never_has_a_result_start(harness):
    # Arrange: car 14's job in the mark mode, marked at 6.2 s.
    job_id = st1_job(harness, FROM_MARK_CONFIG_TEXT)
    edit_review(harness, job_id, cut_in_s=0.5, cut_out_s=9.5, result_mark_s=6.2)

    # Act: the reviewer ticks "Vídeo geral" and gives it a title.
    edit_review(harness, job_id, general_video=True, general_title="Entrevista")

    # Assert: a general video has no result at all, so no mode and no start.
    result = harness.job(job_id)["pass_result"]
    assert result["configured"] is False, "results never apply to a general video"
    assert result["from_mark"] is False, "so no mark mode"
    assert result["result_start_s"] is None, "and no start"
