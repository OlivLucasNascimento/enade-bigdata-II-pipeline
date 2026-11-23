"""Benchmark de consultas COM e SEM cache Redis (RF18; item 9 do Integrante 2).

Mesma sequência de consultas executada duas vezes:
  1. sem cache: toda consulta vai à fonte;
  2. com cache: CacheConsultas.obter_ou_buscar (primeiro acesso = MISS, repetições = HIT).

Fontes:
  --fonte jsonl  busca simulada em memória (enade_cliente.busca_demo): serve para validar o script;
  --fonte es     consulta real ao Elasticsearch (índice v4): USE ESTA para os números do relatório.

Exemplos (PowerShell, na raiz do clone, com `docker compose up -d` ativo):
    py scripts\\benchmark_cache.py --fonte es --indice enade-questoes-v4 --repeticoes 30
    py scripts\\benchmark_cache.py --fonte jsonl --repeticoes 30

A consulta ``buscar_es`` abaixo é uma referência simples (multi_match + filtros + highlight +
agregações). Quando a API do Integrante 1 existir, troque-a por uma chamada à API (função com a
mesma assinatura ``buscar(params) -> dict``) para medir o caminho completo.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from enade_cliente.busca_demo import busca_simples, carregar_jsonl  # noqa: E402
from enade_cliente.cache import CacheConsultas  # noqa: E402

TERMOS = ["solo", "cidade", "saúde", "sustentabilidade", "planejamento urbano", "água", "clima",
          "tecnologia", "educação", "meio ambiente"]


def montar_consultas(anos: list[int]) -> list[dict]:
    consultas = [{"q": t} for t in TERMOS]
    for a in anos:
        consultas += [{"q": t, "ano": a} for t in TERMOS[:5]]
    return consultas


def sequencia(consultas: list[dict], repeticoes: int, semente: int) -> list[dict]:
    seq = [c for c in consultas for _ in range(repeticoes)]
    random.Random(semente).shuffle(seq)
    return seq


def medir(buscar, seq: list[dict], cache: CacheConsultas | None = None) -> dict:
    """Executa ``seq`` e devolve estatísticas de latência em ms."""
    tempos, por_origem = [], {"HIT": [], "MISS": [], "BYPASS": [], "SEM_CACHE": []}
    inicio = time.perf_counter()
    for params in seq:
        t0 = time.perf_counter()
        if cache is None:
            buscar(params)
            origem = "SEM_CACHE"
        else:
            _, info = cache.obter_ou_buscar(params, buscar, detalhado=True)
            origem = info["cache"]
        ms = (time.perf_counter() - t0) * 1000
        tempos.append(ms)
        por_origem[origem].append(ms)
    total_s = time.perf_counter() - inicio
    return {"consultas": len(seq), "tempo_total_s": round(total_s, 4), **resumo(tempos),
            "por_origem": {k: {"n": len(v), **resumo(v)} for k, v in por_origem.items() if v}}


def resumo(valores: list[float]) -> dict:
    if not valores:
        return {}
    ordenado = sorted(valores)
    p95 = ordenado[min(len(ordenado) - 1, int(0.95 * len(ordenado)))]
    return {"media_ms": round(statistics.mean(valores), 3), "mediana_ms": round(statistics.median(valores), 3),
            "p95_ms": round(p95, 3), "max_ms": round(max(valores), 3)}


def comparar(buscar, consultas, repeticoes, semente, cache: CacheConsultas) -> dict:
    seq = sequencia(consultas, repeticoes, semente)
    for params in consultas[:3]:  # aquecimento da fonte (conexões, JIT) fora da medição
        buscar(params)
    sem = medir(buscar, seq)
    cache.invalidar()
    cache.limpar()
    cache.zerar_stats()
    com = medir(buscar, seq, cache)
    com["stats_cache"] = cache.stats()
    ganho = sem["media_ms"] / com["media_ms"] if com.get("media_ms") else None
    return {"consultas_distintas": len(consultas), "repeticoes_por_consulta": repeticoes,
            "sem_cache": sem, "com_cache": com,
            "speedup_media": round(ganho, 2) if ganho else None,
            "reducao_tempo_total_pct": round(100 * (1 - com["tempo_total_s"] / sem["tempo_total_s"]), 1)
            if sem["tempo_total_s"] else None}


def buscar_es(es, indice: str):
    def buscar(p: dict) -> dict:
        consulta: dict = {"match_all": {}}
        if p.get("q"):
            consulta = {"multi_match": {"query": p["q"], "fields": ["enunciado", "texto_base", "alternativas.texto", "curso.texto^2"]}}
        filtros = [{"term": {k: p[k]}} for k in ("curso", "area", "tipo_questao") if p.get(k)]
        if p.get("ano"):
            filtros.append({"term": {"ano": int(p["ano"])}})
        resp = es.search(
            index=indice, size=10,
            query={"bool": {"must": [consulta], "filter": filtros}},
            highlight={"fields": {"enunciado": {}}},
            aggs={"por_curso": {"terms": {"field": "curso"}}, "por_ano": {"terms": {"field": "ano"}},
                  "por_area": {"terms": {"field": "area"}}},
        )
        return resp.body if hasattr(resp, "body") else dict(resp)
    return buscar


def tabela(r: dict) -> str:
    s, c = r["sem_cache"], r["com_cache"]
    linhas = ["| Modo | Consultas | Média (ms) | Mediana (ms) | P95 (ms) | Tempo total (s) |", "|---|---|---|---|---|---|"]
    for nome, d in (("Sem cache", s), ("Com cache", c)):
        linhas.append(f"| {nome} | {d['consultas']} | {d['media_ms']} | {d['mediana_ms']} | {d['p95_ms']} | {d['tempo_total_s']} |")
    st = c["stats_cache"]
    linhas.append(f"\nSpeedup (média): {r['speedup_media']}x · redução do tempo total: {r['reducao_tempo_total_pct']}% · "
                  f"acertos: {st['hits']} · erros de cache: {st['misses']} · taxa de acerto: {st['taxa_acerto']}")
    return "\n".join(linhas)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fonte", choices=["jsonl", "es"], default="jsonl")
    ap.add_argument("--arquivo", default="evidencias/A3_questoes_com_midias.jsonl")
    ap.add_argument("--es-url", default=None, help="padrão: ELASTICSEARCH_URL ou http://localhost:9200")
    ap.add_argument("--indice", default="enade-questoes-v4")
    ap.add_argument("--redis-url", default=None, help="padrão: REDIS_URL")
    ap.add_argument("--repeticoes", type=int, default=30)
    ap.add_argument("--ttl", type=int, default=300)
    ap.add_argument("--anos", default="2017,2021,2023")
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--saida", default="evidencias/B_benchmark_cache.json")
    a = ap.parse_args()

    import os
    from enade_cliente.redis_cliente import conectar

    redis = conectar(a.redis_url)
    redis.ping()
    if a.fonte == "es":
        from elasticsearch import Elasticsearch

        url_es = a.es_url or os.environ.get("ELASTICSEARCH_URL", "http://localhost:9200")
        es = Elasticsearch(url_es)
        try:
            n_docs = es.count(index=a.indice)["count"]
        except Exception as erro:  # índice ausente ou Elasticsearch fora do ar
            from elasticsearch import NotFoundError

            if isinstance(erro, NotFoundError):
                sys.exit(f"O índice '{a.indice}' não existe em {url_es}. Ele é criado por "
                         "scripts/indexar_v4_rf04.py (precisa da pasta data/ do projeto original). "
                         "Para ensaiar com a amostra de 80 questões: py scripts/carregar_amostra_es.py "
                         "e depois use --indice enade-questoes-amostra.")
            sys.exit(f"Não foi possível consultar o Elasticsearch em {url_es}: {erro}")
        buscar = buscar_es(es, a.indice)
        origem = {"fonte": "elasticsearch", "indice": a.indice, "documentos": n_docs}
        if n_docs != 280 or "amostra" in a.indice:
            origem["aviso"] = (f"O índice tem {n_docs} documentos (o v4 completo tem 280): "
                               "resultado de ensaio, não use como número final do relatório.")
            print("AVISO:", origem["aviso"])
    else:
        dados = carregar_jsonl(a.arquivo)
        buscar = lambda p: busca_simples(dados, p)  # noqa: E731
        origem = {"fonte": "jsonl_simulado", "arquivo": a.arquivo, "documentos": len(dados),
                  "aviso": "NÃO use estes números no relatório: a busca simulada não é o Elasticsearch."}

    cache = CacheConsultas(redis, prefixo="enade:bench", ttl=a.ttl)
    consultas = montar_consultas([int(x) for x in a.anos.split(",") if x])
    resultado = comparar(buscar, consultas, a.repeticoes, a.semente, cache)
    resultado = {"gerado_em": time.strftime("%Y-%m-%dT%H:%M:%S"), "origem": origem, "ttl_s": a.ttl, **resultado}

    destino = Path(a.saida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print(tabela(resultado))
    print(f"\nEvidência gravada em {destino}")


if __name__ == "__main__":
    main()
