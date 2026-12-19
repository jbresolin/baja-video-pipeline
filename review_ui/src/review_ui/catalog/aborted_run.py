"""Catalog: a run that was not completed, "Não concluiu" (LIVESTACK-91).

The job page's "Não concluiu" block (the box, the "Abandono" mark, where
the text goes, the warnings), the shortcut, the sentences for a clip whose
abort text changed, the waiting reason for workers too old to draw it,
the render feature's name on Frota, and the Settings form's field.
"""

TEXT: dict[str, str] = {
    # --- Job page: the "Não concluiu" block (pass_abort_view.py, _pass_abort.html) ---
    "pass_abort.legend": "Não concluiu",
    "pass_abort.aborted": "A passagem não foi concluída (abandono)",
    "pass_abort.mark": "Abandono",
    "pass_abort.set_mark.title": (
        "Marca o quadro atual: o momento em que a passagem foi abandonada. "
        "Daí até o fim do clipe aparece o texto de abandono."
    ),
    "pass_abort.clear_mark": "Limpar",
    "pass_abort.clear_mark.title": "Tira a marca de abandono",
    # Where the text goes, from the saved review (the clock's place needs a
    # clock in the clip: the prova's, "Mostrar cronômetro" and the largada).
    "pass_abort.where.clock": (
        "Na tarja: o cronômetro corre desde a largada e, na marca, dá lugar a "
        "<strong>{text}</strong>. Nenhum resultado oficial é mostrado nem esperado."
    ),
    "pass_abort.where.result_line": (
        "Na tarja: <strong>{text}</strong> aparece no lugar do resultado, a partir da "
        "marca. Nenhum resultado oficial é mostrado nem esperado."
    ),
    # While the box is ticked and the mark field is empty (js/aborted_run.js).
    "pass_abort.no_mark": (
        "Marque o momento do abandono: sem a marca, o vídeo não pode ir para renderização."
    ),
    # The mark outside the cut (js/mark_outside_cut.js; never blocks).
    "pass_abort.mark_after_cut": (
        "A marca de abandono está no fim do corte ou depois: o clipe sai sem o texto "
        "de abandono. Mova a marca ou estenda o fim do corte."
    ),
    "pass_abort.mark_before_cut": (
        "A marca de abandono está antes do início do corte: o texto de abandono "
        "aparece desde o primeiro quadro. Confira se marcou o quadro certo."
    ),
    # --- Shortcuts box ---
    "shortcuts.abort_mark": "Marcar o abandono (com “Não concluiu” marcado)",
    # --- The clip on air no longer matches (clip_inputs_view.py) ---
    "outdated.abort.added": "A passagem agora está como não concluída: o clipe mostraria {now}.",
    "outdated.abort.removed": (
        "O clipe no ar mostra {clip}; agora a passagem não está mais como não concluída."
    ),
    "outdated.abort.changed": (
        "O texto de abandono mudou: o clipe no ar tem {clip}; agora seria {now}."
    ),
    "outdated.abort.describe": "“{text}” a partir de {mark}",
    # --- Waiting reason, Frota ---
    "waiting.no_holder_can_render_aborted_run": (
        "Esperando um PC com o original que saiba mostrar o texto de uma passagem não "
        "concluída (Baja Worker 0.14.0 ou mais novo)."
    ),
    "render_feature.aborted_run": "passagem não concluída",
    # --- Configurações, the pass-results form (js/results_config_fields.js) ---
    "script.configurator.abort_text": "Texto de “Não concluiu”",
    "script.configurator.abort_text.hint": (
        "Aparece no clipe a partir da marca de abandono, no lugar do cronômetro (ou do "
        "resultado, sem cronômetro), exatamente como escrito, em maiúsculas ou minúsculas."
    ),
}
