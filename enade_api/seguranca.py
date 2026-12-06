from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from enade_api.autenticacao import (
    ErroLDAP,
    UsuarioAutenticado,
    autenticar_usuario,
)


security = HTTPBasic(auto_error=False)


def obter_usuario_atual(
    request: Request,
    credenciais: HTTPBasicCredentials | None = Depends(security),
) -> UsuarioAutenticado:

    if credenciais is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticacao obrigatoria.",
            headers={"WWW-Authenticate": "Basic"},
        )

    try:
        usuario = autenticar_usuario(
            credenciais.username,
            credenciais.password,
        )

    except ErroLDAP:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servico de autenticacao indisponivel.",
        )

    if usuario is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciais invalidas.",
            headers={"WWW-Authenticate": "Basic"},
        )

    request.state.usuario = usuario
    return usuario


def exigir_perfis(*perfis_permitidos: str):

    def verificar_permissao(
        usuario: UsuarioAutenticado = Depends(obter_usuario_atual),
    ) -> UsuarioAutenticado:

        if usuario.perfil not in perfis_permitidos:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado para este perfil.",
            )

        return usuario

    return verificar_permissao


exigir_estudante_ou_professor = exigir_perfis(
    "estudante",
    "professor",
)

exigir_professor = exigir_perfis("professor")

def proteger_gabaritos(dados, usuario: UsuarioAutenticado):
    """Remove gabaritos das respostas destinadas a estudantes."""

    if usuario.perfil == "professor":
        return dados

    campos_restritos = {
        "gabarito",
        "gabarito_pdf_url",
        "gabarito_pdf_sha256",
        "gabarito_pagina",
    }

    def filtrar(valor):
        if isinstance(valor, dict):
            return {
                chave: filtrar(conteudo)
                for chave, conteudo in valor.items()
                if chave not in campos_restritos
            }

        if isinstance(valor, list):
            return [filtrar(item) for item in valor]

        return valor

    return filtrar(dados)