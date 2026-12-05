"""Camada de cliente do projeto ENADE Big Data II (Integrante 2).

Módulos independentes da API de busca (Integrante 1):

- ``cache``       RF18: cache Redis com TTL e invalidação.
- ``carrinho``    RF19: lista/carrinho de questões por sessão, no Redis.
- ``exportacao``  RF21: exportação da lista em JSON e PDF.
- ``busca_demo``  busca simulada sobre JSONL, apenas para demonstração e testes.
- ``router_cliente``  rotas FastAPI do carrinho e da exportação.
"""
