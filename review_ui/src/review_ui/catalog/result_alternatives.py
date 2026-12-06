"""Catalog: the result from whichever column has a value (LIVESTACK-89).

A number result may list other columns to read when its own has no value
for the run (the configuration's `result.or`; Tração: the time or, when
the car stopped, the distance). Here: "Testar" naming the column the
value came from, the Settings form's "Se estiver vazio, usar:" rows
(static/js/results_config_alternative_fields.js), and the sentences for a
refused `or` list (problem codes of
orchestrator/domain/pass_results_config_alternatives.py).
"""

TEXT: dict[str, str] = {
    # "Testar", for a result with alternatives: "Tempo: 23,03 s", "Distância: 15,81 m".
    "pass_results.test.text_from_column": "{column}: {text}",
    # --- The form ---
    "script.configurator.or": "Se estiver vazio, usar:",
    "script.configurator.or.hint": (
        "Outras colunas, na ordem, para a passagem em que a coluna acima não tem valor "
        "(Tração: o tempo ou, se o carro parou, a distância). Até 3, cada uma com a sua "
        "unidade; vale a primeira que tiver valor."
    ),
    "script.configurator.or.with_clock": (
        "Não vale com cronômetro: ele para no tempo de uma coluna só. Remova o cronômetro "
        "para usar outras colunas."
    ),
    "script.configurator.or.add": "Adicionar coluna alternativa",
    # --- A configuration refused with 422 ---
    "pass_results.config_problem.no_alternatives": (
        "a lista <code>or</code> está vazia: coloque pelo menos uma coluna alternativa ou "
        "apague a chave"
    ),
    "pass_results.config_problem.same_column": (
        "a coluna “{column}” já é lida antes desta alternativa, então esta nunca seria usada"
    ),
    "pass_results.config_problem.alternative_with_verdict": (
        "uma alternativa é sempre um número: <code>verdict</code> não vale dentro de "
        "<code>or</code>"
    ),
    "pass_results.config_problem.alternatives_not_with_clock": (
        "<code>{refused_key}</code> não vale em prova com cronômetro: o cronômetro para no "
        "tempo de uma coluna só"
    ),
}
