"""Configuração da API por variáveis de ambiente (sem segredos no código)."""
from __future__ import annotations

import os
from dataclasses import dataclass

# Índices do pipeline que a API nunca deve escrever (ela só lê, mas o script de
# semeadura de teste usa esta lista para recusar nomes reservados).
INDICES_RESERVADOS = ('enade-questoes-v1', 'enade-questoes-v2', 'enade-questoes-v3', 'enade-questoes-v4')


@dataclass(frozen=True)
class Config:
    es_url: str
    indice: str
    timeout_s: int
    tamanho_maximo: int
    cors_origens: tuple[str, ...]
    sinonimos_arquivo: str | None


def carregar() -> Config:
    origens = os.getenv('API_CORS_ORIGINS', 'http://localhost:3000,http://localhost:5173')
    return Config(
        es_url=os.getenv('ELASTICSEARCH_URL', 'http://localhost:9200'),
        # Variável PRÓPRIA da API: ELASTICSEARCH_INDEX do pipeline aponta para o v1.
        indice=os.getenv('API_ELASTICSEARCH_INDEX', 'enade-questoes-v4'),
        timeout_s=int(os.getenv('API_ES_TIMEOUT_S', '10')),
        tamanho_maximo=int(os.getenv('API_TAMANHO_MAXIMO', '50')),
        cors_origens=tuple(o.strip() for o in origens.split(',') if o.strip()),
        sinonimos_arquivo=os.getenv('API_SINONIMOS_ARQUIVO') or None,
    )
