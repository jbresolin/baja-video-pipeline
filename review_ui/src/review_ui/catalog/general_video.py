"""Catalog: general videos, with no team or passagem (LIVESTACK-74, design §44).

An interview with a staff member, several cars on the track: the job page's
"Vídeo geral" box, its title and second line, "Sem tarja", and how lists,
the clips page and the "no longer matches" warning name such a video.
"""

TEXT: dict[str, str] = {
    # --- Job page: the box and its fields ---
    "job.general_video": "Vídeo geral (entrevista, vários carros…)",
    "job.general_video.hint": (
        "Sem carro e sem passagem: a tarja do clipe mostra o título. "
        "Resultado e cronômetro não entram."
    ),
    "job.general_title": "Título",
    "job.general_title.hint": (
        "Até 60 caracteres. Obrigatório para “Pronto”, a não ser com “Sem tarja”."
    ),
    "job.general_title.placeholder": "Entrevista · Diretor de prova",
    "job.general_second_line": "Segunda linha",
    "job.general_second_line.hint": (
        "Opcional, até 60 caracteres. Sem ela, a tarja menor mostra a prova, se houver uma."
    ),
    "job.no_lower_third": "Sem tarja: o clipe sai sem nenhuma tarja",
    "job.prova.optional": "Opcional num vídeo geral.",
    # --- Badges and lists (queue, "Clipes") ---
    "badge.general_video": "vídeo geral",
    "badge.general_video.title": "Vídeo sem carro e sem passagem (entrevista, vários carros…)",
    "queue.row_title.general": "Vídeo geral · {title}",
    "queue.row_title.general_with_prova": "{prova} · vídeo geral · {title}",
    "general.no_title": "sem título",
    "clips.general_video": "Vídeo geral: {title}",
    # --- The clip on air no longer matches the review (clip_inputs_view.py) ---
    "outdated.general_video.general_now": (
        "O clipe no ar tem a tarja de um carro; a revisão agora diz que é um vídeo geral."
    ),
    "outdated.general_video.car_now": (
        "O clipe no ar é um vídeo geral; a revisão agora diz que é o vídeo de um carro."
    ),
    "outdated.general_title": "O clipe no ar mostra o título {clip}; a revisão agora diz {now}.",
    "outdated.general_second_line": (
        "O clipe no ar mostra a segunda linha {clip}; a revisão agora diz {now}."
    ),
    "outdated.no_lower_third.removed_now": (
        "O clipe no ar tem tarja; a revisão agora diz “Sem tarja”."
    ),
    "outdated.no_lower_third.added_now": (
        "O clipe no ar está sem tarja; a revisão agora pede a tarja com o título."
    ),
    "outdated.quoted": "“{value}”",
    # --- Waiting reason, Frota ---
    "waiting.no_holder_can_render_general_video": (
        "Esperando um PC com o original que saiba renderizar um vídeo geral "
        "(Baja Worker 0.9.0 ou mais novo)."
    ),
    "render_feature.general_video": "vídeo geral",
}
