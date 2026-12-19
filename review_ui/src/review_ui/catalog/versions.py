"""Catalog: versions held for review, published, dropped and rolled back (LIVESTACK-92).

The toggle on the review form, the "Versão em revisão" box with its player
and buttons, the "Versões do clipe" list with "Voltar para a versão
anterior", the questions the page script asks first (the browser's own
confirm box, drawn over the page, so nothing on the page moves), the
status strip's lines, the queue's filter and badge, and the job's history.
"""

TEXT: dict[str, str] = {
    # --- The review form (templates/job.html), next to "Pronto" ---
    "versions.hold_toggle": "Marcar para revisão antes de publicar",
    "versions.hold_toggle.title": (
        "O vídeo é renderizado normalmente, mas o clipe não vai para o estúdio: fica guardado "
        "esperando alguém assistir e clicar em “Publicar”. Vale para esta e para as próximas "
        "renderizações deste vídeo, até ser desmarcado."
    ),
    # --- The held version's box (templates/_versions.html) ---
    "versions.held.title": "Versão {version} aguardando revisão para publicar",
    "versions.held.hint": (
        "Este clipe foi renderizado e está guardado no servidor; o estúdio ainda não recebeu. "
        "Assista e escolha: “Publicar” manda para o estúdio como qualquer clipe; “Descartar "
        "esta versão” joga esta renderização fora."
    ),
    "versions.held.hint_previous": (
        "No estúdio continua a versão {previous}, sem mudança, até você publicar esta."
    ),
    "versions.held.no_player": (
        "O servidor não tem mais a cópia para assistir aqui. “Publicar” ainda funciona se o "
        "arquivo do master tiver a versão; senão, a página avisa."
    ),
    "versions.publish": "Publicar",
    "versions.publish.title": "Manda esta versão para o estúdio, como um clipe normal.",
    "versions.drop": "Descartar esta versão",
    "versions.drop.title": (
        "Joga fora só esta renderização. O vídeo volta para a versão anterior (que continua "
        "no ar, sem mudança) ou, quando esta é a primeira, para a revisão."
    ),
    # --- "Versões do clipe" (templates/_versions.html) ---
    "versions.history.title": "Versões do clipe ({count})",
    "versions.history.number": "v{version}",
    "versions.history.current": "atual",
    "versions.history.rendered_at": "renderizada às",
    "versions.history.requested_by": "pedida por {name}",
    "versions.history.unknown_reviewer": "revisor não registrado",
    "versions.state.held": "aguardando revisão",
    "versions.state.published": "publicada",
    "versions.state.delivered": "entregue ao estúdio",
    "versions.state.removed": "removida",
    "versions.removed.dropped": "descartada sem publicar por {name}",
    "versions.removed.rolled_back": "removida (voltou para a anterior) por {name}",
    "versions.withdrawal.pending": "aguardando o estúdio apagar",
    "versions.withdrawal.withdrawn": "apagada do estúdio",
    "versions.withdrawal.studio_needs_update": (
        "o PC do estúdio precisa ser atualizado para apagar esta versão (instalador 0.12.0 ou "
        "mais novo)"
    ),
    "versions.review_not_kept": (
        "Os dados de revisão desta versão não foram guardados (versão anterior a esta "
        "atualização): voltar para ela não restaura cortes e campos."
    ),
    "versions.roll_back": "Voltar para a versão anterior (v{version})",
    "versions.roll_back.title": (
        "Tira a versão atual do estúdio e entrega de novo a versão {version}, o mesmo arquivo "
        "de antes (sem renderizar de novo). A revisão volta a ser a daquela versão."
    ),
    "versions.roll_back.review_not_restored": (
        "A versão {version} é anterior a esta atualização: o arquivo volta, mas cortes e campos "
        "da revisão ficam como estão agora."
    ),
    # --- The questions (static/js/versions.js) ---
    "script.confirm_drop_held": (
        "Descartar esta versão?\n\nEla nunca foi para o estúdio; o vídeo volta para a versão "
        "anterior (ou para a revisão, quando esta é a primeira)."
    ),
    "script.confirm_roll_back": (
        "A versão atual já foi entregue ao estúdio (ou está a caminho).\n\n"
        "Voltar para a versão anterior tira a atual da lista (latest.m3u) e da pasta do "
        "estúdio e entrega de novo a anterior. Se o playout já carregou ou já exibiu a versão "
        "atual, isso não tem como desfazer.\n\nVoltar mesmo assim?"
    ),
    # --- After each action (routes_api.py) ---
    "action_done.publish_held": "Publicado: o estúdio vai receber esta versão.",
    "action_done.drop_held": "Versão descartada. O vídeo voltou para onde estava antes dela.",
    "action_done.roll_back": (
        "Voltando para a versão {version}: a atual vai ser apagada do estúdio e a anterior "
        "entregue de novo. Esta página mostra quando isso acontecer."
    ),
    # --- Status strip (versions_view.py) ---
    "explain.held_for_review": (
        "Clipe renderizado e guardado, aguardando revisão para publicar: o estúdio só recebe "
        "depois de “Publicar”."
    ),
    "explain.kept_copy_returning": (
        "Trazendo a versão {version} de volta do arquivo para o servidor; depois o estúdio "
        "baixa. Acontece sozinho, em segundos."
    ),
    "explain.kept_copy_no_source": (
        "A versão {version} precisa voltar do arquivo, mas nenhum PC que guarda ela está ligado "
        "(o master, normalmente). Ligue o master e espere."
    ),
    "explain.removed_version_pending": (
        "Aguardando o estúdio apagar a versão {version} da lista e da pasta."
    ),
    # --- The queue (templates/queue.html, _queue_rows.html) ---
    "queue.preset.held": "Aguardando publicação",
    "queue.filter.held_only": "Só aguardando publicação",
    "badge.held": "aguardando publicação",
    "badge.held.title": "Clipe renderizado e guardado; o estúdio só recebe depois de “Publicar”.",
    # --- Errors (errors.py) ---
    "error.kept_copy_missing": (
        "A cópia guardada desta versão não existe mais (nem no servidor, nem no arquivo do "
        "master). Nada foi mudado; reprocesse o vídeo para fazer um clipe novo."
    ),
    # --- The job's history (event_log_view.py) ---
    "event.version_held": "versão guardada para revisão (não foi para o estúdio)",
    "event.version_published": "versão publicada para o estúdio",
    "event.version_dropped": "versão descartada sem publicar",
    "event.version_rolled_back": "voltou para a versão anterior",
    "event.kept_clip_returned": "versão anterior de volta no servidor para o estúdio",
}
