"""The lower third of a general video, and rendering one (worker, LIVESTACK-74).

Background for a beginner: every clip gets a "lower third" burned in at
the bottom left: two rounded boxes ("pills"). For a car's video the big
one holds the car number (in a small coloured "chip") and the team, the
small one the prova, the passagem and the school. A general video (an
interview, several cars on the track) is about no one car, so:

* the big pill holds the video's **title**, with **no car chip**;
* the small pill holds the **second line** if one was typed, otherwise the
  **prova's name** if one was chosen, otherwise there is no small pill;
* with "Sem tarja" there is no lower third at all: the render gets no
  overlay picture, while the cuts, the turn and "Sem áudio" still apply.

What these tests prove: the three lower-third variants match their golden
images (pictures a human checked by eye), which pill shows what, that
"Sem tarja" draws nothing, and that the worker tells the orchestrator what
it drew and renders again when the title changes.

What they deliberately do not cover: the look of the pills themselves
(sizes, colours, capitals: test_overlay.py checks those for car videos,
and general videos use the very same pills of the layout).

To refresh the golden images after a deliberate change of the look:
    uv run python tests/worker/overlay_golden.py
"""

from dataclasses import replace

import pytest
from PIL import Image

from tests.worker import overlay_theme_values as theme
from tests.worker.overlay_golden import (
    GENERAL_GOLDEN_CASES,
    GENERAL_TEXT,
    GENERAL_TITLE,
    count_differing_pixels,
    render_golden,
)
from tests.worker.overlay_parts import is_muted, lay_out_overlay, runs_of
from tests.worker.test_overlay import pill_rows
from tests.worker.test_process import hold_raw, process_task

# What the orchestrator sends for an interview with a second line.
GENERAL_TASK_FIELDS = dict(
    prova=None,
    car_number=None,
    team_name=None,
    passagem=None,
    general_video=True,
    general_title=GENERAL_TITLE,
    general_second_line="Organização Baja SAE Brasil",
    clip_relative_path="geral/20261201-1405-entrevista-diretor-de-prova.mp4",
)


@pytest.mark.parametrize("case", sorted(GENERAL_GOLDEN_CASES))
def test_each_general_lower_third_matches_its_golden_image(tmp_path, case):
    # Arrange: the overlay text of this case and its approved picture.
    text, golden_path = GENERAL_GOLDEN_CASES[case]

    # Act: draw the overlay as the render does.
    rendered = render_golden(tmp_path / "overlay.png", text)

    # Assert: the same picture, give or take font smoothing.
    golden = Image.open(golden_path)
    assert rendered.size == golden.size, "the overlay is always the whole 1920x1080 frame"
    assert count_differing_pixels(rendered, golden) <= 200, f"{case} must match its golden image"


def test_the_three_golden_images_really_differ():
    # Arrange: the three approved pictures.
    pictures = [Image.open(path) for _, path in GENERAL_GOLDEN_CASES.values()]

    # Act and assert: every pair differs a lot, so a mix-up of files would be caught.
    for first in range(len(pictures)):
        for second in range(first + 1, len(pictures)):
            assert count_differing_pixels(pictures[first], pictures[second]) > 1000, (
                "two different lower thirds must not look alike"
            )


@pytest.mark.parametrize(
    ("second_line", "prova", "expected_small_pill"),
    [
        # A second line typed: it wins, even with a prova chosen.
        ("Organização Baja SAE Brasil", "Enduro", ["ORGANIZAÇÃO BAJA SAE BRASIL"]),
        # No second line: the prova's name, as a car's video starts its small pill.
        (None, "Enduro", ["ENDURO"]),
        # A blank second line counts as none.
        ("   ", "Enduro", ["ENDURO"]),
        # Neither: no small pill at all.
        (None, None, []),
    ],
    ids=["second-line", "prova", "blank-second-line", "nothing"],
)
def test_the_small_pill_is_the_second_line_else_the_prova(second_line, prova, expected_small_pill):
    # Arrange: an interview with this second line and prova.
    text = replace(GENERAL_TEXT, general_second_line=second_line, prova=prova)

    # Act: what the small pill says (its text runs; none when there is no pill).
    runs = runs_of(text, "role")

    # Assert: in capitals, never muted (it is the pill's main text).
    assert [run.text for run in runs] == expected_small_pill, "the small pill's text"
    assert all(not is_muted(run) for run in runs), "the small pill's words are not muted"


