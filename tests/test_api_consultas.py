"""Testes puros (sem Elasticsearch) do construtor de consultas da API."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enade_api import consultas as c, sinonimos  # noqa: E402


def test_sem_texto_e_sem_filtro_usa_match_all():
    assert c.montar_query(None, c.Filtros()) == {'match_all': {}}


def test_filtros_combinam_and_entre_campos_e_or_entre_valores():
    f = c.Filtros(curso=['Agronomia', 'Arquitetura e Urbanismo'], ano=[2023], tipo_questao=['objetiva'],
                  area=['Agronomia'], tipo_formacao=['FG'], anulada=False)
    cl = c.clausulas_filtro(f)
    assert {'terms': {'curso': ['Agronomia', 'Arquitetura e Urbanismo']}} in cl
    assert {'terms': {'ano': [2023]}} in cl
    assert {'terms': {'tipo_questao': ['objetiva']}} in cl
    assert {'terms': {'area': ['Agronomia']}} in cl
    assert {'term': {'anulada': False}} in cl
    assert c.montar_query(None, f)['bool']['filter'] == cl


def test_filtro_vazio_nao_gera_clausula_e_eco_so_do_que_foi_aplicado():
    f = c.Filtros(ano=[2021])
    assert c.clausulas_filtro(f) == [{'terms': {'ano': [2021]}}]
    assert f.como_dict() == {'ano': [2021]}


def test_texto_usa_campos_com_boost_frase_e_filtro_dentro_do_bool():
    q = c.montar_query('desigualdade social', c.Filtros(ano=[2023]))
    b = q['bool']
    mm = b['must'][0]['bool']['should'][0]['multi_match']
    assert mm['query'] == 'desigualdade social' and 'enunciado^3' in mm['fields'] and mm['operator'] == 'or'
    assert b['should'][0]['multi_match']['type'] == 'phrase'
    assert b['filter'] == [{'terms': {'ano': [2023]}}]


def test_sinonimos_entram_com_peso_menor():
    q = c.consulta_texto('ética', ['moral', 'deontologia'])
    alternativas = q['bool']['must'][0]['bool']['should']
    assert len(alternativas) == 2 and alternativas[1]['multi_match']['boost'] == 0.5
    assert alternativas[1]['multi_match']['query'] == 'moral deontologia'


def test_operador_invalido_levanta():
    with pytest.raises(ValueError):
        c.consulta_texto('x', None, 'xor')


def test_highlight_escapa_html_e_usa_mark():
    h = c.destaque()
    assert h['pre_tags'] == ['<mark>'] and h['post_tags'] == ['</mark>'] and h['encoder'] == 'html'
    assert set(h['fields']) == set(c.CAMPOS_DESTAQUE)


def test_ordenacao_termina_com_id_para_paginacao_estavel():
    assert c.ordenacao('x', 'relevancia', 'desc')[0] == {'_score': 'desc'}
    for args in (('x', 'relevancia', 'desc'), (None, 'relevancia', 'desc'), (None, 'curso', 'asc')):
        assert c.ordenacao(*args)[-1] == {'id': 'asc'}
    assert c.ordenacao(None, 'curso', 'asc')[0] == {'curso': 'asc'}


def test_janela_de_paginacao():
    assert c.janela(1, 10) == 0 and c.janela(3, 10) == 20
    assert c.janela(1000, 10) == 9990  # 9990 + 10 = 10000: ainda dentro
    with pytest.raises(ValueError):
        c.janela(1001, 10)


def test_agregacoes_cobrem_rf15():
    a = c.agregacoes_estatisticas()
    assert a['por_curso']['terms']['field'] == 'curso'
    assert a['competencia_por_ano']['terms']['field'] == 'competencias'
    assert a['competencia_por_ano']['aggs']['por_ano']['terms']['field'] == 'ano'
    assert a['curso_por_ano']['aggs']['por_ano']['terms']['order'] == {'_key': 'asc'}


def test_interdisciplinar_agrupa_por_curso_e_ordena_por_relevancia():
    a = c.agregacoes_interdisciplinar(3)['cursos']
    assert a['terms']['field'] == 'curso' and a['terms']['order'] == {'relevancia_max': 'desc'}
    assert a['aggs']['exemplos']['top_hits']['size'] == 3
    assert a['aggs']['relevancia_max']['max']['script']['source'] == '_score'


def test_sinonimos_expandem_sem_repetir_o_que_ja_esta_na_consulta():
    assert sinonimos.expandir('ética profissional') == ['moral', 'deontologia']
    assert sinonimos.expandir('ética e moral') == ['deontologia']
    assert 'sgbd' in sinonimos.expandir('banco de dados relacional')
    assert sinonimos.expandir('termo sem grupo') == []
    # fronteira de palavra: "ia" não pode casar dentro de "anarquia"
    assert 'inteligência artificial' not in sinonimos.expandir('anarquia')
