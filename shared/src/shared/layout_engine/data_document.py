"""The data document (Z): what a clip's overlay says, as structured data.

A layout decides how things look; this document only says what there is
to show. It is built by whoever asks for a render (the worker, from the
process task, in worker.overlay_data; the orchestrator later) and bound
into the layout by path: "team.name", "result.parts", "marks.largada".

The document is versioned (DATA_VERSION). New fields are additive: a
field this code does not know is ignored, so an older engine still reads
a newer document.

Times (``marks``) are seconds of the source video, like the cuts; the
engine turns them into the clip's own time with the whole-microsecond
rule of shared.pass_clock. The marks have names and the engine assumes
none of them: ``largada``, ``speed``, ``result`` and ``abort`` are
today's, and any other name works as soon as a layout refers to it.

known_field() answers "is this a real field?" for the layout validation,
so a binding to "team.nmae" is refused when the layout is read.
"""

import types
from typing import Literal, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict

from shared.layout_engine.data_fields import ITEM

DATA_VERSION = 1
MARKS = "marks"


class DataModel(BaseModel):
    """Base of the data models: unknown fields are ignored (new fields are additive)."""

    model_config = ConfigDict(extra="ignore")


class EventData(DataModel):
    name: str | None = None
    # An image asset ("sha256:…"), shown only when present.
    logo: str | None = None


class VideoData(DataModel):
    # A general video (an interview, the start of a race): no car, no passagem.
    general: bool = False
    title: str | None = None
    second_line: str | None = None
    # False = "Sem tarja": the reviewer asked for no lower third at all.
    lower_third: bool = True


class TeamData(DataModel):
    number: int | None = None
    name: str | None = None
    school_short: str | None = None
    # An image asset ("sha256:…"), shown only when present.
    logo: str | None = None


class ProvaData(DataModel):
    code: str | None = None
    name: str | None = None


class PassagemData(DataModel):
    number: int | None = None
    # Whether the prova numbers its passagens on the overlay.
    show: bool = False


class ResultPart(DataModel):
    """One piece of the result line, in reading order.

    ``value``: a number with its unit ("66" + "s"); ``text``: words
    ("4 cones"); ``separator``: the "·" between parts; ``arrow``: the "→"
    before the corrected value.
    """

    kind: Literal["value", "text", "separator", "arrow"]
    number: str | None = None
    unit: str | None = None
    text: str | None = None


class ResultData(DataModel):
    # The whole line as one text, for a layout that does not style its parts.
    text: str | None = None
    parts: list[ResultPart] = []


class ClockData(DataModel):
    # Where the clock stops, in units of its last decimal: 660 = "66,0".
    official_units: int
    decimals: int
    unit: str | None = None


class SpeedData(DataModel):
    # The speed as written ("37,2") and its unit ("km/h").
    text: str
    unit: str | None = None


class AbortData(DataModel):
    """A run that was not completed (LIVESTACK-91): the text that replaces its outcome."""

    # As configured, upper or lower case kept ("NÃO CONCLUIU").
    text: str
    # Where it goes: "clock" (the clip has a clock, which stops at the
    # abort mark) or "result_line" (no clock: the result line's place).
    place: Literal["clock", "result_line"]


class OverlayData(DataModel):
    """The whole data document of one clip."""

    version: int = DATA_VERSION
    event: EventData | None = None
    video: VideoData = VideoData()
    team: TeamData | None = None
    prova: ProvaData | None = None
    passagem: PassagemData | None = None
    result: ResultData | None = None
    clock: ClockData | None = None
    speed: SpeedData | None = None
    abort: AbortData | None = None
    # Named moments, in seconds of the source video.
    marks: dict[str, float] = {}


def _model_inside(annotation: object) -> type[BaseModel] | None:
    """The data model an annotation holds: `TeamData | None` and `list[ResultPart]` both do."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    if get_origin(annotation) in (Union, types.UnionType, list):
        for inner in get_args(annotation):
            found = _model_inside(inner)
            if found is not None:
                return found
    return None


def known_field(path: str, item_model: type[BaseModel] | None = None) -> bool:
    """Whether `path` names a field of the data document.

    "marks.<any name>" is always known. "item.<field>" is checked against
    `item_model`, the kind of entry of the list being repeated.
    """
    keys = path.split(".")
    if keys[0] == MARKS:
        return len(keys) == 2
    model: type[BaseModel] | None = OverlayData
    if keys[0] == ITEM:
        model, keys = item_model, keys[1:]
    for position, key in enumerate(keys):
        if model is None or key not in model.model_fields:
            return False
        is_last = position == len(keys) - 1
        model = None if is_last else _model_inside(model.model_fields[key].annotation)
        if not is_last and model is None:
            return False
    return True


def list_item_model(path: str) -> type[BaseModel] | None:
    """The model of the entries of the list at `path` ("result.parts" → ResultPart)."""
    model: type[BaseModel] | None = OverlayData
    annotation: object = None
    for key in path.split("."):
        if model is None or key not in model.model_fields:
            return None
        annotation = model.model_fields[key].annotation
        model = _model_inside(annotation)
    return model if get_origin(annotation) is list else None
