"""API REST do acervo ENADE — busca, filtros, relevância, interdisciplinaridade, agregações.

Executar (na raiz do projeto):
    py -m uvicorn enade_api.main:app --reload --port 8000
Swagger UI: http://localhost:8000/docs   |   OpenAPI: http://localhost:8000/openapi.json
"""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from elasticsearch import ApiError, Elasticsearch, NotFoundError
from elastic_transport import ConnectionError as TransportConnectionError, ConnectionTimeout
from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from enade_api import __version__, config, servicos, sinonimos
from enade_api.consultas import Filtros

from enade_api.autenticacao import UsuarioAutenticado
from enade_api.seguranca import (
    exigir_estudante_ou_professor,
    exigir_professor,
    proteger_gabaritos,
)

from enade_api.schemas import (FiltrosDisponiveis, QuestaoDetalhe, RespostaBusca, RespostaErro,
                               RespostaEstatisticas, RespostaInterdisciplinar, Saude)

from enade_pipeline.seguranca_servicos import (
    criar_cliente_elasticsearch,
)

CFG = config.carregar()

TAGS = [
    {'name': 'Busca', 'description': 'RF12, RF13, RF16 — filtros combinados, texto com relevância, paginação e highlight.'},
    {'name': 'Interdisciplinar', 'description': 'RF14 — mesmo termo agrupado por curso.'},
    {'name': 'Estatísticas', 'description': 'RF15 — agregações do Elasticsearch (distribuição por curso, competência x ano).'},
    {'name': 'Questões', 'description': 'Detalhe de uma questão por id.'},
    {'name': 'Sistema', 'description': 'Saúde da API e do Elasticsearch.'},
]

app = FastAPI(
    title='ENADE Big Data II — API de busca',
    version=__version__,
    summary='Consulta ao índice Elasticsearch enade-questoes-v4.',
    description=(
        'API de consulta ao acervo de questoes do ENADE.\n\n'
        'Autenticacao de usuarios integrada ao LDAP (RF23).\n\n'
        '**Estudante:** busca, filtros e consulta de questoes.\n\n'
        '**Professor:** acesso ampliado, incluindo gabaritos '
        'e estatisticas (RF24).\n\n'
        '**Erros:** 400 = parametro invalido, '
        '401 = autenticacao obrigatoria ou invalida, '
        '403 = acesso negado ao perfil (RF25), '
        '404 = recurso inexistente, '
        '502 = consulta recusada pelo Elasticsearch, '
        '503 = servico indisponivel.'
    ),
    openapi_tags=TAGS,
)
app.add_middleware(CORSMiddleware, allow_origins=list(CFG.cors_origens), allow_methods=['GET'], allow_headers=['*'])

RESPOSTAS_ERRO = {
    400: {
        'model': RespostaErro,
        'description': 'Parametro invalido.',
    },
    401: {
        'model': RespostaErro,
        'description': 'Autenticacao obrigatoria ou invalida.',
    },
    403: {
        'model': RespostaErro,
        'description': 'Acesso negado para este perfil.',
    },
    502: {
        'model': RespostaErro,
        'description': 'Consulta recusada pelo Elasticsearch.',
    },
    503: {
        'model': RespostaErro,
        'description': 'Servico indisponivel.',
    },
}


# ---------------------------------------------------------------- dependências
@lru_cache(maxsize=1)
def _cliente() -> Elasticsearch:
    return criar_cliente_elasticsearch(
        CFG.es_url,
        request_timeout=CFG.timeout_s,
    )

def get_es() -> Elasticsearch:
    return _cliente()


@lru_cache(maxsize=1)
def get_grupos():
    return sinonimos.carregar_grupos(CFG.sinonimos_arquivo)


Ano = Annotated[int, Field(ge=2004, le=2100)]


def filtros_dep(
    curso: Annotated[list[str] | None, Query(description='Nome exato do curso. Repita para vários (OR).', examples=['Agronomia'])] = None,
    area: Annotated[list[str] | None, Query(description='Área exata. Repita para várias (OR).', examples=['Arquitetura e Urbanismo'])] = None,
    ano: Annotated[list[Ano] | None, Query(description='Ano da edição. Repita para vários (OR).', examples=[2023])] = None,
    tipo_questao: Annotated[list[Literal['objetiva', 'discursiva']] | None, Query(description='Tipo da questão.')] = None,
    tipo_formacao: Annotated[list[Literal['FG', 'CE', 'nao_identificado']] | None, Query(description='Formação geral (FG) ou componente específico (CE).')] = None,
    competencia: Annotated[list[str] | None, Query(description='Competência (hoje vazia no acervo, ver RF05).')] = None,
    anulada: Annotated[bool | None, Query(description='Somente anuladas (true) ou não anuladas (false).')] = None,
    pendente_revisao: Annotated[bool | None, Query(description='Filtra pelo estado de revisão editorial.')] = None,
) -> Filtros:
    return Filtros(curso=curso or [], area=area or [], ano=ano or [], tipo_questao=tipo_questao or [],
                   tipo_formacao=tipo_formacao or [], competencia=competencia or [], anulada=anulada,
                   pendente_revisao=pendente_revisao)


