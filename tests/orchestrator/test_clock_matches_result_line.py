"""The frozen clock and the result line under it show the same number.

What this module is for: on a clip with a stopwatch, the official time is
on screen twice: the clock (top right) stops on it, and the result line
(lower third) states it. Each is rounded to the decimals the prova's
config asks for. On 2026-12-05 a Manobrabilidade clip showed "31,7 s" on
the clock over "31,8 s" in the result line for an official 31.79 s: the
clock rounded down, the result line rounded half up.

What these tests prove: for official times on both sides of every half,
the text the clock stops on (shared.pass_clock) is exactly the result
line's number (orchestrator pass_text), with one decimal and with two.

Not covered: the running clock, which still counts rounded down
(tests/shared/test_pass_clock_rule.py).
"""

from decimal import Decimal

import pytest

from orchestrator.domain.pass_text import format_number
from shared.pass_clock import clock_text, official_units

# Official times as the results API gives them; each row says why it is here.
OFFICIAL_TIMES = [
    # The clip that showed the bug.
    "31.79",
    # Just below, exactly on, and just above a half at one decimal.
    "31.74",
    "31.75",
    "31.76",
    # Rounding up carries into the seconds, and into the tens.
    "59.95",
    "9.96",
    # Just past a whole second: stays down.
    "60.04",
    # A very short time, and a whole number.
    "0.05",
    "66",
    # Three decimals from the API (the acceleration table).
    "4.354",
    "4.355",
]


@pytest.mark.parametrize("official", OFFICIAL_TIMES)
@pytest.mark.parametrize("decimals", [1, 2])
def test_the_clock_stops_on_the_result_lines_number(official, decimals):
    # Arrange: an official time, shown with the prova's decimals.
    official_time = Decimal(official)

    # Act: the text the clock stops on, and the number in the result line.
    frozen_clock = clock_text(official_units(official_time, decimals), decimals)
    result_line = format_number(official_time, decimals)

    # Assert: one number on the screen, not two.
    assert frozen_clock == result_line, (
        f"official {official} s with {decimals} decimal(s): the clock stops on "
        f"{frozen_clock} but the result line says {result_line}"
    )
