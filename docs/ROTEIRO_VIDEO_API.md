# Roteiro do vídeo — API e buscas (≈3 a 4 min)

Antes de gravar: `docker compose up -d --wait`, API no ar, `py scripts/testar_api_busca.py` rodado uma vez. Teste cada URL antes e anote um termo que realmente retorne resultados (ajuste `ética` abaixo se for o caso).

| Tempo | O que mostrar | O que dizer |
|---|---|---|
| 0:00 | `/docs` (Swagger), rolar pelas tags | API somente leitura sobre o índice v4; todos os endpoints documentados |
| 0:20 | `GET /filtros` | Valores reais de curso, ano, área e tipo vindos de agregação |
| 0:40 | `GET /questoes` com curso + ano + tipo_questao | Filtros combinados; AND entre campos, OR entre valores; mostrar `paginacao.total` |
| 1:10 | `GET /busca?q=…` | Relevância: apontar `relevancia` decrescente e `destaques` com `<mark>` |
| 1:40 | Mesma busca com `pagina=2&tamanho=5` | Paginação estável; página 2 diferente da 1 e com highlight |
| 2:00 | `sinonimos=true` x `false` em `ética` | Mostrar `termos_expandidos` e a diferença de total |
| 2:20 | `GET /busca/interdisciplinar?q=…` | `numero_cursos` e `interdisciplinar`; exemplos por curso |
| 2:50 | `GET /estatisticas` (e com `q`/filtro) | Distribuição por curso/ano/tipo; competência vazia por RF05 pendente |
| 3:20 | `pagina=0` (400), id inexistente (404) | Erros padronizados |
| 3:40 | Tabela de `evidencias/I1_testes_api.json` | Resultados reais e o que ficou NAO_AVALIADO |

Não prometa no vídeo: autenticação (401/403), cache Redis, imagens ou competências, que não estão nesta entrega.
