
"""Testes das rotas do carrinho, exportação e controle de acesso."""

import json
import base64

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from enade_api.autenticacao import UsuarioAutenticado
from enade_api import seguranca
from enade_cliente.busca_demo import buscar_por_ids
from enade_cliente.carrinho import Carrinho
from enade_cliente.router_cliente import criar_router


Q1, Q2, Q3 = "1" * 64, "2" * 64, "3" * 64

DADOS = [
    {
        "id": i,
        "ano": 2023,
        "curso": "Agronomia",
        "area": "Agronomia",
        "tipo_questao": "objetiva",
        "numero_questao": n,
        "enunciado": f"Enunciado {n} com acentuação",
        "alternativas": [
            {"letra": "A", "texto": "x"}
        ],
        "gabarito": "A",
        "pendente_revisao": True,
        "midias": [],
    }
    for n, i in enumerate((Q1, Q2, Q3), 1)
]


# ==================================================
# FIXTURE COM AUTENTICAÇÃO LDAP SIMULADA
# ==================================================

@pytest.fixture
def cliente(redis_cli, monkeypatch):
    def autenticar_teste(username, password):
        usuarios = {
            "professor_teste": "professor",
            "estudante_teste": "estudante",
            "outro_estudante": "estudante",
        }

        if username not in usuarios or password != "teste":
            return None

        return UsuarioAutenticado(
            username=username,
            perfil=usuarios[username],
        )

    monkeypatch.setattr(
        seguranca,
        "autenticar_usuario",
        autenticar_teste,
    )

    app = FastAPI()

    carrinho = Carrinho(
        redis_cli,
        prefixo="teste:carrinho",
        max_itens=2,
    )

    app.include_router(
        criar_router(
            carrinho,
            lambda ids: buscar_por_ids(DADOS, list(ids)),
        )
    )

    return TestClient(
        app,
        headers={"Authorization": "Basic " + base64.b64encode("professor_teste:teste".encode()).decode()},
    )


# ==================================================
# TESTES FUNCIONAIS ORIGINAIS
# ==================================================

def test_fluxo_completo_com_cookie_de_sessao(cliente):
    assert cliente.get("/api/carrinho").json() == {
        "total": 0,
        "ids": [],
        "questoes": [],
    }

    assert "enade_sid" in cliente.cookies

    assert cliente.post(
        f"/api/carrinho/{Q2}"
    ).json() == {
        "adicionada": True,
        "total": 1,
    }

    assert cliente.post(
        f"/api/carrinho/{Q1}"
    ).json()["total"] == 2

    assert cliente.post(
        f"/api/carrinho/{Q1}"
    ).json()["adicionada"] is False

    lista = cliente.get("/api/carrinho").json()

    assert lista["ids"] == [Q2, Q1]

    assert [
        q["numero_questao"]
        for q in lista["questoes"]
    ] == [2, 1]

    assert cliente.delete(
        f"/api/carrinho/{Q2}"
    ).json() == {
        "removida": True,
        "total": 1,
    }

    assert cliente.delete(
        "/api/carrinho"
    ).json() == {"total": 0}


def test_sessoes_diferentes_nao_se_misturam(
    cliente, redis_cli
):
    cliente.post(f"/api/carrinho/{Q1}")

    outro = TestClient(
        cliente.app,
        headers={"Authorization": "Basic " + base64.b64encode("professor_teste:teste".encode()).decode()},
    )

    assert outro.get(
        "/api/carrinho"
    ).json()["total"] == 0


def test_erros_http(cliente):
    assert cliente.post(
        "/api/carrinho/nao-e-um-id"
    ).status_code == 422

    cliente.post(f"/api/carrinho/{Q1}")
    cliente.post(f"/api/carrinho/{Q2}")

    assert cliente.post(
        f"/api/carrinho/{Q3}"
    ).status_code == 409

    assert cliente.get(
        "/api/carrinho/exportar?formato=xml"
    ).status_code == 422


def test_cookie_forjado_nao_vira_chave_do_redis(cliente):
    cliente.cookies.set(
        "enade_sid",
        "../../outra:chave",
    )

    assert cliente.get(
        "/api/carrinho"
    ).status_code == 200


