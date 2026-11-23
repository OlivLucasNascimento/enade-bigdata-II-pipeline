"""RF18 — Cache Redis com TTL e invalidação para as consultas da API.

Uso pela API (Integrante 1)::

    from enade_cliente.redis_cliente import conectar
    from enade_cliente.cache import CacheConsultas

    cache = CacheConsultas(conectar(), ttl=300, padroes={"pagina": 1, "tamanho": 10})

    def endpoint_busca(params: dict):
        return cache.obter_ou_buscar(params, buscar_no_es)   # buscar_no_es(params) -> dict

Para devolver o cabeçalho ``X-Cache`` (útil no vídeo e no benchmark)::

    resultado, info = cache.obter_ou_buscar(params, buscar_no_es, detalhado=True)
    # info == {"cache": "HIT" | "MISS" | "BYPASS", "ttl": segundos_restantes_ou_None}
    # (no HIT o ttl só vem com com_ttl=True, pois custa uma ida extra ao Redis)

Invalidação: chame ``cache.invalidar()`` sempre que o índice mudar (reindexação,
novo lote do consumidor Kafka). É O(1): incrementa a "geração" do cache; toda entrada
guarda a geração em que foi criada e, se ela não for a atual, é ignorada (e some sozinha
pelo TTL).

Custo por consulta: um acerto (HIT) usa 2 idas ao Redis (MGET da geração + entrada, e o
contador de estatística); ``com_ttl=True`` acrescenta 1 (só para o cabeçalho X-Cache-TTL).
``cache.limpar()`` apaga de fato as chaves (varredura SCAN) e serve para liberar memória.

Se o Redis cair, a consulta é executada direto no Elasticsearch (``cache = BYPASS``)
em vez de devolver erro ao usuário.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any, Callable, Mapping

from .redis_cliente import excecoes_redis

log = logging.getLogger(__name__)

_ESPACOS = re.compile(r"\s+")


def normalizar_params(
    params: Mapping[str, Any],
    *,
    campos_minusculos: tuple[str, ...] = ("q",),
    padroes: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Forma canônica dos parâmetros: consultas equivalentes geram a mesma chave.

    - descarta ``None``, ``""`` e listas vazias;
    - tira espaços sobrando; converte para minúsculas só os ``campos_minusculos``
      (filtros do tipo keyword, como ``curso``, diferenciam maiúsculas no Elasticsearch);
    - ordena listas (filtros multivalorados não dependem da ordem);
    - descarta valores iguais ao padrão (``pagina=1`` equivale a não informar).
    """
    padroes = padroes or {}
    saida: dict[str, Any] = {}
    for campo, valor in params.items():
        if isinstance(valor, str):
            valor = _ESPACOS.sub(" ", valor).strip()
            if campo in campos_minusculos:
                valor = valor.lower()
        elif isinstance(valor, (list, tuple, set, frozenset)):
            valor = sorted(
                (_ESPACOS.sub(" ", v).strip() if isinstance(v, str) else v for v in valor),
                key=str,
            )
        if valor is None or valor == "" or valor == []:
            continue
        if campo in padroes and padroes[campo] == valor:
            continue
        saida[campo] = valor
    return saida


