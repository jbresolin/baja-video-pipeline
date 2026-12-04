"""Catalog: the player in fullscreen with the overlay preview (LIVESTACK-76)."""

TEXT: dict[str, str] = {
    # --- The button in the page's control bar (templates/job.html, js/player_fullscreen.js) ---
    "script.player.fullscreen": "Tela cheia, com o overlay (f)",
    "script.player.exit_fullscreen": "Sair da tela cheia (f ou Esc)",
    # The browser would not swap the video's own fullscreen for the player's.
    "script.player.fullscreen_refused": (
        "A tela cheia do próprio vídeo não mostra o overlay. "
        "Use o botão ⛶ embaixo do vídeo ou a tecla f."
    ),
    # --- The shortcuts box ---
    "shortcuts.fullscreen": "tela cheia com o overlay (Esc sai)",
}
