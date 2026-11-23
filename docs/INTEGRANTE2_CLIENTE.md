# Integrante 2 — Redis, interface e exportação (RF18–RF21)

## Mapa dos arquivos

| Item da tarefa | RF | Onde está |
|---|---|---|
| Cache Redis com TTL e invalidação | RF18 | `enade_cliente/cache.py`, `enade_cliente/redis_cliente.py` |
| Cache nas consultas da API | RF18 | exemplo em `docs/CONTRATO_API_CLIENTE.md` §5 (a API chama `cache.obter_ou_buscar`) |
| Lista/carrinho por sessão | RF19 | `enade_cliente/carrinho.py`, rotas em `enade_cliente/router_cliente.py` |
| Interface web responsiva, filtros, imagens | RF20 | `frontend/` (`index.html`, `style.css`, `app.js`, `api.js`, `util.js`) |
| Exportação em JSON e PDF | RF21 | `enade_cliente/exportacao.py` |
| Comparação com/sem cache | RF18 | `scripts/benchmark_cache.py` |
| Demo completa para gravar o vídeo | — | `scripts/servidor_demo_cliente.py` |
| Contrato com o Integrante 1 | — | `docs/CONTRATO_API_CLIENTE.md` |

## Como rodar (PowerShell, na raiz do clone)

```powershell
py -m pip install -r requirements-cliente.txt
docker compose up -d redis            # Redis do laboratório (porta 6379)

# 1) Interface sozinha, sem backend (dados simulados no navegador):
#    abra frontend\index.html com duplo clique

# 2) Demo completa: cache Redis + carrinho + exportação PDF/JSON
py scripts\servidor_demo_cliente.py   # depois abra http://localhost:8000
#    Para ver as imagens, aponte para a pasta do projeto original (os PNGs não estão no Git):
#    py scripts\servidor_demo_cliente.py --midias "<pasta>\data\midias" --raiz-dados "<pasta>"
```

Na demo, o status da busca mostra `cache MISS` na primeira consulta e `cache HIT` ao repetir. Os contadores ficam em `http://localhost:8000/api/cache/stats` e o Swagger em `http://localhost:8000/docs`.

## Testes

```powershell
py -m pytest tests\test_cliente_cache.py tests\test_cliente_carrinho.py tests\test_cliente_exportacao.py tests\test_cliente_busca_demo.py tests\test_cliente_benchmark.py tests\test_cliente_router.py -q
node --test frontend\tests\util.test.js     # só se tiver Node.js instalado
```

Com `docker compose up -d redis` ligado, os testes de cache e carrinho rodam **duas vezes**: contra um Redis em memória e contra o Redis real (banco 15, sem tocar no banco 0). Sem o Redis ligado, a rodada "redis" é ignorada.

## O que já foi verificado e o que falta você rodar

Verificado ao preparar este pacote (ambiente Linux com `redis-server` 7.0 real, sem Docker):
- cache, carrinho, exportação, busca simulada e benchmark: 85 testes passando (mais o do router, que exige FastAPI), inclusive contra `redis-server` real;
- interface aberta em navegador headless: busca, destaque, filtros, paginação, lista que persiste ao recarregar, exportação JSON, aviso de imagem indisponível, layout em celular;
- lógica das rotas do carrinho exercitada com chamadas diretas (cookie, 422, 409, 503, exportação).

Verificado no Windows do Integrante 2 (Python 3.12, FastAPI 0.110.3, redis-py 6.4, Redis 7.4 no Docker): 90 de 91 testes passaram, inclusive `test_cliente_router.py`. A única falha era o limiar de tempo do teste de benchmark; ela mostrou que um acerto de cache custava 4 idas ao Redis, e isso foi reduzido (1 `MGET` + 1 contador; o TTL no acerto virou opcional com `com_ttl=True`).

**Ainda falta rodar na sua máquina:**
1. `scripts\servidor_demo_cliente.py`: não foi executado (sem FastAPI). Se der erro, me mande a saída.
2. `scripts\benchmark_cache.py --fonte es`: depende do Elasticsearch com o índice v4. O modo `jsonl` só valida o script; **não use esses números no relatório**.
3. PDF com imagens reais: precisa dos PNGs de `data\midias`.

## Para o relatório (seção 6) e o vídeo

- **Hit/miss/TTL (RF18):** repita a mesma busca na demo: `cache MISS` → `cache HIT (expira em N s)`; mostre `/api/cache/stats`; chame `POST /api/cache/invalidar` no `/docs` e repita a busca (volta a MISS).
- **Lista por sessão (RF19):** adicione questões, recarregue a página (a seleção volta); mostre a chave no Redis: `docker compose exec redis redis-cli --scan --pattern "enade:carrinho:*"` e `TTL <chave>`.
- **Comparação (item 9):** `py scripts\benchmark_cache.py --fonte es --repeticoes 30` gera `evidencias\B_benchmark_cache.json` e a tabela pronta. Com apenas 280 documentos o Elasticsearch já responde em poucos milissegundos, então o ganho pode ser modesto; relate o número que sair, sem arredondar a favor.
- **Exportação (RF21):** exporte JSON e PDF da lista e abra os dois arquivos no vídeo.

## Limitações conhecidas

- A sessão é só um cookie anônimo (`enade_sid`); não há login. Kerberos/LDAP (RF22–RF25) ficam fora deste pacote.
- O Redis guarda apenas os ids; os dados das questões vêm do Elasticsearch a cada listagem.
- O texto das questões vem da extração automática e traz falhas de origem (ex.: "justi fi cati va"); a interface e o PDF mostram o texto como está e marcam `rascunho` quando `pendente_revisao=true`.
- O PDF usa DejaVu/Arial/Vera se encontrar a fonte; senão cai em Helvetica, que pode trocar símbolos matemáticos raros por quadrados.
- A interface exibe imagens pela rota `/midias`; sem os PNGs ela mostra "Imagem indisponível" com o caminho do arquivo.
- Redis fora do ar: a busca continua (sem cache, `X-Cache: BYPASS`); o carrinho responde `503`.
- O limite de itens do carrinho (200) é conferido em duas etapas, então requisições simultâneas na mesma sessão podem ultrapassá-lo em casos raros.
