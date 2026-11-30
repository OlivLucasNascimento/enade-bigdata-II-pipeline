"""Servidor de DEMONSTRAÇÃO do cliente: interface + cache Redis + carrinho + exportação.

Serve a pasta frontend/ e expõe /api/* com busca SIMULADA (JSONL), cache Redis real, carrinho
por sessão e exportação JSON/PDF. É o que permite gravar o fluxo do Integrante 2 (RF18–RF21)
antes de a API do Integrante 1 existir. Não substitui a API de busca.

    docker compose up -d redis
    py -m pip install -r requirements-cliente.txt
    py scripts\\servidor_demo_cliente.py
    # abra http://localhost:8000

Para as imagens aparecerem, aponte --midias para a pasta data\\midias do projeto original
(os PNGs não estão no Git) e --raiz-dados para a pasta que contém data\\.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from fastapi import FastAPI, Query, Response  # noqa: E402
from fastapi.responses import PlainTextResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from enade_cliente.busca_demo import buscar_por_ids, busca_simples, carregar_jsonl, filtros_disponiveis  # noqa: E402
from enade_cliente.cache import CacheConsultas  # noqa: E402
from enade_cliente.carrinho import Carrinho  # noqa: E402
from enade_cliente.redis_cliente import conectar  # noqa: E402
from enade_cliente.router_cliente import criar_router  # noqa: E402


def criar_app(jsonl: Path, redis_url: str | None, midias: Path | None, raiz_dados: Path | None,
              ttl_cache: int = 300, ttl_sessao: int = 3600) -> FastAPI:
    questoes = carregar_jsonl(jsonl)
    redis = conectar(redis_url)
    cache = CacheConsultas(redis, ttl=ttl_cache, padroes={"pagina": 1, "tamanho": 10})
    carrinho = Carrinho(redis, ttl=ttl_sessao)

    app = FastAPI(title="ENADE — demo do cliente (Redis, carrinho, exportação)", version="0.1")

    @app.get("/api/questoes", tags=["Busca (simulada)"])
    def buscar(response: Response, q: str | None = None, curso: str | None = None, ano: int | None = None,
               area: str | None = None, tipo_questao: str | None = None,
               pagina: int = Query(1, ge=1), tamanho: int = Query(10, ge=1, le=50)):
        params = {"q": q, "curso": curso, "ano": ano, "area": area, "tipo_questao": tipo_questao,
                  "pagina": pagina, "tamanho": tamanho}
        resultado, info = cache.obter_ou_buscar(params, lambda p: busca_simples(questoes, p),
                                                detalhado=True, com_ttl=True)
        response.headers["X-Cache"] = info["cache"]
        if info["ttl"] is not None and info["ttl"] >= 0:
            response.headers["X-Cache-TTL"] = str(info["ttl"])
        return resultado

    @app.get("/api/filtros", tags=["Busca (simulada)"])
    def filtros():
        return filtros_disponiveis(questoes)

    @app.get("/api/cache/stats", tags=["Cache (Redis)"])
    def stats():
        return cache.stats()

    @app.post("/api/cache/invalidar", tags=["Cache (Redis)"])
    def invalidar():
        return {"geracao": cache.invalidar()}

    app.include_router(criar_router(carrinho, lambda ids: buscar_por_ids(questoes, list(ids)), raiz_dados=raiz_dados))

    frontend = RAIZ / "frontend"

    @app.get("/config.js", include_in_schema=False)
    def config_js():  # na demo a interface usa a API de verdade (sem dados simulados)
        texto = (frontend / "config.js").read_text(encoding="utf-8").replace("MOCK: true,", "MOCK: false,").replace('API_BASE: "",', 'API_BASE: "/api",')
        return PlainTextResponse(texto, media_type="text/javascript")

    if midias and midias.is_dir():
        app.mount("/midias", StaticFiles(directory=midias), name="midias")
    app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jsonl", default=str(RAIZ / "evidencias" / "A3_questoes_com_midias.jsonl"))
    ap.add_argument("--redis-url", default=None, help="padrão: REDIS_URL ou redis://localhost:6379/0")
    ap.add_argument("--midias", default=None, help="pasta data/midias (PNGs das questões)")
    ap.add_argument("--raiz-dados", default=None, help="pasta que contém data/ (para imagens no PDF)")
    ap.add_argument("--ttl-cache", type=int, default=300)
    ap.add_argument("--porta", type=int, default=8000)
    a = ap.parse_args()

    import uvicorn

    app = criar_app(Path(a.jsonl), a.redis_url, Path(a.midias) if a.midias else None,
                    Path(a.raiz_dados) if a.raiz_dados else None, a.ttl_cache)
    uvicorn.run(app, host="127.0.0.1", port=a.porta)


if __name__ == "__main__":
    main()
