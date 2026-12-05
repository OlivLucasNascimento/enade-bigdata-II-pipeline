# Contrato entre a API (Integrante 1) e o cliente (Integrante 2)

Combinado para que a interface, o cache e a exportação funcionem com a API real sem retrabalho.
A interface em `frontend/` e a busca simulada `enade_cliente/busca_demo.py` já seguem este formato.

## 1. Busca — `GET /api/questoes`

Parâmetros (todos opcionais): `q`, `curso`, `ano`, `area`, `tipo_questao`, `pagina` (padrão 1), `tamanho` (padrão 10, máx. 50).

Resposta `200`:

```json
{
  "total": 15, "pagina": 1, "tamanho": 10, "paginas": 2,
  "resultados": [{
    "id": "<64 hex>", "score": 4.2, "ano": 2023, "curso": "Agronomia", "area": "Agronomia",
    "tipo_questao": "objetiva", "numero_questao": 7, "texto_base": null, "enunciado": "…",
    "alternativas": [{"letra": "A", "texto": "…"}], "gabarito": "D", "anulada": false,
    "pendente_revisao": true,
    "midias": [{"tipo": "pagina_pdf_renderizada", "arquivo": "data/midias/a3_paginas/x_p03.png", "descricao": null, "pagina": 3}],
    "highlight": {"enunciado": ["… trecho com <em>termo</em> destacado …"]}
  }],
  "agregacoes": {
    "por_curso": [{"chave": "Agronomia", "total": 8}], "por_ano": [{"chave": 2023, "total": 15}],
    "por_area": [], "por_tipo": []
  }
}
```

- `highlight`: formato padrão do Elasticsearch, com `<em>…</em>`. A interface escapa todo o resto do texto.
- Cabeçalhos opcionais (a interface mostra no status e eles servem de prova no vídeo): `X-Cache: HIT|MISS|BYPASS` e `X-Cache-TTL: <segundos>`. O TTL custa uma ida extra ao Redis nos acertos; na API de produção pode ser omitido.
- Erros: `422` parâmetro inválido; `503` Elasticsearch indisponível.

## 2. Opções dos filtros — `GET /api/filtros`

`{"curso": [{"chave": "Agronomia", "total": 40}], "ano": [...], "area": [...], "tipo_questao": [...]}`
(agregações `terms` sem filtro; a interface usa para preencher os `<select>`).

## 3. Carrinho e exportação — já implementados (Integrante 2)

`enade_cliente/router_cliente.py` entrega, sob `/api/carrinho`: `GET` (lista), `POST /{id}`, `DELETE /{id}`, `DELETE` (esvazia) e `GET /exportar?formato=json|pdf`. Sessão no cookie `enade_sid`.
**O Integrante 1 só precisa montar o router** (ver exemplo no topo do arquivo) e fornecer `buscar_por_ids` (há versão pronta: `buscar_por_ids_es(es, "enade-questoes-v4")`).

## 4. Imagens — `GET /midias/{caminho}`

`midias[].arquivo` vem como `data/midias/a3_paginas/x_p03.png`. A interface remove o prefixo `data/midias/` e pede `/midias/a3_paginas/x_p03.png`.
Montar na API: `app.mount("/midias", StaticFiles(directory=<pasta data/midias>))`. Os PNGs **não estão no Git**; precisam estar na máquina que roda a API.

## 5. Cache — como a API usa

```python
from enade_cliente.redis_cliente import conectar
from enade_cliente.cache import CacheConsultas

cache = CacheConsultas(conectar(), ttl=300, padroes={"pagina": 1, "tamanho": 10})

@app.get("/api/questoes")
def buscar(response: Response, q: str | None = None, ...):
    params = {"q": q, "curso": curso, "ano": ano, "area": area, "tipo_questao": tipo_questao,
              "pagina": pagina, "tamanho": tamanho}
    resultado, info = cache.obter_ou_buscar(params, buscar_no_es, detalhado=True)  # com_ttl=True só se quiser X-Cache-TTL (+1 ida ao Redis)
    response.headers["X-Cache"] = info["cache"]
    if info["ttl"] is not None and info["ttl"] >= 0:
        response.headers["X-Cache-TTL"] = str(info["ttl"])
    return resultado
```

`buscar_no_es(params) -> dict` devolve o corpo do formato da seção 1 (serializável em JSON).
**Invalidação:** chamar `cache.invalidar()` sempre que o índice mudar (reindexação ou lote novo do consumidor Kafka). Se esquecerem, o cache só se renova pelo TTL.

## 6. O que o Integrante 2 precisa do Integrante 1

1. `GET /api/questoes` e `GET /api/filtros` no formato acima.
2. Montar o router do carrinho e a rota estática `/midias`.
3. Chamar o cache em volta da consulta (seção 5) e `invalidar()` após reindexar.
4. Avisar se mudar algum nome de campo ou parâmetro.
