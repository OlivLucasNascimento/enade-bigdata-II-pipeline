from copy import deepcopy

import pytest

from enade_api.autenticacao import UsuarioAutenticado
from enade_api.seguranca import proteger_gabaritos


@pytest.fixture
def dados():
    return {
        "resultados": [
            {
                "id": "questao-teste",
                "gabarito": "D",
                "alternativas": [
                    {"letra": "A", "texto": "Alternativa A"},
                    {"letra": "D", "texto": "Alternativa D"},
                ],
                "origem": {
                    "pdf_url": "prova.pdf",
                    "gabarito_pdf_url": "gabarito.pdf",
                    "gabarito_pdf_sha256": "hash-teste",
                    "gabarito_pagina": 1,
                },
            }
        ]
    }


def test_estudante_nao_recebe_gabarito(dados):
    usuario = UsuarioAutenticado("estudante", "estudante")
    resultado = proteger_gabaritos(dados, usuario)

    assert "gabarito" not in resultado["resultados"][0]


def test_professor_recebe_gabarito(dados):
    usuario = UsuarioAutenticado("professor", "professor")
    resultado = proteger_gabaritos(dados, usuario)

    assert resultado["resultados"][0]["gabarito"] == "D"


def test_estudante_mantem_alternativas(dados):
    usuario = UsuarioAutenticado("estudante", "estudante")
    resultado = proteger_gabaritos(dados, usuario)

    assert resultado["resultados"][0]["alternativas"] == (
        dados["resultados"][0]["alternativas"]
    )


def test_estudante_nao_recebe_pdf_gabarito(dados):
    usuario = UsuarioAutenticado("estudante", "estudante")
    resultado = proteger_gabaritos(dados, usuario)
    origem = resultado["resultados"][0]["origem"]

    assert "gabarito_pdf_url" not in origem
    assert "gabarito_pdf_sha256" not in origem
    assert "gabarito_pagina" not in origem
    assert origem["pdf_url"] == "prova.pdf"


def test_protecao_nao_modifica_dados_originais(dados):
    original = deepcopy(dados)
    usuario = UsuarioAutenticado("estudante", "estudante")

    proteger_gabaritos(dados, usuario)

    assert dados == original


def test_gabarito_interdisciplinar():
    usuario = UsuarioAutenticado("estudante", "estudante")

    dados = {
        "cursos": [
            {
                "curso": "Agronomia",
                "exemplos": [{"gabarito": "B"}],
            }
        ]
    }

    resultado = proteger_gabaritos(dados, usuario)

    assert "gabarito" not in resultado["cursos"][0]["exemplos"][0]
