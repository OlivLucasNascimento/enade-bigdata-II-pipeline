import time

import pytest

from enade_cliente.carrinho import Carrinho, CarrinhoCheio, IdInvalido, SessaoInvalida, novo_sid

PREF = "teste:carrinho"
Q1, Q2, Q3 = ("a" * 64, "b" * 64, "c" * 64)


def novo(redis_cli, **kw):
    return Carrinho(redis_cli, prefixo=PREF, **kw)


def test_adicionar_listar_mantem_ordem_e_ignora_duplicata(redis_cli):
    t = iter(range(1, 100))
    c, sid = novo(redis_cli, relogio=lambda: next(t)), novo_sid()
    assert c.adicionar(sid, Q2) is True
    assert c.adicionar(sid, Q1) is True
    assert c.adicionar(sid, Q2) is False  # repetida: não muda a ordem
    assert c.listar(sid) == [Q2, Q1]
    assert c.contar(sid) == 2


def test_remover_e_limpar(redis_cli):
    c, sid = novo(redis_cli), novo_sid()
    c.adicionar(sid, Q1)
    c.adicionar(sid, Q2)
    assert c.remover(sid, Q1) is True
    assert c.remover(sid, Q1) is False
    assert c.listar(sid) == [Q2]
    c.limpar(sid)
    assert c.listar(sid) == []


def test_selecao_recuperada_em_outra_instancia(redis_cli):
    """Simula 'navegar e voltar': outro objeto Carrinho, mesma sessão, vê a seleção."""
    sid = novo_sid()
    novo(redis_cli).adicionar(sid, Q1)
    assert novo(redis_cli).listar(sid) == [Q1]


def test_sessoes_sao_isoladas(redis_cli):
    c, s1, s2 = novo(redis_cli), novo_sid(), novo_sid()
    c.adicionar(s1, Q1)
    assert c.listar(s2) == []


def test_ttl_aplicado_e_renovado_a_cada_uso(redis_cli):
    c, sid = novo(redis_cli, ttl=100), novo_sid()
    c.adicionar(sid, Q1)
    assert 0 < c.ttl_restante(sid) <= 100
    redis_cli.expire(f"{PREF}:{sid}", 5)  # simula sessão quase expirando
    assert c.ttl_restante(sid) <= 5
    c.listar(sid)
    assert c.ttl_restante(sid) > 5
    redis_cli.expire(f"{PREF}:{sid}", 5)
    c.adicionar(sid, Q2)
    assert c.ttl_restante(sid) > 5
    redis_cli.expire(f"{PREF}:{sid}", 5)
    c.remover(sid, Q2)
    assert c.ttl_restante(sid) > 5


def test_sessao_expira_por_inatividade(redis_cli):
    c, sid = novo(redis_cli, ttl=1), novo_sid()
    c.adicionar(sid, Q1)
    time.sleep(1.3)
    assert c.listar(sid) == []


def test_limite_de_itens(redis_cli):
    c, sid = novo(redis_cli, max_itens=2), novo_sid()
    c.adicionar(sid, Q1)
    c.adicionar(sid, Q2)
    with pytest.raises(CarrinhoCheio):
        c.adicionar(sid, Q3)
    assert c.listar(sid) == [Q1, Q2]  # a terceira não ficou guardada
    assert c.adicionar(sid, Q1) is False  # repetida não conta como estouro


@pytest.mark.parametrize("sid", ["", "abc", "../../x", "A" * 32, "g" * 32, None])
def test_sid_invalido_e_recusado(redis_cli, sid):
    with pytest.raises(SessaoInvalida):
        novo(redis_cli).listar(sid)


@pytest.mark.parametrize("qid", ["", "123", "z" * 64, "A" * 64, "a" * 63, None])
def test_id_invalido_e_recusado(redis_cli, qid):
    with pytest.raises(IdInvalido):
        novo(redis_cli).adicionar(novo_sid(), qid)
