# API de busca ENADE (Integrante 1 — RF12 a RF17)

API REST **somente leitura** (FastAPI) sobre o índice `enade-questoes-v4`. Código em `enade_api/`.

## Executar

```powershell
pip install -r requirements-api.txt
docker compose up -d --wait elasticsearch
py -m uvicorn enade_api.main:app --reload --port 8000
```

- Swagger UI: <http://localhost:8000/docs> | OpenAPI: <http://localhost:8000/openapi.json>
- Variáveis (ver `.env.example`): `ELASTICSEARCH_URL`, `API_ELASTICSEARCH_INDEX` (padrão `enade-questoes-v4`), `API_CORS_ORIGINS`, `API_TAMANHO_MAXIMO`, `API_SINONIMOS_ARQUIVO`.
- A variável `ELASTICSEARCH_INDEX` do pipeline **não** é usada (ela aponta para o v1).
- Sem o índice v4 no seu Docker? `py scripts/semear_indice_api_teste.py` cria `enade-questoes-api-teste` com as 80 questões de 2023 que já estão em `evidencias/` e depois `$env:API_ELASTICSEARCH_INDEX='enade-questoes-api-teste'`. O script recusa nomes `enade-questoes-v1..v4`.

## Endpoints

| Método e caminho | Requisito | O que faz |
|---|---|---|
| `GET /questoes` | RF12, RF16 | Filtros combinados (`curso`, `area`, `ano`, `tipo_questao`, `tipo_formacao`, `competencia`, `anulada`, `pendente_revisao`), paginação, ordenação e `q` opcional |
| `GET /busca` | RF13, RF16 | Texto obrigatório com relevância, sinônimos, `operador` and/or e highlight |
| `GET /busca/interdisciplinar` | RF14 | Mesmo termo agrupado por curso, com exemplos |
| `GET /estatisticas` | RF15 | Agregações: curso, ano, área, tipo, competência × ano, curso × ano |
| `GET /filtros` | RF12 | Valores disponíveis de cada filtro (facetas) |
| `GET /questoes/{id}` | — | Detalhe completo (inclui `semantica_rf04` quando existir) |
| `GET /saude` | RNF06 | Estado da API e contagem do índice |

Exemplos:

```powershell
curl "http://localhost:8000/questoes?curso=Agronomia&ano=2023&tipo_questao=objetiva&pagina=1&tamanho=5"
curl "http://localhost:8000/busca?q=desigualdade%20social&pagina=2&tamanho=5"
curl "http://localhost:8000/busca/interdisciplinar?q=ética&exemplos=2"
curl "http://localhost:8000/estatisticas?q=sustentabilidade&ano=2023"
```

Filtros: **AND** entre campos e **OR** entre valores repetidos do mesmo campo (`curso=A&curso=B`). Valores de `curso`/`area` são exatos (veja `/filtros`).

## Decisões técnicas

- **Relevância (RF13).** `multi_match best_fields` (tie_breaker 0,3) em `enunciado^3`, `texto_base^2`, `alternativas.texto` e `midias.descricao`, mais um bônus `phrase` (slop 2, boost 2) em enunciado/texto-base. O analisador `brazilian` do índice faz o stemming. Nome de curso/área não entra na busca textual para o termo não casar com o nome do curso.
- **Sinônimos.** O mapping do v4 não tem filtro de sinônimos e o índice não deve ser alterado. A API expande a consulta em tempo de execução com grupos declarados em `enade_api/sinonimos.py` (ou arquivo JSON), com peso 0,5 e eco em `consulta.termos_expandidos`. Desligue com `sinonimos=false`.
- **Highlight (RF16).** `<mark>…</mark>` com `encoder: html`, porque o texto vem de PDF e pode ter `<`, `>` ou `&`.
- **Paginação (RF16).** `from/size` com desempate por `id`, para a ordem não mudar entre páginas. `pagina × tamanho` acima de 10.000 retorna 400 (limite `max_result_window` do Elasticsearch); `tamanho` máximo 50.
- **Interdisciplinaridade (RF14).** `terms(curso)` ordenado por `max(_score)` com `top_hits` de exemplos. `interdisciplinar=true` quando 2 ou mais cursos têm o termo.
- **Agregações (RF15).** Todas calculadas no Elasticsearch e respeitam `q` e filtros, então descrevem a mesma consulta.
- **Erros (RF17).** Formato único `{"erro": {"codigo", "mensagem", "detalhes"}}`. 400 parâmetro inválido (inclui o que o FastAPI chamaria de 422), 404 questão/rota inexistente, 502 Elasticsearch recusou a consulta, 503 Elasticsearch fora do ar.

## Limitações conhecidas

- Os campos `competencias` e `objetos_conhecimento` estão **vazios** nas 80 questões versionadas (RF05 pendente), então o filtro por competência e o histograma competência × ano retornam vazio até o acervo ser enriquecido.
- As 280 questões são **rascunhos técnicos**; a API devolve `pendente_revisao` e `status_validacao` para isso ficar visível.
- Imagens/PNGs do RF04 **não são servidas**; só os metadados em `semantica_rf04`.
- Sem autenticação (401/403 pertencem ao RF22–RF25) e sem cache Redis (RF18).
- Os testes automatizados usam Elasticsearch simulado: validam a consulta enviada e o contrato HTTP, **não** o ranking real. Os resultados reais vêm de `scripts/testar_api_busca.py`.

## Testes

```powershell
py -m pytest tests/test_api_consultas.py tests/test_api_http.py -q     # sem Docker
py scripts/testar_api_busca.py --base-url http://localhost:8000          # com ES + API no ar
```

O segundo grava `evidencias/I1_testes_api.json` (data, máquina, índice, contagem, cada cenário PASSOU/FALHOU/NAO_AVALIADO) e imprime a tabela para o relatório. Use `--termo` para escolher um termo que exista no acervo.
