import time

import pytest

from enade_cliente.cache import CacheConsultas, normalizar_params

PREF = "teste:cache"


def novo(redis_cli, **kw):
    return CacheConsultas(redis_cli, prefixo=PREF, **kw)


class Contador:
    """Busca falsa: conta quantas vezes foi chamada."""

    def __init__(self):
        self.chamadas = 0

    def __call__(self, params):
        self.chamadas += 1
        return {"total": 1, "resultados": [{"id": "x", "enunciado": "cálculo é útil"}], "n": self.chamadas}


# ---- normalização (não precisa de Redis) -------------------------------------------------
def test_normalizar_equivalentes_geram_mesma_forma():
    a = normalizar_params({"q": "  Banco   de DADOS ", "curso": "Agronomia", "ano": 2023, "tipo": None, "area": ""})
    b = normalizar_params({"ano": 2023, "curso": "Agronomia", "q": "banco de dados"})
    assert a == b == {"q": "banco de dados", "curso": "Agronomia", "ano": 2023}


def test_normalizar_nao_mistura_maiusculas_em_filtros_keyword():
    assert normalizar_params({"curso": "Agronomia"}) != normalizar_params({"curso": "agronomia"})


def test_normalizar_ordena_listas_e_remove_padroes():
    a = normalizar_params({"curso": ["B", "A"], "pagina": 1}, padroes={"pagina": 1})
    b = normalizar_params({"curso": ["A", "B"]}, padroes={"pagina": 1})
    assert a == b == {"curso": ["A", "B"]}


# ---- comportamento com Redis ---------------------------------------------------------
def test_miss_depois_hit_chama_busca_uma_vez(redis_cli):
    cache, busca = novo(redis_cli), Contador()
    r1 = cache.obter_ou_buscar({"q": "solo"}, busca)
    r2 = cache.obter_ou_buscar({"q": " SOLO "}, busca)  # equivalente
    assert busca.chamadas == 1
    assert r1 == r2
    assert r2["resultados"][0]["enunciado"] == "cálculo é útil"  # acentos intactos
    s = cache.stats()
    assert (s["hits"], s["misses"], s["taxa_acerto"]) == (1, 1, 0.5)


def test_parametros_diferentes_nao_compartilham_entrada(redis_cli):
    cache, busca = novo(redis_cli), Contador()
    cache.obter_ou_buscar({"q": "solo", "pagina": 1}, busca)
    cache.obter_ou_buscar({"q": "solo", "pagina": 2}, busca)
    assert busca.chamadas == 2


def test_detalhado_informa_miss_hit_e_ttl(redis_cli):
    cache, busca = novo(redis_cli, ttl=120), Contador()
    _, i1 = cache.obter_ou_buscar({"q": "a"}, busca, detalhado=True)
    _, i2 = cache.obter_ou_buscar({"q": "a"}, busca, detalhado=True)
    _, i3 = cache.obter_ou_buscar({"q": "a"}, busca, detalhado=True, com_ttl=True)
    assert i1 == {"cache": "MISS", "ttl": 120}
    assert i2 == {"cache": "HIT", "ttl": None}  # sem com_ttl não gasta uma ida extra ao Redis
    assert i3["cache"] == "HIT" and 0 < i3["ttl"] <= 120


def test_ttl_definido_na_chave(redis_cli):
    cache = novo(redis_cli, ttl=300)
    cache.obter_ou_buscar({"q": "a"}, Contador())
    assert 0 < redis_cli.ttl(cache.chave({"q": "a"})) <= 300


def test_entrada_expira_e_vira_miss(redis_cli):
    cache, busca = novo(redis_cli, ttl=1), Contador()
    cache.obter_ou_buscar({"q": "a"}, busca)
    time.sleep(1.3)
    cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 2


def test_invalidar_forca_nova_busca(redis_cli):
    cache, busca = novo(redis_cli), Contador()
    cache.obter_ou_buscar({"q": "a"}, busca)
    cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 1
    assert cache.invalidar() == 1
    cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 2
    assert cache.stats()["geracao"] == 1


def test_limpar_remove_so_chaves_de_consulta(redis_cli):
    cache, busca = novo(redis_cli), Contador()
    for termo in ("a", "b", "c"):
        cache.obter_ou_buscar({"q": termo}, busca)
    assert cache.limpar() == 3
    assert cache.stats()["misses"] == 3  # contadores preservados
    cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 4


def test_erro_na_busca_propaga_e_nao_e_guardado(redis_cli):
    cache = novo(redis_cli)

    def quebra(_):
        raise RuntimeError("ES fora")

    with pytest.raises(RuntimeError):
        cache.obter_ou_buscar({"q": "a"}, quebra)
    busca = Contador()
    cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 1  # nada tinha ficado guardado


def test_resultado_nao_serializavel_nao_derruba(redis_cli):
    cache = novo(redis_cli)
    r, info = cache.obter_ou_buscar({"q": "a"}, lambda p: {"x": {1, 2}}, detalhado=True)
    assert r == {"x": {1, 2}} and info["cache"] == "BYPASS"


def test_redis_indisponivel_degrada_para_busca_direta():
    class Quebrado:
        def __getattr__(self, nome):
            def falha(*a, **k):
                raise ConnectionError("Redis fora do ar")
            return falha

    cache, busca = CacheConsultas(Quebrado(), prefixo=PREF), Contador()
    r, info = cache.obter_ou_buscar({"q": "a"}, busca, detalhado=True)
    assert busca.chamadas == 1 and info["cache"] == "BYPASS" and r["total"] == 1


def test_ttl_invalido():
    with pytest.raises(ValueError):
        CacheConsultas(object(), ttl=0)


def test_entrada_de_geracao_antiga_e_ignorada(redis_cli):
    """Resultado gravado por uma busca que começou antes de invalidar() não pode ser servido."""
    import json

    cache, busca = novo(redis_cli), Contador()
    redis_cli.set(cache.chave({"q": "a"}), json.dumps({"g": 0, "r": {"velho": True}}), ex=60)
    cache.invalidar()  # geração passa a 1
    r = cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 1 and "velho" not in r


def test_entrada_corrompida_vira_miss(redis_cli):
    cache, busca = novo(redis_cli), Contador()
    redis_cli.set(cache.chave({"q": "a"}), "isto não é json", ex=60)
    cache.obter_ou_buscar({"q": "a"}, busca)
    cache.obter_ou_buscar({"q": "a"}, busca)
    assert busca.chamadas == 1  # a 2ª já veio do cache regravado
