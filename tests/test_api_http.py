"""Testes HTTP da API com Elasticsearch simulado (registra a consulta enviada)."""
from pathlib import Path
import sys

import pytest
from elastic_transport import ApiResponseMeta, ConnectionError as TransportConnectionError, HttpHeaders, NodeConfig
from elasticsearch import NotFoundError
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enade_api import config  # noqa: E402
from enade_api.main import CFG, app, get_es  # noqa: E402

from enade_api.autenticacao import UsuarioAutenticado  # noqa: E402
from enade_api.seguranca import obter_usuario_atual  # noqa: E402

ID = 'a' * 64


class FakeES:
    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.chamadas = resposta, erro, []

    def _go(self, nome, **kw):
        self.chamadas.append((nome, kw))
        if self.erro:
            raise self.erro
        return self.resposta

    def search(self, **kw):
        return self._go('search', **kw)

    def get(self, **kw):
        return self._go('get', **kw)

    def count(self, **kw):
        return self._go('count', **kw)


def hit(i=1, curso='Agronomia', score=2.5, destaque=None):
    h = {'_id': ID, '_score': score, '_source': {
        'id': ID, 'ano': 2023, 'area': curso, 'curso': curso, 'tipo_formacao': 'FG', 'numero_questao': i,
        'tipo_questao': 'objetiva', 'enunciado': 'x ' * 400, 'gabarito': 'A', 'anulada': False,
        'pendente_revisao': True, 'origem': {'pdf_url': 'https://e.org/a.pdf', 'pagina_inicial': 1,
                                             'pagina_final': 2, 'campo_extra': 1}}}
    if destaque:
        h['highlight'] = {'enunciado': [destaque]}
    return h


def resposta_busca(total=25, hits=None):
    return {'took': 7, 'hits': {'total': {'value': total, 'relation': 'eq'}, 'hits': hits or [hit()]}}


def cliente(fake, perfil="professor"):
    app.dependency_overrides[get_es] = lambda: fake

    app.dependency_overrides[obter_usuario_atual] = (
        lambda: UsuarioAutenticado(
            username=perfil,
            perfil=perfil,
        )
    )

    return TestClient(app)

@pytest.fixture(autouse=True)
def limpar():
    yield
    app.dependency_overrides.clear()


def corpo(fake):
    return fake.chamadas[-1][1]


def test_listar_aplica_filtros_e_paginacao():
    fake = FakeES(resposta_busca())
    r = cliente(fake).get('/questoes', params={'curso': ['Agronomia', 'Arquitetura e Urbanismo'], 'ano': 2023,
                                               'tipo_questao': 'objetiva', 'pagina': 2, 'tamanho': 10})
    assert r.status_code == 200
    j = r.json()
    assert j['paginacao'] == {'pagina': 2, 'tamanho': 10, 'total': 25, 'total_paginas': 3,
                              'tem_anterior': True, 'tem_proxima': True}
    assert j['consulta']['filtros'] == {'curso': ['Agronomia', 'Arquitetura e Urbanismo'], 'ano': [2023],
                                        'tipo_questao': ['objetiva']}
    k = corpo(fake)
    assert k['from_'] == 10 and k['size'] == 10 and k['index'] == CFG.indice
    assert {'terms': {'ano': [2023]}} in k['query']['bool']['filter']
    assert 'highlight' not in k  # sem q não há highlight
    assert j['resultados'][0]['enunciado_resumo'].endswith('…') and len(j['resultados'][0]['enunciado_resumo']) <= 301
    assert 'campo_extra' not in j['resultados'][0]['origem']


def test_busca_texto_devolve_relevancia_e_destaque():
    fake = FakeES(resposta_busca(1, [hit(destaque='a <mark>desigualdade</mark> social')]))
    r = cliente(fake).get('/busca', params={'q': 'desigualdade'})
    assert r.status_code == 200
    item = r.json()['resultados'][0]
    assert item['relevancia'] == 2.5 and item['destaques']['enunciado'] == ['a <mark>desigualdade</mark> social']
    k = corpo(fake)
    assert k['highlight']['encoder'] == 'html' and k['sort'][0] == {'_score': 'desc'}
    assert r.json()['consulta']['termos_expandidos'] == ['iniquidade', 'disparidade']


