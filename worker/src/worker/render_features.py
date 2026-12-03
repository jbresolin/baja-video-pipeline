"""The render features this worker version can do (LIVESTACK-50).

Declared at enrollment (WorkerCapabilities.render_features) and in every
heartbeat, so the orchestrator offers this worker only renders it can
make (docs/api.md §5 "Render features"). A worker version that learns
something new adds it here; the orchestrator's side is
orchestrator/domain/render_features.py.
"""

from shared.models import RenderFeature

DECLARED_RENDER_FEATURES = [
    # Installer 0.4.0, LIVESTACK-50: "Girar" and fitting any picture into
    # 1920×1080 (shared.framing), and "Sem áudio".
    RenderFeature.FRAMING.value,
    RenderFeature.NO_AUDIO.value,
    # Installer 0.5.0, LIVESTACK-47: the passagem's official result as a
    # third pill under the lower third (worker.overlay_result).
    RenderFeature.PASS_RESULT.value,
    # Installer 0.6.0, LIVESTACK-48: the running clock, from the largada to
    # the official time (worker.overlay_clock, shared.ffmpeg_clock).
    RenderFeature.CLOCK.value,
    # Installer 0.7.0, LIVESTACK-53: the clock top right, bigger, with its
    # unit, and the result pill from the clock's freeze on.
    RenderFeature.CLOCK_TOP_RIGHT.value,
    # Installer 0.7.0, LIVESTACK-52: abilities rather than render options,
    # declared the same way. A 480p preview of every clip after its delivery
    # (worker.tasks.clip_preview), and uploading a clip for "Baixar clipe"
    # (worker.tasks.upload_clip; the studio too).
    RenderFeature.CLIP_PREVIEW.value,
    RenderFeature.UPLOAD_CLIP.value,
    # Installer 0.8.0, LIVESTACK-67: the top speed under the clock, from the
    # speed-trap mark to the end of the clip (worker.overlay_speed).
    RenderFeature.SPEED.value,
    # Installer 0.9.0, LIVESTACK-74: general videos, with no car and no
    # passagem: the title's lower third, or none ("Sem tarja").
    RenderFeature.GENERAL_VIDEO.value,
    # Installer 0.10.0, LIVESTACK-75: the result line from a moment of the
    # clip (the "Resultado" mark, or the last N seconds), its pill laid on
    # from there (worker.overlay_result, shared.ffmpeg_timed_result).
    RenderFeature.RESULT_FROM_TIME.value,
]