def test_a_general_lower_third_has_no_car_chip_and_no_result_clock_or_speed():
    # Arrange: a general text that, by mistake, also carries a car's things.
    text = replace(GENERAL_TEXT, car_number=42, pass_result="66 s", passagem=3)

    # Act: lay the overlay out.
    layout = lay_out_overlay(text, frame_width=1920, frame_height=1080)

    # Assert: one pill only (the title; no second line and no prova here),
    # without the chip's colour anywhere, and no clock, result or speed.
    assert len(pill_rows(layout.still, 100)) == 1, "only the title's pill"
    chip_colour = theme.CHIP_BACKGROUND[:3]
    colours = {colour[:3] for _, colour in layout.still.getcolors(maxcolors=1920 * 1080)}
    assert chip_colour not in colours, "no car chip may be drawn"
    assert (layout.clock, layout.result, layout.speed) == (None, None, None), (
        "a general video never has a clock, a separate result or a speed"
    )


def test_sem_tarja_renders_with_no_overlay_picture(harness, raw_bytes):
    # Arrange: an interview held by this worker, "Sem tarja", no title.
    job = hold_raw(harness, raw_bytes)
    task = process_task(
        job, **{**GENERAL_TASK_FIELDS, "general_title": None, "no_lower_third": True}
    )

    # Act: claim and render it.
    harness.claim_and_run(task)

    # Assert: no overlay input and no overlay filter; cut and sound as usual.
    command = harness.media.command_for("final render")
    assert not any(arg.endswith(".png") for arg in command), "no picture is laid on"
    assert "overlay=" not in " ".join(command), "no overlay step in the filter graph"
    assert command[command.index("-t") + 1] == "7.500", "the cut still applies"
    assert harness.orchestrator.failures == [], "the render must succeed"


def test_a_general_video_with_a_title_is_rendered_with_its_lower_third(harness, raw_bytes):
    # Arrange: an interview held by this worker, with a title.
    job = hold_raw(harness, raw_bytes)

    # Act: claim and render it.
    harness.claim_and_run(process_task(job, **GENERAL_TASK_FIELDS))

    # Assert: the overlay picture is laid on, as for any clip.
    command = harness.media.command_for("final render")
    assert any(arg.endswith(".lower-third.png") for arg in command), "the lower third is laid on"
    assert harness.orchestrator.failures == [], "the render must succeed"


def test_the_report_says_what_was_drawn(harness, raw_bytes):
    # Arrange: an interview held by this worker.
    job = hold_raw(harness, raw_bytes)

    # Act: claim, render and deliver it.
    harness.claim_and_run(process_task(job, **GENERAL_TASK_FIELDS))

    # Assert: the render-inputs report carries the general fields and no car.
    [(job_id, report)] = harness.orchestrator.render_inputs
    assert job_id == job.job_id, "the report is about this job"
    assert (report.general_video, report.general_title) == (True, GENERAL_TITLE), (
        "the report must say it drew the title"
    )
    assert report.general_second_line == "Organização Baja SAE Brasil", "and the second line"
    assert (report.car_number, report.passagem) == (None, None), "and no car or passagem"


def test_a_changed_title_is_rendered_again_not_reused(harness, raw_bytes):
    # Arrange: an interview rendered once (its lease then lost before delivery
    # in real life; here simply offered again).
    job = hold_raw(harness, raw_bytes)
    harness.claim_and_run(process_task(job, **GENERAL_TASK_FIELDS))
    renders_before = [what for what, _ in harness.media.commands].count("final render")

    # Act: the same job offered with the title's typo fixed.
    fixed = {**GENERAL_TASK_FIELDS, "general_title": "Entrevista · Diretora de prova"}
    harness.claim_and_run(process_task(job, **fixed))

    # Assert: rendered again, since the clip kept on disk shows the old title.
    renders_after = [what for what, _ in harness.media.commands].count("final render")
    assert renders_after == renders_before + 1, "a new title needs a new render"
