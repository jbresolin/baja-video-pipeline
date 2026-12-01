"""Catalog: Suspensão's passed / not passed result line (LIVESTACK-73).

The reason a verdict result has no line on the job page and in "Testar",
and the Settings page's sentences for a refused `verdict` block
(problem codes of orchestrator/domain/pass_results_config_verdict.py).
"""

TEXT: dict[str, str] = {
    # One sentence per PassResultProblem: the run's value is not a configured
    # word (with an optional count in brackets). The detail shows what was found.
    "pass_result.problem.not_a_verdict": (
        "O resultado oficial desta passagem não é uma das palavras configuradas para esta "
        "prova (verdict), então não vai na tarja."
    ),
    # --- A configuration refused with 422 ---
    "pass_results.config_problem.not_with_verdict": (
        "<code>{refused_key}</code> não combina com <code>verdict</code>: com ele o "
        "resultado é uma palavra (como SIM ou NÃO), não um número nem um tempo"
    ),
    "pass_results.config_problem.count_needs_verdict": (
        "<code>count</code> só vale junto com <code>verdict</code> (dá nome ao número entre "
        "parênteses depois da palavra)"
    ),
    "pass_results.config_problem.empty_verdict": (
        "o <code>verdict</code> precisa de pelo menos uma palavra"
    ),
    "pass_results.config_problem.same_verdict_word": (
        "“{word}” é a mesma palavra que outra do <code>verdict</code> (maiúsculas, acentos e "
        "espaços não contam)"
    ),
}
