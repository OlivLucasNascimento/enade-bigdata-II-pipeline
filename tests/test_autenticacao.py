from unittest.mock import MagicMock

import pytest
from ldap3.core.exceptions import LDAPException

from enade_api import autenticacao


@pytest.fixture
def ldap_simulado(monkeypatch):
    monkeypatch.setattr(
        autenticacao,
        "Tls",
        MagicMock(),
    )

    conexao = MagicMock()

    conexao.bind.return_value = True
    conexao.result = {"result": 0}

    monkeypatch.setattr(
        autenticacao,
        "Server",
        MagicMock(),
    )

    monkeypatch.setattr(
        autenticacao,
        "Connection",
        MagicMock(return_value=conexao),
    )

    return conexao


def configurar_grupos(conexao, estudante, professor):
    resultados = iter([estudante, professor])

    def comparar(*args, **kwargs):
        pertence = next(resultados)
        conexao.result = {
            "result": 6 if pertence else 5
        }
        return pertence

    conexao.compare.side_effect = comparar


def test_autenticar_estudante(ldap_simulado):
    configurar_grupos(ldap_simulado, True, False)

    usuario = autenticacao.autenticar_usuario(
        "estudante", "senha_teste"
    )

    assert usuario.username == "estudante"
    assert usuario.perfil == "estudante"

    ldap_simulado.unbind.assert_called_once()


def test_autenticar_professor(ldap_simulado):
    configurar_grupos(ldap_simulado, False, True)

    usuario = autenticacao.autenticar_usuario(
        "professor", "senha_teste"
    )

    assert usuario.username == "professor"
    assert usuario.perfil == "professor"

    ldap_simulado.unbind.assert_called_once()


def test_senha_incorreta(ldap_simulado):
    ldap_simulado.bind.return_value = False
    ldap_simulado.result = {"result": 49}

    usuario = autenticacao.autenticar_usuario(
        "estudante", "incorreta"
    )

    assert usuario is None

    ldap_simulado.compare.assert_not_called()
    ldap_simulado.unbind.assert_called_once()


@pytest.mark.parametrize("username,password", [
    ("", "senha_teste"),
    ("estudante", ""),
    ("", ""),
])
def test_credenciais_vazias(
    ldap_simulado, username, password
):
    assert autenticacao.autenticar_usuario(
        username, password
    ) is None

    ldap_simulado.bind.assert_not_called()


@pytest.mark.parametrize("username", [
    "*",
    "usuario,dc=local",
    "usuario(admin)",
    "usuario=admin",
])
def test_username_invalido(ldap_simulado, username):
    assert autenticacao.autenticar_usuario(
        username, "senha_teste"
    ) is None

    ldap_simulado.bind.assert_not_called()


def test_usuario_sem_perfil(ldap_simulado):
    configurar_grupos(ldap_simulado, False, False)

    assert autenticacao.autenticar_usuario(
        "usuario", "senha_teste"
    ) is None


def test_usuario_com_dois_perfis(ldap_simulado):
    configurar_grupos(ldap_simulado, True, True)

    assert autenticacao.autenticar_usuario(
        "usuario", "senha_teste"
    ) is None


def test_ldap_indisponivel(ldap_simulado):
    ldap_simulado.bind.side_effect = LDAPException(
        "Servico indisponivel"
    )

    with pytest.raises(autenticacao.ErroLDAP):
        autenticacao.autenticar_usuario(
            "estudante", "senha_teste"
        )

    ldap_simulado.unbind.assert_called_once()


def test_erro_na_consulta_de_grupos(ldap_simulado):
    ldap_simulado.compare.return_value = False
    ldap_simulado.result = {"result": 32}

    with pytest.raises(autenticacao.ErroLDAP):
        autenticacao.autenticar_usuario(
            "estudante", "senha_teste"
        )

    ldap_simulado.unbind.assert_called_once()