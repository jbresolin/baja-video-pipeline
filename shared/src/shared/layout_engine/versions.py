"""Engine versions: which layouts this code can draw.

A layout declares the engine version it needs (``"engine": 1``). The
engine's version goes up whenever a layout could ask for something an
older engine does not know: a new element, field, transform or per-frame
element. This code draws every version in SUPPORTED_ENGINE_VERSIONS; a
layout needing another one is refused (EngineVersionError) rather than
drawn wrongly.

A worker declares the versions it runs as render features, one per
version ("layout_engine_1"; worker.render_features), so the orchestrator
gives a layout only to a PC that can draw it.
"""

from shared.layout_engine.errors import EngineVersionError

ENGINE_VERSION = 1
SUPPORTED_ENGINE_VERSIONS = (1,)


def check_engine_version(needed: int) -> None:
    """Refuse a layout that needs an engine version this code does not run."""
    if needed not in SUPPORTED_ENGINE_VERSIONS:
        running = ", ".join(str(version) for version in SUPPORTED_ENGINE_VERSIONS)
        raise EngineVersionError(
            f"the layout needs engine version {needed}; this engine runs: {running}"
        )
