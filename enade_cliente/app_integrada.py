
"""Aplicação integrada ENADE: API, Redis, carrinho e segurança."""

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    PlainTextResponse,
)
from fastapi.staticfiles import StaticFiles

from enade_api.autenticacao import UsuarioAutenticado
from enade_api.seguranca import (
    exigir_estudante_ou_professor,
    exigir_professor,
)
from enade_api.main import CFG, _cliente, app, get_es

from enade_cliente.cache import CacheConsultas
from enade_cliente.carrinho import Carrinho
from enade_cliente.es_cache import ESComCache, buscar_por_ids_es
from enade_cliente.redis_cliente import conectar
from enade_cliente.router_cliente import criar_router


RAIZ = Path(__file__).resolve().parent.parent

_redis = conectar()

cache = CacheConsultas(
    _redis,
    ttl=int(os.getenv("CACHE_TTL_S", "300")),
)

carrinho = Carrinho(
    _redis,
    ttl=int(os.getenv("CARRINHO_TTL_S", "3600")),
)


# ==================================================
# CACHE REDIS COM SEPARAÇÃO POR PERFIL
# ==================================================

def _es_com_cache(request: Request):
    if request.url.path == "/saude":
        return _cliente()

    registro = getattr(
        request.state,
        "cache_registro",
        None,
    )

    if registro is None:
        registro = request.state.cache_registro = []

    usuario = getattr(request.state, "usuario", None)

    if usuario is None:
        raise HTTPException(
            status_code=401,
            detail="Autenticacao obrigatoria.",
            headers={"WWW-Authenticate": "Basic"},
        )

    return ESComCache(
        _cliente(),
        cache,
        registro,
        perfil=usuario.perfil,
    )


app.dependency_overrides[get_es] = _es_com_cache


@app.middleware("http")
async def _cabecalho_cache(request, call_next):
    resposta = await call_next(request)

    registro = getattr(
        request.state,
        "cache_registro",
        None,
    )

    if registro:
        resposta.headers["X-Cache"] = (
            "BYPASS"
            if "BYPASS" in registro
            else "MISS"
            if "MISS" in registro
            else "HIT"
        )

    # Impede armazenamento de respostas sensíveis
    # no cache HTTP do navegador ou de intermediários.
    resposta.headers["Cache-Control"] = "no-store"

    return resposta


# ==================================================
# ADMINISTRAÇÃO DO CACHE - PROFESSOR
# ==================================================

admin = APIRouter(
    prefix="/cache",
    tags=["Cache (Redis)"],
    dependencies=[Depends(exigir_professor)],
)


@admin.get(
    "/stats",
    summary="Acertos, faltas e geração do cache",
)
def cache_stats():
    return cache.stats()


@admin.post(
    "/invalidar",
    summary="Invalida todas as consultas em cache",
)
def cache_invalidar():
    return {"geracao": cache.invalidar()}


app.include_router(admin)


# ==================================================
# CARRINHO E EXPORTAÇÃO
# ==================================================

app.include_router(
    criar_router(
        carrinho,
        buscar_por_ids_es(
            _cliente(),
            CFG.indice,
        ),
        raiz_dados=Path(
            os.getenv("ENADE_RAIZ_DADOS", ".")
        ).resolve(),
    )
)


# ==================================================
# MÍDIAS PROTEGIDAS
# ==================================================

_midias = Path(
    os.getenv("ENADE_MIDIAS_DIR", "data/midias")
).resolve()


@app.get(
    "/midias/{arquivo:path}",
    include_in_schema=False,
)
def servir_midia(
    arquivo: str,
    usuario: UsuarioAutenticado = Depends(
        exigir_estudante_ou_professor
    ),
):
    caminho = (_midias / arquivo).resolve()

    if not caminho.is_relative_to(_midias):
        raise HTTPException(
            status_code=404,
            detail="Arquivo nao encontrado.",
        )

    if caminho.suffix.lower() not in {
        ".png",
        ".jpg",
        ".jpeg",
    }:
        raise HTTPException(
            status_code=404,
            detail="Arquivo nao encontrado.",
        )

    if not caminho.is_file():
        raise HTTPException(
            status_code=404,
            detail="Arquivo nao encontrado.",
        )

    return FileResponse(
        caminho,
        headers={"Cache-Control": "no-store"},
    )


# ==================================================
# INTERFACE WEB AUTENTICADA
# ==================================================

_frontend = RAIZ / "frontend"


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def interface(
    usuario: UsuarioAutenticado = Depends(
        exigir_estudante_ou_professor
    ),
):
    texto = (_frontend / "index.html").read_text(
        encoding="utf-8"
    )

    texto = texto.replace(
        '<script src="mock/questoes.js"></script>',
        "",
    )

    return HTMLResponse(
        texto,
        headers={"Cache-Control": "no-store"},
    )


# ==================================================
# CONFIGURAÇÃO SEM MODO MOCK
# ==================================================

@app.get("/config.js", include_in_schema=False)
def config_js():
    texto = """
window.ENADE_CONFIG = {
    API_BASE: "",
    CARRINHO_BASE: "/api/carrinho",
    MIDIAS_BASE: "/midias",
    MOCK: false
};
"""

    return PlainTextResponse(
        texto,
        media_type="text/javascript",
    )


# ==================================================
# ARQUIVOS ESTÁTICOS PERMITIDOS
# ==================================================

class FrontendSeguro(StaticFiles):
    async def get_response(self, path, scope):
        permitidos = {
            "style.css",
            "util.js",
            "api.js",
            "app.js",
        }

        if path not in permitidos:
            raise HTTPException(
                status_code=404,
                detail="Arquivo nao encontrado.",
            )

        return await super().get_response(
            path,
            scope,
        )


app.mount(
    "/",
    FrontendSeguro(directory=_frontend),
    name="frontend",
)