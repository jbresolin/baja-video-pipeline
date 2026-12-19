"""The overlay's golden images: the fixed job they show, and how to compare and refresh them.

    uv run python tests/worker/overlay_golden.py     # rewrite the golden PNGs

Only run that after a deliberate change of the look, then open the PNG,
check it by eye (docs/img/overlay-side-by-side.png shows it next to
BajaOvrLay's own screenshot) and commit it.
"""

from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageChops

from shared.layout_engine.arrange import Arrangement
from shared.layout_engine.engine import draw_overlay
from shared.layout_engine.still import compose_frame
from shared.models import RenderAbort, RenderClock, RenderSpeed
from shared.pass_clock import count_at_mark, freeze_elapsed_microseconds, microseconds
from worker.overlay_data import OverlayText
from worker.overlay_look import arrange_clip_overlay

GOLDEN_PATH = Path(__file__).parent / "golden" / "overlay-car1-1080p.png"
# Exactly what the orchestrator sends for car 1 of the fake results API
# (BAJA UFMG: short name "Baja UFMG", school_short "UFMG"), Enduro pass 3.
# tests/orchestrator/test_results_sync.py checks that the render task really
# produces this text, so the golden image is the synced data, end to end.
GOLDEN_TEXT = OverlayText(
    prova="Enduro",
    car_number=1,
    team_name="Baja UFMG",
    passagem=3,
    show_pass=True,
    school_short="UFMG",
)
# A channel differing by more than this counts the pixel as different.
CHANNEL_TOLERANCE = 32

# Car 2 under the four name choices of the Settings page (LIVESTACK-42):
# team full/short × school full/sigla. Keys are the
# (clip_team_name_style, clip_school_name_style) values. Car 2 of the fake
# results API, because all four of its names differ even in capitals (car
# 1's "Baja UFMG" and "BAJA UFMG" look the same on the overlay):
# "Equipe FEI Baja" / "FEI", "Fundação Educacional Inaciana - FEI" / "FEI".
# tests/orchestrator/test_clip_names.py checks that each setting really
# produces this text.
CAR_2_TEXT = OverlayText(prova="Enduro", car_number=2, team_name=None, passagem=3, show_pass=True)
CAR_2_TEAM = {"full": "Equipe FEI Baja", "short": "FEI"}
CAR_2_SCHOOL = {"full": "Fundação Educacional Inaciana - FEI", "short": "FEI"}
SCHOOL_STYLE_IN_FILE_NAME = {"full": "full", "short": "sigla"}
GOLDEN_CASES: dict[tuple[str, str], tuple[OverlayText, Path]] = {
    (team_style, school_style): (
        replace(
            CAR_2_TEXT,
            team_name=CAR_2_TEAM[team_style],
            school_short=CAR_2_SCHOOL[school_style],
        ),
        GOLDEN_PATH.with_name(
            f"overlay-car2-team-{team_style}"
            f"-school-{SCHOOL_STYLE_IN_FILE_NAME[school_style]}-1080p.png"
        ),
    )
    for team_style in ("full", "short")
    for school_style in ("full", "short")
}