def test_busca_expande_sinonimos_e_pode_desligar():
    fake = FakeES(resposta_busca())
    c = cliente(fake)
    j = c.get('/busca', params={'q': 'ética'}).json()
    assert j['consulta']['termos_expandidos'] == ['moral', 'deontologia']
    j = c.get('/busca', params={'q': 'ética', 'sinonimos': 'false'}).json()
    assert j['consulta']['termos_expandidos'] == []


def test_busca_sem_destaque():
    fake = FakeES(resposta_busca())
    cliente(fake).get('/busca', params={'q': 'solo', 'destacar': 'false'})
    assert 'highlight' not in corpo(fake)


@pytest.mark.parametrize('params', [
    {'pagina': 0}, {'tamanho': 0}, {'tamanho': 51}, {'ano': 1999}, {'ano': 'abc'},
    {'tipo_questao': 'mista'}, {'tipo_formacao': 'XX'}, {'ordenar': 'cor'}, {'q': 'a'}, {'operador': 'xor'},
])
def test_parametros_invalidos_retornam_400_padronizado(params):
    fake = FakeES(resposta_busca())
    r = cliente(fake).get('/questoes', params=params)
    assert r.status_code == 400
    assert r.json()['erro']['codigo'] == 'parametro_invalido' and r.json()['erro']['detalhes']
    assert fake.chamadas == []  # nem chega ao Elasticsearch


def test_busca_exige_texto():
    assert cliente(FakeES()).get('/busca').status_code == 400


def test_janela_maxima_retorna_400():
    r = cliente(FakeES(resposta_busca())).get('/questoes', params={'pagina': 1001, 'tamanho': 10})
    assert r.status_code == 400 and 'excede' in r.json()['erro']['mensagem']


def test_interdisciplinar_conta_cursos():
    agg = {'took': 3, 'hits': {'total': {'value': 5}, 'hits': []}, 'aggregations': {'cursos': {'buckets': [
        {'key': 'Agronomia', 'doc_count': 3, 'relevancia_max': {'value': 4.1}, 'areas': {'buckets': [{'key': 'Agronomia'}]},
         'exemplos': {'hits': {'hits': [hit(1, 'Agronomia', 4.1)]}}},
        {'key': 'Arquitetura e Urbanismo', 'doc_count': 2, 'relevancia_max': {'value': 3.0},
         'areas': {'buckets': [{'key': 'Arquitetura e Urbanismo'}]}, 'exemplos': {'hits': {'hits': [hit(2, 'Arquitetura e Urbanismo', 3.0)]}}}]}}}
    fake = FakeES(agg)
    r = cliente(fake).get('/busca/interdisciplinar', params={'q': 'ética', 'ano': 2023, 'exemplos': 1})
    j = r.json()
    assert r.status_code == 200 and j['numero_cursos'] == 2 and j['interdisciplinar'] is True
    assert [c['curso'] for c in j['cursos']] == ['Agronomia', 'Arquitetura e Urbanismo']
    k = corpo(fake)
    assert k['size'] == 0 and k['aggs']['cursos']['aggs']['exemplos']['top_hits']['size'] == 1


def test_interdisciplinar_um_curso_nao_e_interdisciplinar():
    agg = {'took': 1, 'hits': {'total': {'value': 1}, 'hits': []}, 'aggregations': {'cursos': {'buckets': [
        {'key': 'Agronomia', 'doc_count': 1, 'relevancia_max': {'value': 1.0}, 'areas': {'buckets': []},
         'exemplos': {'hits': {'hits': [hit()]}}}]}}}
    j = cliente(FakeES(agg)).get('/busca/interdisciplinar', params={'q': 'solo'}).json()
    assert j['numero_cursos'] == 1 and j['interdisciplinar'] is False


