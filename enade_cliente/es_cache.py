"""Cache Redis na frente do cliente Elasticsearch da API (sem editar o código do Integrante 1).

``ESComCache`` embrulha o ``Elasticsearch`` que a API usa: ``search`` passa pelo cache (a chave é a
própria consulta enviada ao Elasticsearch, com filtros, página, ordenação e agregações); qualquer
outro método (``get``, ``count``...) vai direto ao Elasticsearch.

Observação: ``tempo_ms`` de uma resposta vinda do cache é o do Elasticsearch na primeira vez, não o
tempo da leitura no Redis.
"""
from __future__ import annotations

import json
import hashlib
from typing import Any, Sequence

from .cache import CacheConsultas


class ESComCache:
    def __init__(
        self,
        es,
        cache: CacheConsultas,
        registro: list[str] | None = None,
        perfil: str = "publico",
    ):
        self._es = es
        self._cache = cache
        self._registro = registro if registro is not None else []
        self._perfil = perfil

    def search(self, **kwargs: Any) -> dict[str, Any]:
        # A consulta inteira vira UMA string: preserva a ordem de listas que importam (ex.: sort).
        consulta = json.dumps(
            kwargs,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            default=str,
        )

        params = {
            "perfil": self._perfil,
            "es_search": hashlib.sha256(
                consulta.encode("utf-8")
            ).hexdigest(),
        }

        def buscar(_params):
            resp = self._es.search(**kwargs)
            return resp.body if hasattr(resp, "body") else dict(resp)

        resultado, info = self._cache.obter_ou_buscar(params, buscar, detalhado=True)
        self._registro.append(info["cache"])
        return resultado

    def __getattr__(self, nome: str):
        return getattr(self._es, nome)


def buscar_por_ids_es(es, indice: str):
    """Função ``buscar_por_ids`` para o carrinho: lê as questões pelo ``_id`` (= id da questão)."""

    def buscar(ids: Sequence[str]) -> list[dict[str, Any]]:
        if not ids:
            return []
        resp = es.search(index=indice, query={"ids": {"values": list(ids)}}, size=len(ids))
        por_id: dict[str, dict[str, Any]] = {}
        for hit in resp["hits"]["hits"]:
            fonte = dict(hit.get("_source") or {})
            fonte.setdefault("id", hit["_id"])
            por_id[hit["_id"]] = fonte
        return [por_id[i] for i in ids if i in por_id]  # preserva a ordem da lista

    return buscar