# The result pill (LIVESTACK-47): five full overlays (name + role +
# result) at 1920x1080, prova "Manobrabilidade" (the fifth: Tração). The
# first three result lines are what the orchestrator builds from the real
# results data in tests/fixtures/results_api/26BR_MAN*.json (the
# orchestrator's tests check it produces exactly these strings), so the
# golden images show real data.
RESULT_CLEAN = "59 s"  # car 26, passagem 1: no penalties
RESULT_CONES = "66 s · 4 cones → 86 s"  # car 26, passagem 2
RESULT_CONES_GATES = "58 s · 8 cones, 2 saídas de pista → 118 s"  # car 2, passagem 1
# Not from the data: a line too wide for the pill at full size, so it is
# drawn a step smaller (95 %) but still whole. Cutting with an ellipsis,
# past 75 %, is checked on a longer line (test_overlay_result.py).
RESULT_LONG = (
    "109 s · 17 cones, 2 saídas de pista, 2 toques na barreira de pneus, "
    "2 queimas de largada, 3 advertências do fiscal → 204 s"
)
# A Tração distance (LIVESTACK-78): the unit "m" as typed, lowercase. The
# team, school and distance are invented.
RESULT_TRACAO = "11,32 m"
CAR_26_TEXT = OverlayText(
    prova="Manobrabilidade",
    car_number=26,
    team_name="Saci Baja",
    passagem=1,
    show_pass=True,
    school_short="UNIFEI",
)
RESULT_GOLDEN_CASES: dict[str, tuple[OverlayText, Path]] = {
    "clean": (
        replace(CAR_26_TEXT, pass_result=RESULT_CLEAN),
        GOLDEN_PATH.with_name("overlay-result-clean-1080p.png"),
    ),
    "cones": (
        replace(CAR_26_TEXT, passagem=2, pass_result=RESULT_CONES),
        GOLDEN_PATH.with_name("overlay-result-cones-1080p.png"),
    ),
    "cones-gates": (
        replace(
            CAR_26_TEXT,
            car_number=2,
            team_name="FEI",
            school_short="FEI",
            pass_result=RESULT_CONES_GATES,
        ),
        GOLDEN_PATH.with_name("overlay-result-cones-gates-1080p.png"),
    ),
    "long": (
        replace(
            CAR_26_TEXT,
            car_number=47,
            team_name="Equipe Exemplo",
            school_short="UFX",
            pass_result=RESULT_LONG,
        ),
        GOLDEN_PATH.with_name("overlay-result-long-1080p.png"),
    ),
    "tracao": (
        replace(
            CAR_26_TEXT,
            prova="Tração",
            car_number=31,
            team_name="Baja Vale Verde",
            school_short="UFVV",
            pass_result=RESULT_TRACAO,
        ),
        GOLDEN_PATH.with_name("overlay-result-tracao-1080p.png"),
    ),
}


# The running clock (LIVESTACK-48): the overlay as a frame of the clip
# shows it, the clock drawn with Pillow (shared.layout_engine.still;
# the render writes the same text with ffmpeg's drawtext, in the same font,
# colour and place). Car 26's second
# Manobrabilidade run
# ("66 s · 4 cones → 86 s"), official time 66 s with one decimal: at the
# largada (0,0, the tens place blank), mid-run (33,4) and frozen (66,0;
# every frame after the freeze is this same picture). "alone": the result
# toggle off, so the clock takes the result pill's place at the left edge.
CLOCK_66 = RenderClock(largada_s=12.345, official_units=660, decimals=1, unit="s")
CLOCK_TEXT = replace(CAR_26_TEXT, passagem=2, pass_result=RESULT_CONES, clock=CLOCK_66)
CLOCK_GOLDEN_CASES: dict[str, tuple[OverlayText, int, Path]] = {
    "start": (CLOCK_TEXT, 0, GOLDEN_PATH.with_name("overlay-clock-start-1080p.png")),
    "mid": (CLOCK_TEXT, 334, GOLDEN_PATH.with_name("overlay-clock-mid-1080p.png")),
    "frozen": (CLOCK_TEXT, 660, GOLDEN_PATH.with_name("overlay-clock-frozen-1080p.png")),
    "alone": (
        replace(CLOCK_TEXT, pass_result=None),
        334,
        GOLDEN_PATH.with_name("overlay-clock-alone-1080p.png"),
    ),
}


# The top speed under the clock (LIVESTACK-67, "Aceleração e Velocidade").
# The numbers are car 1's first run in the real 2026 snapshots the AVF
# fixtures come from (tests/fixtures/results_api/26BR_ACE.display.json and
# 26BR_VEL.display.json): 4.354 s → "4,35" with 2 decimals (rounded down,
# as the clock does), 37.18 km/h → "37,2" with 1 decimal (half up). The
# team and school are invented. "running": the clock mid-run, before the
# speed mark, so no speed yet; "frozen-with-speed": the clock stopped on
# 4,35 and the speed under it; "speed-missing": the same moment for a run
# with no official speed (or no speed mark), so the clock is alone.
AVF_CLOCK = RenderClock(largada_s=1.0, official_units=435, decimals=2, unit="s")
AVF_SPEED = RenderSpeed(speed_mark_s=6.0, text="37,2", unit="km/h")
AVF_TEXT = OverlayText(
    prova="Aceleração e Velocidade",
    car_number=1,
    team_name="Baja Serra Azul",
    passagem=1,
    show_pass=True,
    school_short="UFSA",
    clock=AVF_CLOCK,
    speed=AVF_SPEED,
)
SPEED_GOLDEN_CASES: dict[str, tuple[OverlayText, int, bool, Path]] = {
    "running": (AVF_TEXT, 217, False, GOLDEN_PATH.with_name("overlay-speed-running-1080p.png")),
    "frozen-with-speed": (
        AVF_TEXT,
        435,
        True,
        GOLDEN_PATH.with_name("overlay-speed-frozen-with-speed-1080p.png"),
    ),
    "speed-missing": (
        replace(AVF_TEXT, speed=None),
        435,
        False,
        GOLDEN_PATH.with_name("overlay-speed-missing-1080p.png"),
    ),
}


