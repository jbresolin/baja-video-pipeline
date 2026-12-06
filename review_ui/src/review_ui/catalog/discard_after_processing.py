"""Catalog: discarding a video that was already processed (LIVESTACK-90).

The notice before the discard (asked by the page script, so nothing on the
page moves), what the job page says about the clip leaving the studio, and
the two lines of the job's history.
"""

TEXT: dict[str, str] = {
    # --- The notice (js/review_form.js): asked instead of the usual
    # "Descartar este vídeo?" when a clip is, or may be, in the studio. ---
    "script.confirm_discard_delivered": (
        "Este clipe já foi entregue ao estúdio.\n\n"
        "Se você descartar o vídeo, o clipe sai da lista (latest.m3u) e da pasta do estúdio. "
        "Se o playout já carregou ou já exibiu o clipe, isso não tem como desfazer.\n\n"
        "Descartar mesmo assim? Dá para restaurar em “Descartados”: o clipe é renderizado e "
        "entregue de novo."
    ),
    # --- After the discard (routes_api.py) ---
    "action_done.discard_withdrawing": (
        "Descartado. O clipe vai ser retirado do estúdio; esta página mostra quando isso "
        "acontecer. “Restaurar” desfaz o descarte."
    ),
    # --- Status strip of a discarded job (delivery_view.py) ---
    # Followed by the time, like "Entregue ao estúdio (…) às 14:02."
    "withdrawal.withdrawn_at": "Clipe retirado do estúdio (da lista e da pasta) às",
    "withdrawal.pending": (
        "Aguardando o estúdio retirar o clipe da lista e da pasta. Acontece sozinho, em "
        "segundos, com o PC do estúdio ligado; um clipe que está no ar sai da lista na hora "
        "e da pasta quando for liberado."
    ),
    "withdrawal.studio_needs_update": (
        "O PC do estúdio precisa ser atualizado para retirar o clipe (instalador 0.12.0 ou "
        "mais novo). Até lá o arquivo continua na pasta e na lista do estúdio."
    ),
    # What "Restaurar" does for a video discarded after processing.
    "explain.discard_grace_rerender": (
        "O original fica guardado até {until}; até lá “Restaurar” volta o vídeo para pronto, "
        "e o clipe é renderizado e entregue de novo."
    ),
    # --- The job's history (event_log_view.py) ---
    "event.clip_withdrawn": "clipe retirado do estúdio",
    "event.clip_withdrawal_requested": (
        "clipe chegou ao estúdio depois do descarte; retirada pedida"
    ),
}
