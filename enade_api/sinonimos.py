"""Expansão de sinônimos em tempo de consulta (RF13).

O mapping do índice v4 usa o analisador `brazilian` (stemming e stopwords PT-BR),
mas NÃO tem filtro de sinônimos. Para não alterar o índice do pipeline, a API
expande a consulta com grupos de sinônimos declarados aqui (ou em arquivo JSON
apontado por API_SINONIMOS_ARQUIVO: lista de listas de termos).
"""
from __future__ import annotations

import json
import re

GRUPOS_PADRAO: list[list[str]] = [
    ['ética', 'moral', 'deontologia'],
    ['desigualdade', 'iniquidade', 'disparidade'],
    ['meio ambiente', 'ambiental', 'ecológico'],
    ['sustentabilidade', 'desenvolvimento sustentável'],
    ['agricultura', 'agropecuária', 'agronegócio'],
    ['moradia', 'habitação', 'habitacional'],
    ['cidade', 'urbano', 'urbanismo'],
    ['banco de dados', 'sgbd', 'base de dados'],
    ['inteligência artificial', 'ia', 'aprendizado de máquina'],
    ['segurança da informação', 'cibersegurança', 'segurança digital'],
    ['software', 'programa', 'sistema computacional'],
    ['tecnologia', 'tic', 'tecnologias da informação'],
]


def carregar_grupos(arquivo: str | None = None) -> list[list[str]]:
    if not arquivo:
        return GRUPOS_PADRAO
    with open(arquivo, encoding='utf-8') as f:
        dados = json.load(f)
    if not isinstance(dados, list) or not all(isinstance(g, list) and all(isinstance(t, str) for t in g) for g in dados):
        raise ValueError('arquivo de sinônimos deve ser uma lista de listas de textos')
    return dados


def _contem(texto: str, termo: str) -> bool:
    return re.search(rf'(?<!\w){re.escape(termo)}(?!\w)', texto) is not None


def expandir(q: str, grupos: list[list[str]] | None = None) -> list[str]:
    """Retorna termos sinônimos que NÃO estão na consulta, sem repetição e em ordem estável."""
    grupos = GRUPOS_PADRAO if grupos is None else grupos
    texto = q.casefold()
    vistos: list[str] = []
    for grupo in grupos:
        normal = [t.casefold() for t in grupo]
        if any(_contem(texto, t) for t in normal):
            for t in normal:
                if not _contem(texto, t) and t not in vistos:
                    vistos.append(t)
    return vistos