FiltrosQ = Annotated[Filtros, Depends(filtros_dep)]
TextoOpc = Annotated[str | None, Query(min_length=2, max_length=200, description='Texto a buscar (PT-BR, com stemming).', examples=['desigualdade social'])]
TextoObr = Annotated[str, Query(min_length=2, max_length=200, description='Texto a buscar (PT-BR, com stemming).', examples=['ética'])]
Operador = Annotated[Literal['and', 'or'], Query(description='`or`: qualquer termo; `and`: todos os termos.')]


# ---------------------------------------------------------------- erros padronizados
def _erro(status: int, codigo: str, mensagem: str, detalhes=None) -> JSONResponse:
    return JSONResponse(status_code=status, content={'erro': {'codigo': codigo, 'mensagem': mensagem, 'detalhes': detalhes}})


@app.exception_handler(RequestValidationError)
async def _validacao(_: Request, exc: RequestValidationError):
    detalhes = [{'campo': '.'.join(str(x) for x in e['loc'][1:]) or str(e['loc'][0]), 'problema': e['msg']}
                for e in exc.errors()]
    return _erro(400, 'parametro_invalido', 'Um ou mais parâmetros são inválidos.', detalhes)

@app.exception_handler(StarletteHTTPException)
async def _http(_: Request, exc: StarletteHTTPException):
    codigo = {
        401: 'nao_autenticado',
        403: 'acesso_negado',
        404: 'nao_encontrado',
        405: 'metodo_nao_permitido',
        503: 'servico_indisponivel',
    }.get(exc.status_code, 'erro_http')

    resposta = _erro(
        exc.status_code,
        codigo,
        str(exc.detail),
    )

    if exc.headers:
        resposta.headers.update(exc.headers)

    return resposta


@app.exception_handler(ValueError)
async def _valor(_: Request, exc: ValueError):
    return _erro(400, 'parametro_invalido', str(exc))


@app.exception_handler(TransportConnectionError)
@app.exception_handler(ConnectionTimeout)
async def _sem_es(_: Request, exc: Exception):
    return _erro(503, 'elasticsearch_indisponivel', 'Não foi possível consultar o Elasticsearch.')


@app.exception_handler(NotFoundError)
async def _indice_ou_doc(_: Request, exc: NotFoundError):
    return _erro(404, 'nao_encontrado', 'Recurso não encontrado no Elasticsearch (índice ou questão).')


@app.exception_handler(ApiError)
async def _api_es(_: Request, exc: ApiError):
    return _erro(502, 'erro_elasticsearch', 'O Elasticsearch recusou a consulta.')


# ---------------------------------------------------------------- rotas
@app.get('/saude', tags=['Sistema'], response_model=Saude, responses={503: RESPOSTAS_ERRO[503]},
         summary='Saúde da API e do Elasticsearch')
def saude(es: Elasticsearch = Depends(get_es)):
    docs = es.count(index=CFG.indice)['count']
    return {'status': 'ok', 'elasticsearch': 'ok', 'indice': CFG.indice, 'documentos': docs}


@app.get('/questoes',
         dependencies=[Depends(exigir_estudante_ou_professor)],
         tags=['Busca'], response_model=RespostaBusca, response_model_exclude_none=True,
         responses=RESPOSTAS_ERRO, summary='Lista questões com filtros combinados, paginação e busca textual opcional',
         description='Filtros se combinam com **AND** entre campos e **OR** entre valores repetidos do mesmo campo. '
                     'Com `q`, a ordenação padrão é por relevância e o resultado traz `destaques` (highlight).')
def listar(filtros: FiltrosQ, es: Elasticsearch = Depends(get_es), grupos=Depends(get_grupos),
           q: TextoOpc = None,
           pagina: Annotated[int, Query(ge=1, description='Página (começa em 1).')] = 1,
           tamanho: Annotated[int, Query(ge=1, le=CFG.tamanho_maximo, description='Itens por página.')] = 10,
           ordenar: Annotated[Literal['relevancia', 'ano', 'curso', 'numero_questao'], Query(description='Campo de ordenação (`relevancia` só vale com `q`).')] = 'relevancia',
           ordem: Annotated[Literal['asc', 'desc'], Query()] = 'desc',
           operador: Operador = 'or', destacar: Annotated[bool, Query(description='Devolve trechos com <mark>.')] = True,
           sinonimos_ativos: Annotated[bool, Query(alias='sinonimos', description='Expande a consulta com sinônimos declarados (peso 0,5).')] = True,
    usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor)):
    resultado = servicos.buscar(es, CFG.indice, q, filtros, pagina, tamanho, ordenar, ordem, operador, destacar,
                           sinonimos_ativos, grupos)
    return proteger_gabaritos(resultado, usuario)


