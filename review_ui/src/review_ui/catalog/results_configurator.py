"""Catalog: the pass-results form on Settings (LIVESTACK-77).

The form per prova that edits the "Resultados das passagens" configuration
(static/js/results_configurator.js and its modules: the "script.*" keys)
and the words the server adds to it (pass_results_configurator_view.py,
templates/admin/_pass_results.html). The problems' own sentences are the
"pass_results.config_problem.*" keys a refused save already uses.
"""

TEXT: dict[str, str] = {
    # --- The two views (templates/admin/_pass_results.html) ---
    "results_configurator.views": "Como editar",
    "results_configurator.view.form": "Formulário",
    "results_configurator.view.json": "Avançado (JSON)",
    "script.configurator.cannot_read.not_json": (
        "O texto não é JSON válido, então o formulário não consegue mostrá-lo. Corrija aqui "
        "(“Salvar” diz onde está o erro) e volte ao formulário."
    ),
    "script.configurator.cannot_read.not_an_object": (
        "O texto não é um objeto JSON (entre chaves), então o formulário não consegue mostrá-lo."
    ),
    "script.configurator.cannot_read.provas_not_an_object": (
        "A chave “provas” não é um objeto (entre chaves), então o formulário não consegue "
        "mostrá-la."
    ),
    # --- Tables and columns (pass_results_configurator_view.py) ---
    "results_configurator.table_option": "{name} · {id} (provas {provas})",
    "results_configurator.tables_unavailable": (
        "A API de resultados não listou as tabelas do evento agora; digite o id da tabela e "
        "use “Carregar”."
    ),
    "results_configurator.tables_stale": (
        "A API de resultados não respondeu agora; a lista de tabelas é a última que ela deu."
    ),
    "results_configurator.no_event": (
        "Sem evento definido nas Configurações: não há tabelas nem colunas para escolher."
    ),
    "results_configurator.column_option": "{column} ({kind})",
    "results_configurator.column_kind.list": "lista, um valor por passagem",
    "results_configurator.column_kind.formula": "fórmula",
    "results_configurator.column_kind.position": "posição",
    "results_configurator.column_kind.team": "equipe",
    "results_configurator.column_kind.team_number": "número do carro",
    "results_configurator.column_kind.number": "número",
    "results_configurator.column_kind.text": "texto",
    "results_configurator.columns.loaded": (
        "Tabela <code>{table}</code> {name}: {count} colunas para escolher."
    ),
    "results_configurator.columns.not_fetched": (
        "Não foi possível baixar a tabela <code>{table}</code> da API de resultados."
    ),
    "results_configurator.car_option": "{car} · {team}",
    # --- The form (js/results_config_fields.js and _render.js) ---
    "script.configurator.section.prova": "Prova e tabela",
    "script.configurator.section.result": "Resultado na tarja",
    "script.configurator.section.clock": "Cronômetro",
    "script.configurator.section.speed": "Velocidade",
    "script.configurator.prova": "Prova",
    "script.configurator.prova_option": "{name} ({id})",
    "script.configurator.prova_not_synced": "{id} (não sincronizada)",
    "script.configurator.table": "Tabela de resultados",
    "script.configurator.table.hint": (
        "A tabela da API de resultados de onde vem o resultado; sem escolha, a que tem o "
        "mesmo id da prova."
    ),
    "script.configurator.table.choose": "— escolha uma tabela —",
    "script.configurator.table.not_listed": "{table} (não está na lista do evento)",
    "script.configurator.table.load": "Carregar",
    "script.configurator.columns.loading": "Carregando as colunas da tabela {table}…",
    "script.configurator.runs": "Passagens na tabela",
    "script.configurator.runs.list_columns": "Uma linha por carro, um valor por passagem (padrão)",
    "script.configurator.runs.rows": "Uma linha por passagem",
    "script.configurator.show_by_default": "Mostrar por padrão",
    "script.configurator.show_by_default.hint": (
        "Como “Mostrar resultado” e “Mostrar cronômetro” começam na página do vídeo, até o "
        "revisor mudar."
    ),
    "script.configurator.result.kind": "O que aparece",
    "script.configurator.result.off": "Nada",
    "script.configurator.result.number": "Número (tempo, pontos…)",
    "script.configurator.result.verdict": "Passou / não passou",
    "script.configurator.column": "Coluna",
    "script.configurator.column.choose": "— escolha uma coluna —",
    "script.configurator.column.none": "— nenhuma —",
    "script.configurator.column.not_in_table": "{column} (não está na tabela)",
    "script.configurator.unit": "Unidade",
    "script.configurator.unit.hint": "Escrita depois do número, como “s”; vazio = sem unidade.",
    "script.configurator.decimals": "Casas decimais",
    "script.configurator.penalties": "Mostrar as penalidades (cones, saídas de pista…)",
    "script.configurator.penalties.hint": (
        "Lidas dos ícones da tabela; os nomes ficam em “Nomes das penalidades”, acima."
    ),
    "script.configurator.corrected_column": "Coluna corrigida (depois de “→”)",
    "script.configurator.verdict": "Palavras dos juízes",
    "script.configurator.verdict.hint": (
        "Cada palavra como os juízes escrevem e o texto na tarja. Maiúsculas, acentos e "
        "espaços não contam."
    ),
    "script.configurator.verdict.word": "Palavra na tabela",
    "script.configurator.verdict.shown": "Texto na tarja",
    "script.configurator.verdict.add": "Adicionar palavra",
    "script.configurator.count": "Mostrar o número entre parênteses (cones)",
    "script.configurator.count.hint": "Zero não aparece: “Passou”, “Passou · 1 cone”.",
    "script.configurator.name_one": "Nome para 1",
    "script.configurator.name_other": "Nome para os outros números",
    "script.configurator.extra": "Colunas extras",
    "script.configurator.extra.hint": (
        "Até 4, cada uma depois de “·” na mesma linha, como “· 8 obstáculos”."
    ),
    "script.configurator.extra.add": "Adicionar coluna extra",
    "script.configurator.extra.unit_mode": "Unidade",
    "script.configurator.extra.unit_text": "Texto fixo",
    "script.configurator.extra.unit_by_count": "Nomes por quantidade (1 obstáculo, 2 obstáculos)",
    "script.configurator.start": "Quando aparece",
    "script.configurator.start.hint": (
        "Sem cronômetro, o resultado pode esperar pelo momento certo."
    ),
    "script.configurator.start.with_clock": (
        "Com cronômetro, o resultado aparece quando ele para; as outras opções ficam desligadas."
    ),
    "script.configurator.start.whole": "No clipe todo",
    "script.configurator.start.mark": "Da marca “Resultado” em diante",
    "script.configurator.start.end": "Nos últimos N segundos do clipe",
    "script.configurator.seconds_before_end": "N (segundos)",
    "script.configurator.clock.on": "Cronômetro no canto do clipe",
    "script.configurator.clock.hint": "Corre da largada e para no tempo oficial desta coluna.",
    "script.configurator.clock.not_with_verdict": (
        "Um resultado “Passou / não passou” não tem tempo para parar o cronômetro."
    ),
    "script.configurator.clock.unit.hint": "Depois dos números; vazio = sem unidade.",
    "script.configurator.speed.on": "Velocidade embaixo do cronômetro",
    "script.configurator.speed.hint": (
        "Só com o cronômetro: a velocidade aparece embaixo dele, de outra tabela da prova."
    ),
    "script.configurator.speed.table": "Tabela da velocidade",
    "script.configurator.speed.mode": "Quando aparece",
    "script.configurator.speed.mark": "Da marca “Velocidade” em diante",
    "script.configurator.block_only_in_json": (
        "Este bloco não é um objeto: só dá para editá-lo em “Avançado (JSON)”."
    ),
    "script.configurator.only_in_json": (
        "Só no JSON (o formulário não mostra, mas mantém como está): {keys}"
    ),
    "script.configurator.repeated_key": "Igual a outra linha: só a última vale.",
    "script.configurator.remove": "Remover",
    "script.configurator.remove_prova": "Remover esta prova da configuração",
    "script.configurator.confirm_remove": (
        "Remover a prova {prova} da configuração? Só vale depois de “Salvar”."
    ),
    "script.configurator.penalty_names.title": "Nomes das penalidades (todas as provas)",
    "script.configurator.penalty_names": "Penalidades",
    "script.configurator.penalty_names.hint": (
        "O ícone como a tabela o marca (a classe, como “cone”) e como escrevê-lo na tarja."
    ),
    "script.configurator.penalty_names.icon": "Ícone (classe)",
    "script.configurator.penalty_names.add": "Adicionar penalidade",
    "script.configurator.no_provas": "Nenhuma prova configurada: os clipes não mostram resultados.",
    "script.configurator.add": "Adicionar prova",
    "script.configurator.add.none": (
        "Todas as provas sincronizadas já estão aqui (as provas vêm do evento definido acima)."
    ),
    "script.configurator.save": "Salvar",
    "script.configurator.problems.one": "· 1 problema",
    "script.configurator.problems.other": "· {count} problemas",
    "script.configurator.summary.ok": "Nenhum problema: pode salvar.",
    "script.configurator.summary.problems.one": (
        "1 problema, ao lado do seu campo. “Salvar” recusa até corrigir."
    ),
    "script.configurator.summary.problems.other": (
        "{count} problemas, cada um ao lado do seu campo. “Salvar” recusa até corrigir."
    ),
    "script.configurator.check_failed": "Não foi possível conferir a configuração: {reason}",
    # --- The live preview (js/results_config_preview_panel.js) ---
    "script.configurator.preview": "Prévia",
    "script.configurator.preview.hint": (
        "Testa o formulário, mesmo sem salvar, para um carro e uma passagem: a tarja como no "
        "fim do clipe."
    ),
    "script.configurator.preview.car": "Carro",
    "script.configurator.preview.choose_car": "— escolha um carro —",
    "script.configurator.preview.passagem": "Passagem",
    "script.configurator.preview.pick_a_car": "Escolha um carro para ver a prévia.",
    "script.configurator.preview.row": "Linha do carro na tabela",
}
