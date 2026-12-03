"""Catalog: the result line from a mark or the clip's end (LIVESTACK-75).

For a prova without a clock whose result appears from the reviewer's
"Resultado" mark, or for the last N seconds of the clip: the mark in the
job page's "Resultado da passagem" block, the line that replaces it in
the end mode, the shortcut, the sentences for a clip whose result now
starts elsewhere, the waiting reason for workers too old to draw it, what
"Testar" adds, and the Settings page's words for a refused configuration.
"""

TEXT: dict[str, str] = {
    # --- Job page: the mark in "Resultado da passagem" (pass_result_view.py, _pass_result.html) ---
    "pass_result.mark": "Resultado",
    "pass_result.set_mark.title": (
        "Marca o quadro atual: o carro cruza a linha (ou fica preso). "
        "O resultado aparece daí até o fim do clipe."
    ),
    "pass_result.clear_mark": "Limpar",
    "pass_result.clear_mark.title": (
        "Tira a marca de resultado: o resultado aparece no clipe todo"
    ),
    # Shown while the mark field is empty (js/player.js follows the field).
    "pass_result.no_mark": "Sem marca de resultado: o resultado aparece no clipe todo.",
    # The mark outside the cut (js/mark_outside_cut.js; never blocks).
    "pass_result.mark_after_cut": (
        "A marca de resultado está no fim do corte ou depois: o clipe sai sem o resultado. "
        "Mova a marca ou estenda o fim do corte."
    ),
    "pass_result.mark_before_cut": (
        "A marca de resultado está antes do início do corte: o resultado aparece desde o "
        "primeiro quadro. Confira se marcou o quadro certo."
    ),
    # The end mode: no mark, one line.
    "pass_result.before_end": "Resultado: aparece {seconds} s antes do fim do clipe.",
    # --- Shortcuts box ---
    "shortcuts.result_mark": "Marcar o resultado (o carro cruza a linha ou fica preso)",
    # --- The clip on air no longer matches (clip_inputs_view.py) ---
    "outdated.result_start.moved": (
        "O resultado ({text}) aparece em outro momento: no clipe no ar, {clip}; agora seria {now}."
    ),
    "outdated.result_start.from": "a partir de {time}",
    "outdated.result_start.whole_clip": "no clipe todo",
    # --- Waiting reason, Frota ---
    "waiting.no_holder_can_render_result_from_time": (
        "Esperando um PC com o original que saiba mostrar o resultado a partir de um "
        "momento do clipe (Baja Worker 0.10.0 ou mais novo)."
    ),
    "render_feature.result_from_time": "resultado a partir de um momento do clipe",
    # --- Configurações, "Testar" (after the line) ---
    "pass_results.test.result_before_end": "(aparece {seconds} s antes do fim do clipe)",
    "pass_results.test.result_from_mark": "(aparece na marca de resultado)",
    # --- Configurações, a refused configuration ---
    "pass_results.config_problem.not_both": (
        "use <code>{refused_key}</code> ou <code>{other_key}</code>, não os dois: "
        "o resultado aparece de um jeito só"
    ),
    "pass_results.config_problem.not_with_clock": (
        "<code>{refused_key}</code> não vale numa prova com bloco <code>clock</code>: "
        "com cronômetro, o resultado já aparece quando ele para"
    ),
}