@app.get('/busca',
         dependencies=[Depends(exigir_estudante_ou_professor)],
         tags=['Busca'],
         response_model=RespostaBusca,
         response_model_exclude_none=True,
         responses=RESPOSTAS_ERRO,
         summary='Busca textual com relevância (texto obrigatório)',
         description='Pesquisa em enunciado (peso 3), texto-base (2), alternativas e descrição de mídias, com '
                     'analisador `brazilian` (stemming), bônus para frase próxima e sinônimos opcionais. '
                     'Cada resultado traz `relevancia` (score BM25) e `destaques` com os termos em <mark>.')
def busca(q: TextoObr, filtros: FiltrosQ, es: Elasticsearch = Depends(get_es), grupos=Depends(get_grupos),
          pagina: Annotated[int, Query(ge=1)] = 1,
          tamanho: Annotated[int, Query(ge=1, le=CFG.tamanho_maximo)] = 10,
          operador: Operador = 'or', destacar: bool = True,
          sinonimos_ativos: Annotated[bool, Query(alias='sinonimos', description='Expande a consulta com sinônimos declarados (peso 0,5).')] = True,
    usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor)):
    resultado = servicos.buscar(es, CFG.indice, q, filtros, pagina, tamanho, 'relevancia', 'desc', operador,
                           destacar, sinonimos_ativos, grupos)
    return proteger_gabaritos(resultado, usuario)


@app.get('/busca/interdisciplinar',
         dependencies=[Depends(exigir_estudante_ou_professor)],
         tags=['Interdisciplinar'], response_model=RespostaInterdisciplinar,
         response_model_exclude_none=True, responses=RESPOSTAS_ERRO,
         summary='Mesmo termo em cursos diferentes',
         description='Agrupa por curso as questões que contêm o termo; cursos ordenados pela melhor relevância, '
                     'com até `exemplos` questões por curso. O filtro `curso` não é aceito aqui de propósito.')
def busca_interdisciplinar(q: TextoObr,
                           ano: Annotated[list[Ano] | None, Query()] = None,
                           area: Annotated[list[str] | None, Query()] = None,
                           tipo_questao: Annotated[list[Literal['objetiva', 'discursiva']] | None, Query()] = None,
                           tipo_formacao: Annotated[list[Literal['FG', 'CE', 'nao_identificado']] | None, Query()] = None,
                           exemplos: Annotated[int, Query(ge=1, le=5, description='Questões de exemplo por curso.')] = 2,
                           operador: Operador = 'or',
                           sinonimos_ativos: Annotated[bool, Query(alias='sinonimos', description='Expande a consulta com sinônimos declarados (peso 0,5).')] = True,
                           es: Elasticsearch = Depends(get_es), grupos=Depends(get_grupos),
    usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor)):
    f = Filtros(ano=ano or [], area=area or [], tipo_questao=tipo_questao or [], tipo_formacao=tipo_formacao or [])
    resultado = servicos.interdisciplinar(es, CFG.indice, q, f, exemplos, operador, sinonimos_ativos, grupos)
    return proteger_gabaritos(resultado, usuario)


@app.get('/estatisticas',
         dependencies=[Depends(exigir_professor)], tags=['Estatísticas'], response_model=RespostaEstatisticas, response_model_exclude_none=True,
         responses=RESPOSTAS_ERRO, summary='Agregações sobre o resultado de uma consulta',
         description='Distribuição por curso, ano, área, tipo; histograma de competência por ano e curso por ano. '
                     'Aceita os mesmos filtros e o mesmo `q` das buscas, então os números sempre descrevem a consulta.')
def estatisticas(filtros: FiltrosQ, es: Elasticsearch = Depends(get_es), grupos=Depends(get_grupos),
                 q: TextoOpc = None, operador: Operador = 'or',
                 sinonimos_ativos: Annotated[bool, Query(alias='sinonimos', description='Expande a consulta com sinônimos declarados (peso 0,5).')] = True):
    return servicos.estatisticas(es, CFG.indice, q, filtros, operador, sinonimos_ativos, grupos)


@app.get('/filtros',
         dependencies=[Depends(exigir_estudante_ou_professor)], tags=['Estatísticas'], response_model=FiltrosDisponiveis, response_model_exclude_none=True,
         responses=RESPOSTAS_ERRO, summary='Valores disponíveis para cada filtro (facetas)')
def filtros_disponiveis(es: Elasticsearch = Depends(get_es)):
    return servicos.filtros_disponiveis(es, CFG.indice)


@app.get('/questoes/{id}',
         dependencies=[Depends(exigir_estudante_ou_professor)], tags=['Questões'], response_model=QuestaoDetalhe, response_model_exclude_none=True,
         responses={**RESPOSTAS_ERRO, 404: {'model': RespostaErro, 'description': 'Questão inexistente.'}},
         summary='Detalhe completo de uma questão')
def questao(id: Annotated[str, Path(description='SHA-256 (64 hex) da questão.', pattern=r'^[0-9a-fA-F]{64}$')],
            es: Elasticsearch = Depends(get_es),
    usuario: UsuarioAutenticado = Depends(exigir_estudante_ou_professor)):
    resultado = servicos.detalhe(es, CFG.indice, id.lower())
    return proteger_gabaritos(resultado, usuario)