def test_estatisticas_formata_agregacoes():
    por_ano = {'buckets': [{'key': 2023, 'doc_count': 2}]}
    resp = {'took': 2, 'hits': {'total': {'value': 80}, 'hits': []}, 'aggregations': {
        'por_curso': {'buckets': [{'key': 'Agronomia', 'doc_count': 40}, {'key': 'Arquitetura e Urbanismo', 'doc_count': 40}]},
        'por_ano': {'buckets': [{'key': 2023, 'doc_count': 80}]}, 'por_area': {'buckets': []},
        'por_tipo_questao': {'buckets': [{'key': 'objetiva', 'doc_count': 76}, {'key': 'discursiva', 'doc_count': 4}]},
        'por_tipo_formacao': {'buckets': [{'key': 'FG', 'doc_count': 80}]},
        'competencia_por_ano': {'buckets': [{'key': 'C1', 'doc_count': 2, 'por_ano': por_ano}]},
        'curso_por_ano': {'buckets': [{'key': 'Agronomia', 'doc_count': 40, 'por_ano': {'buckets': [{'key': 2023, 'doc_count': 40}]}}]},
        'anuladas': {'doc_count': 1}, 'cursos_distintos': {'value': 2}, 'sem_competencia': {'doc_count': 80}}}
    fake = FakeES(resp)
    r = cliente(fake).get('/estatisticas', params={'ano': 2023})
    j = r.json()
    assert r.status_code == 200 and j['total_questoes'] == 80 and j['cursos_distintos'] == 2
    assert j['por_curso'][0] == {'chave': 'Agronomia', 'total': 40}
    assert j['competencia_por_ano'][0]['por_ano'] == [{'chave': 2023, 'total': 2}]
    assert j['sem_competencia'] == 80 and j['anuladas'] == 1
    assert corpo(fake)['size'] == 0


def test_detalhe_ok_404_e_id_invalido():
    fake = FakeES({'_id': ID, '_source': hit()['_source'] | {'alternativas': [{'letra': 'A', 'texto': 't'}]}})
    c = cliente(fake)
    r = c.get(f'/questoes/{ID}')
    assert r.status_code == 200 and r.json()['alternativas'][0]['letra'] == 'A' and len(r.json()['enunciado']) > 300
    assert c.get('/questoes/abc').status_code == 400
    meta = ApiResponseMeta(status=404, http_version='1.1', headers=HttpHeaders(), duration=0.0,
                           node=NodeConfig('http', 'localhost', 9200))
    c2 = cliente(FakeES(erro=NotFoundError('nf', meta, {})))
    r = c2.get(f'/questoes/{ID}')
    assert r.status_code == 404 and r.json()['erro']['codigo'] == 'nao_encontrado'


def test_elasticsearch_fora_do_ar_retorna_503():
    r = cliente(FakeES(erro=TransportConnectionError('down'))).get('/busca', params={'q': 'solo'})
    assert r.status_code == 503 and r.json()['erro']['codigo'] == 'elasticsearch_indisponivel'


def test_rota_inexistente_404_padronizado():
    r = cliente(FakeES()).get('/nao-existe')
    assert r.status_code == 404 and 'erro' in r.json()


def test_saude():
    j = cliente(FakeES({'count': 280})).get('/saude').json()
    assert j == {'status': 'ok', 'elasticsearch': 'ok', 'indice': CFG.indice, 'documentos': 280}


def test_indice_padrao_e_v4_e_variavel_propria_da_api(monkeypatch):
    monkeypatch.delenv('API_ELASTICSEARCH_INDEX', raising=False)
    monkeypatch.setenv('ELASTICSEARCH_INDEX', 'enade-questoes-v1')  # variável do pipeline é ignorada
    assert config.carregar().indice == 'enade-questoes-v4'
    monkeypatch.setenv('API_ELASTICSEARCH_INDEX', 'outro-indice')
    assert config.carregar().indice == 'outro-indice'


def test_swagger_e_openapi_documentam_os_endpoints():
    c = cliente(FakeES())
    assert c.get('/docs').status_code == 200
    spec = c.get('/openapi.json').json()
    assert spec['openapi'].startswith('3.')
    for rota in ('/questoes', '/busca', '/busca/interdisciplinar', '/estatisticas', '/filtros', '/questoes/{id}', '/saude'):
        assert rota in spec['paths'], rota
    resp = spec['paths']['/questoes']['get']['responses']
    assert {'200', '400', '503'} <= set(resp)
    nomes = {p['name'] for p in spec['paths']['/questoes']['get']['parameters']}
    assert {'curso', 'ano', 'area', 'tipo_questao', 'q', 'pagina', 'tamanho', 'sinonimos'} <= nomes