class CacheConsultas:
    def __init__(
        self,
        redis,
        *,
        prefixo: str = "enade:cache",
        ttl: int = 300,
        campos_minusculos: tuple[str, ...] = ("q",),
        padroes: Mapping[str, Any] | None = None,
        excecoes: tuple[type[BaseException], ...] | None = None,
    ):
        if not isinstance(ttl, int) or ttl <= 0:
            raise ValueError("ttl deve ser um inteiro positivo (segundos)")
        self.r = redis
        self.p = prefixo
        self.ttl = ttl
        self.campos_minusculos = campos_minusculos
        self.padroes = dict(padroes or {})
        self._exc = excecoes or excecoes_redis()

    # ---- chaves -------------------------------------------------------------------
    @property
    def _k_geracao(self) -> str:
        return f"{self.p}:geracao"

    def chave(self, params: Mapping[str, Any]) -> str:
        canon = normalizar_params(
            params, campos_minusculos=self.campos_minusculos, padroes=self.padroes
        )
        bruto = json.dumps(canon, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:32]
        return f"{self.p}:q:{digest}"

    # ---- uso principal --------------------------------------------------------------
    def obter_ou_buscar(
        self,
        params: Mapping[str, Any],
        buscar: Callable[[Mapping[str, Any]], Any],
        *,
        ttl: int | None = None,
        detalhado: bool = False,
        com_ttl: bool = False,
    ):
        """Devolve o resultado em cache; se não houver, chama ``buscar(params)`` e guarda.

        ``buscar`` recebe os parâmetros originais (não normalizados) e deve devolver algo
        serializável em JSON. Exceções de ``buscar`` são propagadas e nunca ficam em cache.
        """
        ttl = ttl or self.ttl
        try:
            chave = self.chave(params)
            geracao_raw, bruto = self.r.mget(self._k_geracao, chave)
            geracao = int(geracao_raw) if geracao_raw else 0
        except self._exc as erro:
            return self._sem_cache(params, buscar, detalhado, erro)

        if bruto is not None:
            try:
                entrada = json.loads(bruto)
                valida = isinstance(entrada, dict) and entrada.get("g") == geracao
            except ValueError:
                log.warning("Entrada de cache corrompida em %s; tratando como miss", chave)
                valida = False
            if valida:
                self._contar("hit")
                if not detalhado:
                    return entrada["r"]
                restante = None
                if com_ttl:
                    try:
                        restante = self.r.ttl(chave)
                    except self._exc:
                        pass
                return entrada["r"], {"cache": "HIT", "ttl": restante}

        resultado = buscar(params)
        try:
            serializado = json.dumps({"g": geracao, "r": resultado}, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as erro:
            log.warning("Resultado não serializável; não será guardado em cache: %s", erro)
            return (resultado, {"cache": "BYPASS", "ttl": None}) if detalhado else resultado
        try:
            self.r.set(chave, serializado, ex=ttl)
            self._contar("miss")
        except self._exc as erro:
            log.warning("Falha ao gravar no Redis: %s", erro)
            self._contar("erro")
            return (resultado, {"cache": "BYPASS", "ttl": None}) if detalhado else resultado
        return (resultado, {"cache": "MISS", "ttl": ttl}) if detalhado else resultado

    def _sem_cache(self, params, buscar, detalhado, erro):
        log.warning("Redis indisponível; consulta executada sem cache: %s", erro)
        resultado = buscar(params)
        self._contar("erro")
        return (resultado, {"cache": "BYPASS", "ttl": None}) if detalhado else resultado

    # ---- invalidação ----------------------------------------------------------------
    def invalidar(self) -> int:
        """Invalida TODAS as consultas em cache (O(1)). Devolve a nova geração."""
        return int(self.r.incr(f"{self.p}:geracao"))

    def limpar(self) -> int:
        """Apaga fisicamente as chaves de consulta (SCAN). Devolve quantas removeu."""
        total = 0
        for chave in list(self.r.scan_iter(match=f"{self.p}:q:*")):
            total += int(self.r.delete(chave))
        return total

    # ---- métricas (para o relatório e o vídeo) ----------------------------------------
    def _contar(self, evento: str) -> None:
        try:
            self.r.incr(f"{self.p}:stats:{evento}")
        except self._exc:
            pass

    def stats(self) -> dict[str, Any]:
        def ler(nome: str) -> int:
            valor = self.r.get(f"{self.p}:stats:{nome}")
            return int(valor) if valor else 0

        hits, misses, erros = ler("hit"), ler("miss"), ler("erro")
        consultas = hits + misses
        return {
            "hits": hits,
            "misses": misses,
            "erros_redis": erros,
            "taxa_acerto": round(hits / consultas, 4) if consultas else None,
            "geracao": int(self.r.get(self._k_geracao) or 0),
            "ttl_padrao": self.ttl,
        }

    def zerar_stats(self) -> None:
        for nome in ("hit", "miss", "erro"):
            self.r.delete(f"{self.p}:stats:{nome}")
