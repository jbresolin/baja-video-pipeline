"""A delivered general video is flagged out of date when its lower third changes (LIVESTACK-74).

What this module is for: every clip remembers what it was rendered from,
and the job page says when the clip on air no longer matches the review
(design §25). A general video adds four such inputs: the "Vídeo geral" box,
the title, the second line and "Sem tarja". Changing any of them after
delivery must flag the clip, so the reviewer knows to reprocess it.

What these tests prove:
* a freshly delivered general clip matches its review;
* each of the four inputs, changed after delivery, flags the clip and is
  named in `changed` (the review UI writes the pt-BR sentence);
* a car's clip recorded before general videos existed (its inputs have no
  general fields) is not flagged by the upgrade.

What they deliberately do not cover: the pt-BR sentences
(tests/review_ui/test_general_video_page.py).
"""

import pytest

from orchestrator.testing.scenarios import review_to_ready
from tests.orchestrator.general_video_data import (
    INTERVIEW_SECOND_LINE,
    INTERVIEW_TITLE,
    changed_inputs,
    edit_review_ok,
    enroll_master,
    enroll_studio,
    job_in_review,
    make_general_ready,
    render_and_push,
)
from tests.orchestrator.test_render_inputs import render_and_push as render_and_push_like_0_8_0


def delivered_interview(harness):
    """An interview with a title and a second line, delivered to the studio."""
    master = enroll_master(harness)
    studio = enroll_studio(harness)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title=INTERVIEW_TITLE, second_line=INTERVIEW_SECOND_LINE)
    render_and_push(harness, master, studio, job_id)
    return job_id


def test_a_freshly_delivered_general_clip_matches_its_review(harness):
    # Arrange and act: the interview is delivered.
    job_id = delivered_interview(harness)

    # Assert: nothing is out of date, and the clip remembers its general inputs.
    assert changed_inputs(harness, job_id) == [], "a fresh clip matches its review"
    inputs = harness.job(job_id)["clip_versions"][0]["render_inputs"]
    assert (inputs["general_video"], inputs["general_title"]) == (True, INTERVIEW_TITLE), (
        "the clip must remember it is a general video and its title"
    )


@pytest.mark.parametrize(
    ("edit", "expected_changed"),
    [
        # A typo fixed in the title: the big pill would read differently.
        ({"general_title": "Entrevista · Diretora de prova"}, ["general_title"]),
        # The second line removed: the small pill would go (no prova either).
        ({"general_second_line": ""}, ["general_second_line"]),
        # "Sem tarja" ticked: the lower third would disappear (one reason,
        # not three: the title is still the one typed).
        ({"no_lower_third": True}, ["no_lower_third"]),
        # Not a general video after all: car 42's lower third instead of the
        # title. The box says it all for the lower third; car and passagem
        # are named too, as for any car clip whose car changed.
        (
            {"general_video": False, "car_number": 42, "passagem": 1},
            ["car_number", "passagem", "general_video"],
        ),
    ],
    ids=["title", "second-line", "sem-tarja", "unticked"],
)
def test_each_general_input_changed_after_delivery_flags_the_clip(harness, edit, expected_changed):
    # Arrange: the interview is on air.
    job_id = delivered_interview(harness)

    # Act: the reviewer saves `edit` (a plain save: nothing is rendered).
    edit_review_ok(harness, job_id, **edit)

    # Assert: the clip is out of date, for exactly these reasons.
    assert changed_inputs(harness, job_id) == expected_changed, (
        f"saving {edit} must flag {expected_changed}"
    )


def test_a_title_typed_while_sem_tarja_stays_ticked_changes_nothing_on_air(harness):
    # Arrange: a clip made "Sem tarja" from the start (no title, no second line).
    master = enroll_master(harness)
    studio = enroll_studio(harness)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title=None, no_lower_third=True)
    render_and_push(harness, master, studio, job_id)

    # Act: a title is typed later, "Sem tarja" still ticked.
    edit_review_ok(harness, job_id, general_title=INTERVIEW_TITLE)

    # Assert: no lower third on air and none in a new render: nothing to fix.
    assert changed_inputs(harness, job_id) == [], "a title nobody sees is no change"

    # Act: "Sem tarja" unticked: now the title would be drawn.
    edit_review_ok(harness, job_id, no_lower_third=False)

    # Assert: both the title and the lower third itself are named.
    assert changed_inputs(harness, job_id) == ["general_title", "no_lower_third"], (
        "a clip that gains a lower third with a title is out of date"
    )


def test_a_car_clip_from_before_general_videos_is_not_flagged(harness):
    # Arrange: car 42's clip delivered by a 0.8.0-like worker, whose report
    # has no general fields at all (like every clip before LIVESTACK-74).
    master = enroll_master(harness)
    studio = enroll_studio(harness)
    job_id = job_in_review(harness, master)
    review_to_ready(harness, job_id, car_number=42, passagem=1)
    render_and_push_like_0_8_0(harness, master, studio, job_id)

    # Act: read the comparison.
    changed = changed_inputs(harness, job_id)

    # Assert: "no general fields" reads as a car's clip, which it is.
    assert changed == [], "an old car clip must not be flagged by the upgrade"
