"""Rotas FastAPI do carrinho (RF19) e da exportação (RF21).

Como o Integrante 1 monta isto na API principal::

    from enade_cliente.redis_cliente import conectar
    from enade_cliente.carrinho import Carrinho
    from enade_cliente.router_cliente import criar_router, buscar_por_ids_es

    r = conectar()
    app.include_router(criar_router(
        Carrinho(r, ttl=3600),
        buscar_por_ids=buscar_por_ids_es(es, "enade-questoes-v4"),
        raiz_dados=Path(r"C:\\caminho\\do\\projeto"),   # pasta que contém data/midias
    ))

Rotas (todas sob /api/carrinho; a sessão vai no cookie ``enade_sid``, criado no 1º uso):

    GET    /api/carrinho                      lista (ids + dados das questões)
    POST   /api/carrinho/{id}                 adiciona
    DELETE /api/carrinho/{id}                 remove uma
    DELETE /api/carrinho                      esvazia
    GET    /api/carrinho/exportar?formato=json|pdf
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from enade_api.autenticacao import UsuarioAutenticado
from enade_api.seguranca import (
    exigir_estudante_ou_professor,
    exigir_professor,
    proteger_gabaritos,
)

from .carrinho import (
    Carrinho,
    CarrinhoCheio,
    IdInvalido,
    ID_RE,
    SID_RE,
    novo_sid,
)
from .exportacao import exportar_json, exportar_pdf, nome_arquivo
import hashlib

BuscarPorIds = Callable[[Sequence[str]], list[dict[str, Any]]]


def buscar_por_ids_es(es, indice: str) -> BuscarPorIds:
    """Função ``buscar_por_ids`` baseada no Elasticsearch (campo keyword ``id`` do mapping)."""

    def buscar(ids: Sequence[str]) -> list[dict[str, Any]]:
        if not ids:
            return []
        resp = es.search(index=indice, query={"terms": {"id": list(ids)}}, size=len(ids))
        por_id = {h["_source"]["id"]: h["_source"] for h in resp["hits"]["hits"]}
        return [por_id[i] for i in ids if i in por_id]  # preserva a ordem da lista

    return buscar


def criar_router(
    carrinho: Carrinho,
    buscar_por_ids: BuscarPorIds,
    *,
    raiz_dados: Path | str | None = None,
    cookie: str = "enade_sid",
    cookie_seguro: bool = False,
) -> APIRouter:
    """``cookie_seguro=True`` (flag Secure) só deve ser usado atrás de HTTPS."""
    router = APIRouter(prefix="/api/carrinho", tags=["Carrinho (Redis)"])

    def obter_sid(request: Request) -> str:
        sid = request.cookies.get(cookie)
        return sid if sid and SID_RE.match(sid) else novo_sid()

    def sid_usuario(sid: str, usuario: UsuarioAutenticado) -> str:
        identificador = f"{usuario.username}:{sid}"
        return hashlib.sha256(
            identificador.encode("utf-8")
        ).hexdigest()[:32]

    def gravar_cookie(resp: Response, sid: str) -> None:
        resp.set_cookie(cookie, sid, max_age=carrinho.ttl, httponly=True, samesite="lax",
                        secure=cookie_seguro, path="/")

    def com_redis(funcao):
        try:
            return funcao()
        except carrinho.excecoes:
            raise HTTPException(503, "Redis indisponível; tente novamente em instantes.")
        except IdInvalido as e:
            raise HTTPException(422, str(e))
        except CarrinhoCheio as e:
            raise HTTPException(409, str(e))


    @router.get("", summary="Lista a seleção da sessão")
    def listar(
        request: Request,
        response: Response,
        usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor),
    ):
        sid = obter_sid(request)
        chave = sid_usuario(sid, usuario)

        ids = com_redis(lambda: carrinho.listar(chave))
        gravar_cookie(response, sid)

        questoes = buscar_por_ids(ids) if ids else []
        questoes = proteger_gabaritos(questoes, usuario)

        return {
            "total": len(ids),
            "ids": ids,
            "questoes": questoes,
        }

    @router.get("/exportar", summary="Exporta a seleção em JSON ou PDF")
    def exportar(
        request: Request,
        formato: str = Query("json", pattern="^(json|pdf)$"),
        usuario: UsuarioAutenticado = Depends(exigir_professor),
    ):
        sid = obter_sid(request)
        chave = sid_usuario(sid, usuario)

        ids = com_redis(lambda: carrinho.listar(chave))

        if not ids:
            raise HTTPException(
                409,
                "A lista está vazia; adicione questões antes de exportar.",
            )

        questoes = buscar_por_ids(ids)

        if formato == "pdf":
            conteudo = exportar_pdf(
                questoes, raiz_dados=raiz_dados
            )
            tipo = "application/pdf"
        else:
            conteudo = exportar_json(questoes)
            tipo = "application/json"

        resp = Response(
            content=conteudo,
            media_type=tipo,
            headers={
                "Content-Disposition":
                    f'attachment; filename="{nome_arquivo(formato)}"'
            },
        )

        gravar_cookie(resp, sid)
        return resp

    @router.post("/{qid}", summary="Adiciona uma questão à lista")
    def adicionar(
        qid: str,
        request: Request,
        response: Response,
        usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor),
    ):
        sid = obter_sid(request)
        chave = sid_usuario(sid, usuario)

        if not ID_RE.fullmatch(qid):
            raise HTTPException(422, "ID de questão inválido.")

        if not buscar_por_ids([qid]):
            raise HTTPException(404, "Questão não encontrada.")

        nova = com_redis(
            lambda: carrinho.adicionar(chave, qid)
        )
        total = com_redis(lambda: carrinho.contar(chave))

        gravar_cookie(response, sid)

        return {"adicionada": nova, "total": total}

    @router.delete("/{qid}", summary="Remove uma questão da lista")
    def remover(
        qid: str,
        request: Request,
        response: Response,
        usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor),
    ):
        sid = obter_sid(request)
        chave = sid_usuario(sid, usuario)

        removida = com_redis(
            lambda: carrinho.remover(chave, qid)
        )
        total = com_redis(lambda: carrinho.contar(chave))

        gravar_cookie(response, sid)

        return {"removida": removida, "total": total}

    @router.delete("", summary="Esvazia a lista")
    def esvaziar(
        request: Request,
        response: Response,
        usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor),
    ):
        sid = obter_sid(request)
        chave = sid_usuario(sid, usuario)

        com_redis(lambda: carrinho.limpar(chave))
        gravar_cookie(response, sid)

        return {"total": 0}

    return router
