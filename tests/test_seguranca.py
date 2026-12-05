import pytest

from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from enade_api import seguranca
from enade_api.autenticacao import (
    UsuarioAutenticado,
    ErroLDAP,
)


app = FastAPI()


@app.get("/comum")
def rota_comum(
    usuario=Depends(
        seguranca.exigir_estudante_ou_professor
    ),
):
    return {"perfil": usuario.perfil}


@app.get("/professor")
def rota_professor(
    usuario=Depends(seguranca.exigir_professor),
):
    return {"perfil": usuario.perfil}


client = TestClient(app)


@pytest.fixture(autouse=True)
def simular_ldap(monkeypatch):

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


def test_acesso_sem_autenticacao():
    resposta = client.get("/comum")

    assert resposta.status_code == 401
    assert resposta.headers["WWW-Authenticate"] == "Basic"


def test_senha_incorreta():
    resposta = client.get(
        "/comum",
        auth=("estudante", "incorreta"),
    )

    assert resposta.status_code == 401


def test_usuario_inexistente():
    resposta = client.get(
        "/comum",
        auth=("inexistente", "senha_teste"),
    )

    assert resposta.status_code == 401


def test_estudante_acesso_permitido():
    resposta = client.get(
        "/comum",
        auth=("estudante", "senha_teste"),
    )

    assert resposta.status_code == 200
    assert resposta.json()["perfil"] == "estudante"


def test_professor_acesso_permitido():
    resposta = client.get(
        "/comum",
        auth=("professor", "senha_teste"),
    )

    assert resposta.status_code == 200
    assert resposta.json()["perfil"] == "professor"


def test_estudante_acesso_proibido():
    resposta = client.get(
        "/professor",
        auth=("estudante", "senha_teste"),
    )

    assert resposta.status_code == 403
    assert resposta.json()["detail"] == (
        "Acesso negado para este perfil."
    )


def test_professor_acesso_exclusivo():
    resposta = client.get(
        "/professor",
        auth=("professor", "senha_teste"),
    )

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
        "/comum",
        auth=("estudante", "senha_teste"),
    )

    assert resposta.status_code == 503