# General videos (LIVESTACK-74, "Vídeo geral"): no car, so no car chip. The
# title goes where the team goes; the small pill holds the second line,
# else the prova, else nothing. The titles are invented, like an event
# day's: an interview and the start of the Enduro.
GENERAL_TITLE = "Entrevista · Diretor de prova"
GENERAL_TEXT = OverlayText(
    prova=None,
    car_number=None,
    team_name=None,
    passagem=None,
    show_pass=True,
    general_video=True,
    general_title=GENERAL_TITLE,
)
GENERAL_GOLDEN_CASES: dict[str, tuple[OverlayText, Path]] = {
    "title-and-second-line": (
        replace(GENERAL_TEXT, general_second_line="Organização Baja SAE Brasil"),
        GOLDEN_PATH.with_name("overlay-general-title-second-line-1080p.png"),
    ),
    "title-and-prova": (
        replace(GENERAL_TEXT, general_title="Largada do Enduro", prova="Enduro"),
        GOLDEN_PATH.with_name("overlay-general-title-prova-1080p.png"),
    ),
    "title-alone": (
        GENERAL_TEXT,
        GOLDEN_PATH.with_name("overlay-general-title-alone-1080p.png"),
    ),
}


# A run that was not completed (LIVESTACK-91): from the abort mark on, the
# prova's text takes the clock's place (Manobrabilidade, car 26, its clock
# stopped at the mark), or, in a clip without a clock, the result line's
# place (Suspensão 1, car 14). The frames are at the abort mark itself.
# The text is as an admin might type it in lowercase: Bebas Neue draws
# capitals anyway, and the text is never re-cased on the way.
ABORT_MARK_S = 40.0
ABORT_CLOCK = RenderClock(
    largada_s=12.345,
    official_units=count_at_mark(ABORT_MARK_S, 12.345, 1),
    decimals=1,
    unit="s",
)
ABORT_GOLDEN_CASES: dict[str, tuple[OverlayText, Path]] = {
    "in-clock-place": (
        replace(
            CAR_26_TEXT,
            passagem=2,
            clock=ABORT_CLOCK,
            abort=RenderAbort(mark_s=ABORT_MARK_S, text="NÃO CONCLUIU"),
        ),
        GOLDEN_PATH.with_name("overlay-abort-clock-place-1080p.png"),
    ),
    "in-result-place": (
        replace(
            CAR_26_TEXT,
            prova="Suspensão 1",
            car_number=14,
            team_name="Baja Rio Claro",
            school_short="UFRC",
            passagem=1,
            abort=RenderAbort(mark_s=ABORT_MARK_S, text="Não concluiu"),
        ),
        GOLDEN_PATH.with_name("overlay-abort-result-place-1080p.png"),
    ),
}


def render_abort_frame(text: OverlayText) -> Image.Image:
    """The frame at the abort mark: the abort text has just taken its place."""
    return frame_at(text, microseconds(text.abort.mark_s))


# The golden frames are of a clip cut from the raw's start to well after
# anything in them happens: the largadas are at 1.0 and 12.345 s, the
# longest run 66 s.
GOLDEN_CUT_IN_S = 0.0
GOLDEN_CUT_OUT_S = 600.0


def arrange_golden(
    text: OverlayText, frame_width: int = 1920, frame_height: int = 1080
) -> Arrangement:
    """The overlay of `text` arranged by the layout engine, in the worker's vendored look."""
    return arrange_clip_overlay(
        text,
        cut_in_s=GOLDEN_CUT_IN_S,
        cut_out_s=GOLDEN_CUT_OUT_S,
        frame_width=frame_width,
        frame_height=frame_height,
    )


