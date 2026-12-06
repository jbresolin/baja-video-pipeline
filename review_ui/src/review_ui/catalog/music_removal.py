"""Catalog: "Música: manter / reduzir / remover" and the workers' music pack (LIVESTACK-87)."""

TEXT: dict[str, str] = {
    # --- Job page: the "Música" choice in "Imagem e som" (templates/_render_options.html) ---
    "render.music": "Música de fundo",
    "render.music.keep": "Manter: o som do clipe como foi gravado",
    "render.music.reduce": "Reduzir: a música fica bem mais baixa; a fala e os motores ficam",
    "render.music.remove": "Remover: tira a música; ficam a fala, os motores e a torcida",
    "render.music.hint": (
        "Nunca é automático: só acontece se você escolher. Fala baixa sob música alta pode sumir; "
        "ouça o clipe pronto (“Ver clipe”) antes de ir ao ar. Só PCs com a remoção de música "
        "instalada fazem isto, e o clipe demora um pouco mais."
    ),
    "render.music.reduce.hint": (
        "Música reduzida ainda pode ser reconhecida pelas plataformas (YouTube e outras); "
        "para evitar isso, a escolha é “Remover”. Remover diminui a chance de um aviso de "
        "direitos autorais, mas não garante."
    ),
    "render.music.no_audio.hint": "Com “Sem áudio” marcado esta escolha não tem efeito.",
    # --- A clip that no longer matches (clip_inputs_view.py) ---
    "outdated.music": "O clipe no ar está com a música “{clip}”; a revisão agora diz “{now}”.",
    "outdated.music.keep": "mantida",
    "outdated.music.reduce": "reduzida em {level} dB",
    "outdated.music.remove": "removida",
    # --- Waiting reason, and the way out (job_view.py, templates/_job_status.html) ---
    "waiting.no_holder_has_music_pack": (
        "Esperando um PC com o original que tenha a remoção de música instalada "
        "(Admin → Workers: “Instalar remoção de música” num PC com placa NVIDIA)."
    ),
    "music_wait.offer": "Não dá para esperar? O clipe pode sair com a música como foi gravada.",
    "music_wait.keep_music": "Processar sem remover a música",
    "music_wait.keep_music.title": (
        "Muda “Música de fundo” para “Manter” e libera o clipe para qualquer PC. "
        "A página recarrega."
    ),
    "music_wait.done": "Música mantida: o clipe vai ser processado por qualquer PC disponível.",
    # --- "Ver clipe": compare with the original sound (templates/_clip_preview.html) ---
    "clip_preview.listen": "Ouvir:",
    "clip_preview.listen.result": "resultado (como vai ao ar)",
    "clip_preview.listen.original": "original (com a música)",
    "clip_preview.listen.hint": (
        "Compare para conferir se alguma fala sumiu junto com a música. "
        "Para desfazer, escolha outra opção em “Música de fundo” e reprocesse."
    ),
    # --- Frota and Admin → Workers: each PC's music pack ---
    "render_feature.music_removal": "remoção de música",
    "music_pack.title": "Remoção de música",
    "music_pack.state.unsupported": "não disponível neste PC",
    "music_pack.state.absent": "não instalada",
    "music_pack.state.installing": "instalando",
    "music_pack.state.ready": "instalada",
    "music_pack.state.failed": "a instalação parou",
    "music_pack.state.removing": "removendo",
    "music_pack.state.unknown": "estado desconhecido ({state})",
    "music_pack.old_worker": "precisa do Baja Worker 0.13.0 ou mais novo",
    "music_pack.step": "etapa: {step}",
    "music_pack.step.percent": "etapa: {step} ({percent}%)",
    "music_pack.step.uv": "baixando o instalador",
    "music_pack.step.python": "preparando o Python",
    "music_pack.step.torch": "PyTorch (cerca de 3 GB)",
    "music_pack.step.packages": "outros pacotes",
    "music_pack.step.weights": "pesos do modelo (446 MB)",
    "music_pack.step.licences": "guardando as licenças",
    "music_pack.step.self_test": "testando no PC",
    "music_pack.speed": "{speed}× o tempo real em {gpu}",
    "music_pack.speed.no_gpu_name": "{speed}× o tempo real",
    "music_pack.pending.install": "pedido de instalação enviado; o PC começa no próximo sinal",
    "music_pack.pending.remove": "pedido de remoção enviado; o PC começa no próximo sinal",
    "music_pack.install": "Instalar remoção de música",
    "music_pack.repair": "Reparar",
    "music_pack.remove": "Remover",
    "music_pack.install.confirm": (
        "Instalar a remoção de música em “{name}”? O PC baixa cerca de 4 GB e passa a ocupar "
        "cerca de 5,4 GB a mais. Os pesos do modelo Bandit v2 (CC BY-SA 4.0) são baixados do "
        "Zenodo por esse PC, sem modificação; os créditos estão nesta página."
    ),
    "music_pack.remove.confirm": (
        "Remover a remoção de música de “{name}”? Libera cerca de 5,4 GB nesse PC. "
        "Clipes com “Reduzir” ou “Remover” passam a esperar por outro PC que a tenha."
    ),
    "workers.col.music_pack": "Remoção de música",
    "music_pack.admin_hint": (
        "Remoção de música (opcional): só em PCs com placa de vídeo NVIDIA com pelo menos 4 GB. "
        "A instalação acontece no próprio PC, em segundo plano, e leva de 10 a 30 minutos."
    ),
    "music_pack.credits.title": "Créditos e licenças da remoção de música",
    "done.music_pack_requested": (
        "Pedido enviado. O PC começa no próximo sinal (cerca de 15 s); acompanhe nesta página."
    ),
    "event.music_pack_requested": "pedido sobre a remoção de música",
    # --- Configurações ---
    "settings.music_reduce_db": "“Reduzir” música: quanto abaixar (dB)",
    "settings.music_reduce_db.hint": (
        "De -40 a -3. O padrão, -18, deixa a música claramente ao fundo. Mudar este valor marca "
        "como desatualizados os clipes já feitos com “Reduzir”."
    ),
}
