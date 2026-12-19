"""Where the clock of an abandoned run stops: count_at_mark (LIVESTACK-91).

What this module is for: a run that was not completed has no official
time, so its clock cannot stop on one. It stops at the reviewer's abort
mark instead: shared.pass_clock.count_at_mark gives the count the clock
shows there, which the orchestrator sends as the clock's stop
(RenderClock.official_units). From that same moment the abort text takes
the clock's place in the clip.

The count is rounded *down*, like a running clock: the clock frozen on it
shows, frame for frame, exactly what it would have shown running until
the mark, so nobody can see where the stop "really" is.

What these tests prove: the count for ordinary marks, at whole and
fractional seconds and every number of decimals; a mark before the
largada counts 0; a mark exactly on a unit's edge; and that the frozen
clock shows the running clock's text at every frame up to the mark.

What they do not cover: how the clock and the text are drawn
(tests/worker/test_aborted_run_overlay.py).
"""

import pytest

from shared.pass_clock import clock_text_at, count_at_mark

# Each row: the abort mark, the largada, the decimals, the count, and why the row exists.
COUNT_CASES = [
    # The tests' example: 4.25 − 1.5 = 2.75 s with one decimal: "2,7" (rounded down).
    pytest.param(4.25, 1.5, 1, 27, id="the-tests-example"),
    # Whole seconds: 66.9 s after the largada shows "66".
    pytest.param(78.9, 12.0, 0, 66, id="whole-seconds-rounded-down"),
    # Hundredths, as Aceleração's clock: 4.354 s → "4,35".
    pytest.param(5.354, 1.0, 2, 435, id="hundredths"),
    # Thousandths: every digit counts.
    pytest.param(2.0015, 1.0, 3, 1001, id="thousandths"),
    # Exactly on a unit's edge: 2.7 s after the largada is "2,7", not "2,6".
    pytest.param(4.2, 1.5, 1, 27, id="exactly-on-a-unit"),
    # The car broke down before the largada was marked (a slip): nothing counted yet.
    pytest.param(1.0, 1.5, 1, 0, id="before-the-largada"),
    # On the largada itself: "0,0".
    pytest.param(1.5, 1.5, 1, 0, id="on-the-largada"),
]


@pytest.mark.parametrize(("mark_s", "largada_s", "decimals", "units"), COUNT_CASES)
def test_the_count_at_the_abort_mark(mark_s, largada_s, decimals, units):
    # Arrange: the marks in the row above.

    # Act: where the clock stops.
    counted = count_at_mark(mark_s, largada_s, decimals)

    # Assert: the count a running clock shows at the mark.
    assert counted == units, f"the clock must stop on {units} units"


def test_the_stopped_clock_shows_what_the_running_one_would_up_to_the_mark():
    # Arrange: the largada at 1.5 s, the abort at 4.25 s, one decimal; the
    # stop is the count there. A clock that never stops is one whose stop
    # is far away.
    largada_s, mark_s, decimals = 1.5, 4.25, 1
    stop = count_at_mark(mark_s, largada_s, decimals)
    never_stops = 10**9

    # Act: what each clock shows at every frame (30 fps) from the largada to the mark.
    frames = [largada_s + n / 30 for n in range(int((mark_s - largada_s) * 30))]
    differences = [
        time
        for time in frames
        if clock_text_at(time, largada_s, stop, decimals)
        != clock_text_at(time, largada_s, never_stops, decimals)
    ]

    # Assert: no frame differs, so the stop is invisible before the text comes in.
    assert differences == [], "the stopped clock must look exactly like the running one"
