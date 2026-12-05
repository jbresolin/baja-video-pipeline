"""The worker declares the layout engine versions it runs (LIVESTACK-80).

Background for a beginner: a worker tells the orchestrator what it can
render as a list of "render features" (plain names), at enrollment and in
every heartbeat. A layout says which engine version it needs; so that a
layout is only ever given to a PC that can draw it, each engine version
a worker runs is one feature: "layout_engine_1".

What these tests prove: the worker's list has exactly one feature per
engine version its code draws, under the name the shared enum has for
it, next to everything it declared before.

What they do not cover: the orchestrator requiring the feature. Nothing
requires it yet (layouts come from the VPS with LIVESTACK-81).
"""

from shared.layout_engine.versions import SUPPORTED_ENGINE_VERSIONS
from shared.models import RenderFeature
from worker.enrollment import detect_capabilities
from worker.render_features import DECLARED_RENDER_FEATURES, ENGINE_RENDER_FEATURES


def test_each_engine_version_this_worker_runs_is_a_declared_feature():
    # Arrange: the engine versions this code draws (today: 1).
    versions = SUPPORTED_ENGINE_VERSIONS

    # Act: the names the worker declares for them.
    names = ENGINE_RENDER_FEATURES

    # Assert: one per version, the first under the enum's name.
    assert names == [f"layout_engine_{version}" for version in versions]
    assert RenderFeature.LAYOUT_ENGINE_1.value in names, "the name the contract documents"
    assert all(name in DECLARED_RENDER_FEATURES for name in names), "and it is declared"


def test_enrollment_declares_the_engine_next_to_the_older_features():
    # Arrange and act: what a worker says it can do when it enrolls.
    capabilities = detect_capabilities("/no/such/ffmpeg")

    # Assert: the engine, and still what 0.11.1 declared.
    assert "layout_engine_1" in capabilities.render_features, "the engine version"
    for older in ("framing", "pass_result", "clock", "speed", "result_from_time"):
        assert older in capabilities.render_features, f"{older} is still declared"