def frame_at(text: OverlayText, source_us: int, frame_width: int = 1920, frame_height: int = 1080):
    """The overlay as the frame at `source_us` (microseconds of the raw) shows it.

    Drawn with Pillow alone (shared.layout_engine.still): every layer that
    is on at that moment, and the clock's digits where ffmpeg writes them.
    """
    arrangement = arrange_golden(text, frame_width, frame_height)
    layers = draw_overlay(arrangement)
    return compose_frame(layers, arrangement.clip, (frame_width, frame_height), source_us)


def moment_the_clock_shows(clock: RenderClock, units: int) -> int:
    """The first moment (microseconds of the raw) at which the clock shows `units`."""
    return microseconds(clock.largada_s) + freeze_elapsed_microseconds(units, clock.decimals)


def render_speed_frame(text: OverlayText, units: int, speed_shown: bool) -> Image.Image:
    """A clip frame with the clock at `units` and, when `speed_shown`, the speed under it.

    The frame is the one at the moment the clock first shows `units`; to
    show the speed, a frame at or after the speed mark (the clock must
    already be stopped on `units` by then, as it is in the golden cases).
    """
    source_us = moment_the_clock_shows(text.clock, units)
    if speed_shown:
        source_us = max(source_us, microseconds(text.speed.speed_mark_s))
    return frame_at(text, source_us)


def render_clock_frame(text: OverlayText, units: int) -> Image.Image:
    """The overlay with the clock at `units`, as one transparent 1920x1080 frame.

    The result pill is in it only once the clock shows the official time:
    with a clock, the result appears when it stops (LIVESTACK-53).
    """
    return frame_at(text, moment_the_clock_shows(text.clock, units))


def golden_case_id(choice: tuple[str, str]) -> str:
    """A readable test id for a GOLDEN_CASES key, e.g. "team-full-school-short"."""
    team_style, school_style = choice
    return f"team-{team_style}-school-{school_style}"


def render_golden(destination: Path, text: OverlayText = GOLDEN_TEXT) -> Image.Image:
    """The overlay of a clip without a clock, saved as a PNG and read back."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame_at(text, microseconds(GOLDEN_CUT_IN_S)).save(destination, format="PNG")
    return Image.open(destination).convert("RGBA")


def count_differing_pixels(first: Image.Image, second: Image.Image) -> int:
    """Pixels where any channel (alpha included) differs by more than the tolerance."""
    difference = ImageChops.difference(first.convert("RGBA"), second.convert("RGBA"))
    worst_channel = difference.split()
    combined = worst_channel[0]
    for channel in worst_channel[1:]:
        combined = ImageChops.lighter(combined, channel)
    histogram = combined.histogram()
    return sum(histogram[CHANNEL_TOLERANCE + 1 :])


if __name__ == "__main__":
    GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    render_golden(GOLDEN_PATH)
    print(f"wrote {GOLDEN_PATH}")
    still_cases = [
        *GOLDEN_CASES.values(),
        *RESULT_GOLDEN_CASES.values(),
        *GENERAL_GOLDEN_CASES.values(),
    ]
    for text, path in still_cases:
        render_golden(path, text)
        print(f"wrote {path}")
    for text, units, path in CLOCK_GOLDEN_CASES.values():
        render_clock_frame(text, units).save(path, format="PNG")
        print(f"wrote {path}")
    for text, units, speed_shown, path in SPEED_GOLDEN_CASES.values():
        render_speed_frame(text, units, speed_shown).save(path, format="PNG")
        print(f"wrote {path}")
    for text, path in ABORT_GOLDEN_CASES.values():
        render_abort_frame(text).save(path, format="PNG")
        print(f"wrote {path}")
    # A vertical video framed into the clip (LIVESTACK-53): needs ffmpeg.
    # Run as a script, so the repository root is put on the import path.
    import sys
    import tempfile

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tests.worker.framing_golden import FRAMING_GOLDEN_CASES, render_framing_frame

    with tempfile.TemporaryDirectory() as scratch:
        for framing, path in FRAMING_GOLDEN_CASES.values():
            render_framing_frame(Path(scratch), framing, CLOCK_TEXT).save(path, format="PNG")
            print(f"wrote {path}")