def test_exportar_json_e_pdf(cliente):
    assert cliente.get(
        "/api/carrinho/exportar?formato=json"
    ).status_code == 409

    cliente.post(f"/api/carrinho/{Q1}")

    r = cliente.get(
        "/api/carrinho/exportar?formato=json"
    )

    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    assert json.loads(r.content)["total"] == 1

    p = cliente.get(
        "/api/carrinho/exportar?formato=pdf"
    )

    assert p.status_code == 200
    assert p.content[:5] == b"%PDF-"
    assert p.headers["content-type"] == "application/pdf"


# ==================================================
# TESTES DE SEGURANÇA - RF23, RF24 E RF25
# ==================================================

@pytest.mark.parametrize(
    "metodo,rota",
    [
        ("GET", "/api/carrinho"),
        ("POST", f"/api/carrinho/{Q1}"),
        ("DELETE", f"/api/carrinho/{Q1}"),
        ("DELETE", "/api/carrinho"),
        ("GET", "/api/carrinho/exportar?formato=json"),
        ("GET", "/api/carrinho/exportar?formato=pdf"),
    ],
)
def test_carrinho_exige_autenticacao(
    cliente, metodo, rota
):
    anonimo = TestClient(cliente.app)

    resposta = anonimo.request(metodo, rota)

    assert resposta.status_code == 401
    assert "Basic" in resposta.headers["www-authenticate"]


def test_carrinho_credenciais_invalidas(cliente):
    invalido = TestClient(
        cliente.app,
        headers={"Authorization": "Basic " + base64.b64encode("usuario_inexistente:teste".encode()).decode()},
    )

    assert invalido.get(
        "/api/carrinho"
    ).status_code == 401


def test_estudante_carrinho_sem_gabarito(cliente):
    estudante = TestClient(
        cliente.app,
        headers={"Authorization": "Basic " + base64.b64encode("estudante_teste:teste".encode()).decode()},
    )

    assert estudante.post(
        f"/api/carrinho/{Q1}"
    ).status_code == 200

    resposta = estudante.get("/api/carrinho")

    assert resposta.status_code == 200

    dados = resposta.json()

    assert dados["total"] == 1
    assert dados["questoes"][0]["id"] == Q1
    assert "gabarito" not in dados["questoes"][0]


def test_professor_carrinho_com_gabarito(cliente):
    assert cliente.post(
        f"/api/carrinho/{Q1}"
    ).status_code == 200

    resposta = cliente.get("/api/carrinho")

    assert resposta.status_code == 200
    assert resposta.json()["questoes"][0]["gabarito"] == "A"


@pytest.mark.parametrize("formato", ["json", "pdf"])
def test_estudante_exportacao_proibida(cliente, formato):
    estudante = TestClient(
        cliente.app,
        headers={"Authorization": "Basic " + base64.b64encode("estudante_teste:teste".encode()).decode()},
    )

    assert estudante.post(
        f"/api/carrinho/{Q1}"
    ).status_code == 200

    resposta = estudante.get(
        f"/api/carrinho/exportar?formato={formato}"
    )

    assert resposta.status_code == 403


def test_usuarios_diferentes_com_mesmo_cookie(cliente):
    estudante = TestClient(
        cliente.app,
        headers={"Authorization": "Basic " + base64.b64encode("estudante_teste:teste".encode()).decode()},
    )

    assert estudante.post(
        f"/api/carrinho/{Q1}"
    ).status_code == 200

    sid = estudante.cookies.get("enade_sid")

    outro = TestClient(
        cliente.app,
        headers={"Authorization": "Basic " + base64.b64encode("outro_estudante:teste".encode()).decode()},
    )

    outro.cookies.set("enade_sid", sid)

    assert outro.get(
        "/api/carrinho"
    ).json()["total"] == 0

    assert outro.post(
        f"/api/carrinho/{Q2}"
    ).status_code == 200

    assert estudante.get(
        "/api/carrinho"
    ).json()["ids"] == [Q1]

    assert outro.get(
        "/api/carrinho"
    ).json()["ids"] == [Q2]


def test_questao_inexistente_nao_entra_no_carrinho(cliente):
    inexistente = "9" * 64

    resposta = cliente.post(
        f"/api/carrinho/{inexistente}"
    )

    assert resposta.status_code == 404

    assert cliente.get(
        "/api/carrinho"
    ).json()["total"] == 0
