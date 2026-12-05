"""Testa as rotas do carrinho/exportação. Requer: pip install fastapi httpx (ver requirements-cliente.txt)."""
import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from enade_cliente.busca_demo import buscar_por_ids  # noqa: E402
from enade_cliente.carrinho import Carrinho  # noqa: E402
from enade_cliente.router_cliente import criar_router  # noqa: E402

Q1, Q2, Q3 = "1" * 64, "2" * 64, "3" * 64
DADOS = [{"id": i, "ano": 2023, "curso": "Agronomia", "area": "Agronomia", "tipo_questao": "objetiva",
          "numero_questao": n, "enunciado": f"Enunciado {n} com acentuação", "alternativas": [{"letra": "A", "texto": "x"}],
          "gabarito": "A", "pendente_revisao": True, "midias": []} for n, i in enumerate((Q1, Q2, Q3), 1)]


@pytest.fixture
def cliente(redis_cli):
    app = FastAPI()
    carrinho = Carrinho(redis_cli, prefixo="teste:carrinho", max_itens=2)
    app.include_router(criar_router(carrinho, lambda ids: buscar_por_ids(DADOS, list(ids))))
    return TestClient(app)


def test_fluxo_completo_com_cookie_de_sessao(cliente):
    assert cliente.get("/api/carrinho").json() == {"total": 0, "ids": [], "questoes": []}
    assert "enade_sid" in cliente.cookies
    assert cliente.post(f"/api/carrinho/{Q2}").json() == {"adicionada": True, "total": 1}
    assert cliente.post(f"/api/carrinho/{Q1}").json()["total"] == 2
    assert cliente.post(f"/api/carrinho/{Q1}").json()["adicionada"] is False
    lista = cliente.get("/api/carrinho").json()
    assert lista["ids"] == [Q2, Q1] and [q["numero_questao"] for q in lista["questoes"]] == [2, 1]
    assert cliente.delete(f"/api/carrinho/{Q2}").json() == {"removida": True, "total": 1}
    assert cliente.delete("/api/carrinho").json() == {"total": 0}


def test_sessoes_diferentes_nao_se_misturam(cliente, redis_cli):
    cliente.post(f"/api/carrinho/{Q1}")
    outro = TestClient(cliente.app)
    assert outro.get("/api/carrinho").json()["total"] == 0


def test_erros_http(cliente):
    assert cliente.post("/api/carrinho/nao-e-um-id").status_code == 422
    cliente.post(f"/api/carrinho/{Q1}")
    cliente.post(f"/api/carrinho/{Q2}")
    assert cliente.post(f"/api/carrinho/{Q3}").status_code == 409  # limite de 2 itens
    assert cliente.get("/api/carrinho/exportar?formato=xml").status_code == 422


def test_cookie_forjado_nao_vira_chave_do_redis(cliente):
    cliente.cookies.set("enade_sid", "../../outra:chave")
    assert cliente.get("/api/carrinho").status_code == 200  # sid inválido é substituído por um novo


def test_exportar_json_e_pdf(cliente):
    assert cliente.get("/api/carrinho/exportar?formato=json").status_code == 409  # vazia
    cliente.post(f"/api/carrinho/{Q1}")
    r = cliente.get("/api/carrinho/exportar?formato=json")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert json.loads(r.content)["total"] == 1
    p = cliente.get("/api/carrinho/exportar?formato=pdf")
    assert p.status_code == 200 and p.content[:5] == b"%PDF-" and p.headers["content-type"] == "application/pdf"
