"""API do Integrante 1 + cliente do Integrante 2 em UM servidor, sem editar enade_api/.

Executar (na raiz do repositório, com Redis e Elasticsearch no ar):

    python -m uvicorn enade_cliente.app_integrada:app --port 8000

Abra http://localhost:8000 (interface) ou http://localhost:8000/docs (Swagger).

O que este arquivo acrescenta à API existente:
  - cache Redis em todas as buscas ao Elasticsearch (cabeçalho X-Cache: HIT/MISS/BYPASS);
  - /cache/stats e /cache/invalidar;
  - /api/carrinho (lista por sessão) e exportação JSON/PDF;
  - /midias (PNGs das questões, se a pasta existir);
  - a interface web em /.

Variáveis opcionais: REDIS_URL, CACHE_TTL_S (300), CARRINHO_TTL_S (3600),
ENADE_MIDIAS_DIR (data/midias), ENADE_RAIZ_DADOS (pasta que contém data/; padrão: pasta atual).
"""
import os
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from enade_api.main import CFG, _cliente, app, get_es  # a app do Integrante 1, não alterada

from enade_cliente.cache import CacheConsultas
from enade_cliente.carrinho import Carrinho
from enade_cliente.es_cache import ESComCache, buscar_por_ids_es
from enade_cliente.redis_cliente import conectar
from enade_cliente.router_cliente import criar_router

RAIZ = Path(__file__).resolve().parent.parent

_redis = conectar()
cache = CacheConsultas(_redis, ttl=int(os.getenv("CACHE_TTL_S", "300")))
carrinho = Carrinho(_redis, ttl=int(os.getenv("CARRINHO_TTL_S", "3600")))


# ---- cache: a API passa a receber o cliente Elasticsearch com cache -----------------------
def _es_com_cache(request: Request):
    registro = getattr(request.state, "cache_registro", None)
    if registro is None:
        registro = request.state.cache_registro = []
    return ESComCache(_cliente(), cache, registro)


app.dependency_overrides[get_es] = _es_com_cache


@app.middleware("http")
async def _cabecalho_cache(request, call_next):
    resposta = await call_next(request)
    registro = getattr(request.state, "cache_registro", None)
    if registro:
        resposta.headers["X-Cache"] = (
            "BYPASS" if "BYPASS" in registro else "MISS" if "MISS" in registro else "HIT")
    return resposta


admin = APIRouter(prefix="/cache", tags=["Cache (Redis)"])


@admin.get("/stats", summary="Acertos, faltas e geração do cache")
def cache_stats():
    return cache.stats()


@admin.post("/invalidar", summary="Invalida todas as consultas em cache")
def cache_invalidar():
    return {"geracao": cache.invalidar()}


app.include_router(admin)

# ---- lista por sessão e exportação ------------------------------------------------------------
app.include_router(criar_router(
    carrinho,
    buscar_por_ids_es(_cliente(), CFG.indice),
    raiz_dados=Path(os.getenv("ENADE_RAIZ_DADOS", ".")).resolve(),
))

# ---- imagens e interface ---------------------------------------------------------------------
_midias = Path(os.getenv("ENADE_MIDIAS_DIR", "data/midias"))
if _midias.is_dir():
    app.mount("/midias", StaticFiles(directory=_midias), name="midias")

_frontend = RAIZ / "frontend"


@app.get("/config.js", include_in_schema=False)
def config_js():
    # Aqui a interface usa a API de verdade (sem os dados simulados do navegador).
    texto = (_frontend / "config.js").read_text(encoding="utf-8").replace("MOCK: true,", "MOCK: false,")
    return PlainTextResponse(texto, media_type="text/javascript")


# Precisa ser o ÚLTIMO: o mount em "/" responde a tudo que as rotas acima não pegaram.
app.mount("/", StaticFiles(directory=_frontend, html=True), name="frontend")
