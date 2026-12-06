import pytest

from fastapi.testclient import TestClient

from enade_api.main import app, get_es
from enade_api import seguranca
from enade_api.autenticacao import UsuarioAutenticado, ErroLDAP


client = TestClient(app)


class FakeES:

    def __init__(self):
        self.chamadas = []

    def search(self, **kwargs):
        self.chamadas.append(kwargs)
        return {
            "took": 1,
            "hits": {
                "total": {"value": 0, "relation": "eq"},
                "hits": [],
            },
        }

    def count(self, **kwargs):
        return {"count": 280}


@pytest.fixture(autouse=True)
def configurar_testes(monkeypatch):

    fake = FakeES()

    def autenticar(username, password):
        if password != "senha_teste":
            return None

        if username in ("estudante", "professor"):
            return UsuarioAutenticado(
                username=username,
                perfil=username,
            )

        return None

    monkeypatch.setattr(
        seguranca,
        "autenticar_usuario",
        autenticar,
    )

    app.dependency_overrides[get_es] = lambda: fake

    yield fake

    app.dependency_overrides.clear()


@pytest.mark.parametrize("rota", [
    "/questoes",
    "/busca?q=solo",
    "/busca/interdisciplinar?q=solo",
    "/estatisticas",
    "/filtros",
    "/questoes/" + "a" * 64,
])
def test_rotas_protegidas_sem_autenticacao(rota):
    resposta = client.get(rota)

    assert resposta.status_code == 401
    assert resposta.headers["WWW-Authenticate"] == "Basic"
    assert resposta.json()["erro"]["codigo"] == "nao_autenticado"


def test_credenciais_invalidas():
    resposta = client.get(
        "/questoes",
        auth=("estudante", "incorreta"),
    )

    assert resposta.status_code == 401
    assert resposta.json()["erro"]["codigo"] == "nao_autenticado"


def test_estudante_acessa_busca():
    resposta = client.get(
        "/busca",
        params={"q": "solo"},
        auth=("estudante", "senha_teste"),
    )

    assert resposta.status_code == 200


def test_professor_acessa_busca():
    resposta = client.get(
        "/busca",
        params={"q": "solo"},
        auth=("professor", "senha_teste"),
    )

    assert resposta.status_code == 200


def test_estudante_recebe_403(configurar_testes):
    resposta = client.get(
        "/estatisticas",
        auth=("estudante", "senha_teste"),
    )

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "acesso_negado"
    assert configurar_testes.chamadas == []


def test_saude_permanece_publica():
    resposta = client.get("/saude")

    assert resposta.status_code == 200


def test_ldap_indisponivel(monkeypatch):

    def falha_ldap(username, password):
        raise ErroLDAP("LDAP indisponivel")

    monkeypatch.setattr(
        seguranca,
        "autenticar_usuario",
        falha_ldap,
    )

    resposta = client.get(
        "/questoes",
        auth=("professor", "senha_teste"),
    )

    assert resposta.status_code == 503
    assert resposta.json()["erro"]["codigo"] == "servico_indisponivel"

@pytest.mark.parametrize("perfil", ["estudante", "professor"])
@pytest.mark.parametrize("rota", [
    "/questoes",
    "/busca?q=solo",
    "/busca/interdisciplinar?q=solo",
    "/questoes/" + "a" * 64,
])
def test_gabarito_por_perfil(monkeypatch, perfil, rota):
    from enade_api import servicos

    questao = {
        "id": "a" * 64,
        "ano": 2023,
        "area": "Agronomia",
        "curso": "Agronomia",
        "tipo_formacao": "CE",
        "numero_questao": 3,
        "tipo_questao": "objetiva",
        "gabarito": "D",
        "enunciado": "Questao de teste sobre solo.",
        "alternativas": [
            {"letra": "A", "texto": "Alternativa A"},
            {"letra": "D", "texto": "Alternativa D"},
        ],
    }

    consulta = {
        "ordenar": "relevancia",
        "ordem": "desc",
    }

    monkeypatch.setattr(
        servicos,
        "buscar",
        lambda *args, **kwargs: {
            "consulta": consulta,
            "paginacao": {
                "pagina": 1,
                "tamanho": 10,
                "total": 1,
                "total_paginas": 1,
                "tem_anterior": False,
                "tem_proxima": False,
            },
            "resultados": [questao],
            "tempo_ms": 1,
        },
    )

    monkeypatch.setattr(
        servicos,
        "interdisciplinar",
        lambda *args, **kwargs: {
            "consulta": consulta,
            "total_questoes": 1,
            "numero_cursos": 1,
            "interdisciplinar": False,
            "cursos": [{
                "curso": "Agronomia",
                "total": 1,
                "exemplos": [questao],
            }],
            "tempo_ms": 1,
        },
    )

    monkeypatch.setattr(
        servicos,
        "detalhe",
        lambda *args, **kwargs: questao,
    )

    resposta = client.get(
        rota,
        auth=(perfil, "senha_teste"),
    )

    assert resposta.status_code == 200

    dados = resposta.json()

    if rota.startswith("/busca/interdisciplinar"):
        item = dados["cursos"][0]["exemplos"][0]
    elif rota.startswith("/questoes/"):
        item = dados
        assert len(item["alternativas"]) == 2
    else:
        item = dados["resultados"][0]

    if perfil == "estudante":
        assert "gabarito" not in item
    else:
        assert item["gabarito"] == "D"

    assert questao["gabarito"] == "D"
