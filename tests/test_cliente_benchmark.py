"""Valida a lógica de medição do benchmark (sem Elasticsearch): fonte lenta simulada + cache real."""
import importlib.util
import time
from pathlib import Path

from enade_cliente.cache import CacheConsultas

spec = importlib.util.spec_from_file_location("benchmark_cache", Path(__file__).parent.parent / "scripts" / "benchmark_cache.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_sequencia_e_deterministica_e_repete_cada_consulta():
    cs = [{"q": "a"}, {"q": "b"}]
    s1, s2 = bench.sequencia(cs, 5, 1), bench.sequencia(cs, 5, 1)
    assert s1 == s2 and len(s1) == 10 and s1.count({"q": "a"}) == 5


def test_comparar_com_cache_acerta_tudo_apos_primeiro_acesso(redis_cli):
    def fonte_lenta(params):
        time.sleep(0.03)
        return {"q": params["q"]}

    cache = CacheConsultas(redis_cli, prefixo="teste:bench", ttl=60)
    consultas = [{"q": "a"}, {"q": "b"}, {"q": "c"}]
    r = bench.comparar(fonte_lenta, consultas, repeticoes=10, semente=7, cache=cache)
    st = r["com_cache"]["stats_cache"]
    assert (st["misses"], st["hits"]) == (3, 27)  # 1 miss por consulta distinta
    assert r["com_cache"]["por_origem"]["MISS"]["n"] == 3 and r["com_cache"]["por_origem"]["HIT"]["n"] == 27
    assert r["sem_cache"]["consultas"] == r["com_cache"]["consultas"] == 30
    # Fonte de 30 ms: o cache só precisa ser mais rápido que ela (margem larga, para não
    # depender da latência do Redis da máquina). O desempenho real é medido pelo script.
    assert r["speedup_media"] > 1.0
    assert "Speedup" in bench.tabela(r)
    cache.limpar()
    for k in list(redis_cli.scan_iter(match="teste:bench:*")):
        redis_cli.delete(k)
