"""Executa consultas no Elasticsearch e converte as respostas para o contrato da API."""
from __future__ import annotations

import math
from typing import Any

from enade_api import consultas as c
from enade_api import sinonimos

RESUMO_CHARS = 300


def _resumo(texto: str | None) -> str:
    t = ' '.join((texto or '').split())
    return t if len(t) <= RESUMO_CHARS else t[:RESUMO_CHARS].rstrip() + '…'


def _questao(hit: dict, completo: bool = False) -> dict:
    src = dict(hit.get('_source') or {})
    src.setdefault('id', hit.get('_id'))
    saida = {k: src.get(k) for k in ('id', 'ano', 'area', 'curso', 'tipo_formacao', 'numero_questao',
                                     'tipo_questao', 'gabarito', 'anulada', 'pendente_revisao',
                                     'status_validacao', 'origem')}
    saida['enunciado_resumo'] = _resumo(src.get('enunciado'))
    if hit.get('_score') is not None:
        saida['relevancia'] = hit['_score']
    if hit.get('highlight'):
        saida['destaques'] = hit['highlight']
    if completo:
        saida.update({'enunciado': src.get('enunciado') or '', 'texto_base': src.get('texto_base'),
                      'alternativas': src.get('alternativas') or [],
                      'competencias': src.get('competencias') or [],
                      'objetos_conhecimento': src.get('objetos_conhecimento') or [],
                      'alertas': src.get('alertas') or [], 'midias': src.get('midias') or [],
                      'semantica_rf04': src.get('semantica_rf04')})
    return saida


def _buckets(agg: dict | None) -> list[dict]:
    return [{'chave': b['key'], 'total': b['doc_count']} for b in (agg or {}).get('buckets', [])]


def _aninhados(agg: dict | None) -> list[dict]:
    return [{'chave': b['key'], 'total': b['doc_count'], 'por_ano': _buckets(b.get('por_ano'))}
            for b in (agg or {}).get('buckets', [])]


def _total(resp: dict) -> int:
    t = resp['hits']['total']
    return t['value'] if isinstance(t, dict) else int(t)


def _consulta_info(q, operador, expandidos, filtros, ordenar, ordem) -> dict:
    return {'q': q, 'operador': operador if q else None, 'termos_expandidos': expandidos,
            'filtros': filtros.como_dict(), 'ordenar': ordenar, 'ordem': ordem}


def _expandir(q: str | None, usar: bool, grupos) -> list[str]:
    return sinonimos.expandir(q, grupos) if (q and usar) else []


def buscar(es, indice: str, q: str | None, filtros: c.Filtros, pagina: int, tamanho: int,
           ordenar: str, ordem: str, operador: str, destacar: bool, usar_sinonimos: bool,
           grupos=None, explicar: bool = False) -> dict:
    inicio = c.janela(pagina, tamanho)
    expandidos = _expandir(q, usar_sinonimos, grupos)
    args: dict[str, Any] = dict(
        index=indice, query=c.montar_query(q, filtros, expandidos, operador), from_=inicio, size=tamanho,
        sort=c.ordenacao(q, ordenar, ordem), track_total_hits=True,
        source={'excludes': c.EXCLUIR_NA_LISTA})
    if q and destacar:
        args['highlight'] = c.destaque()
    if q:
        # com sort por campo o ES não calcula score a menos que se peça
        args['track_scores'] = True
    if explicar:
        args['explain'] = True
    resp = es.search(**args)
    total = _total(resp)
    paginas = max(1, math.ceil(total / tamanho)) if total else 0
    return {
        'consulta': _consulta_info(q, operador, expandidos, filtros, ordenar, ordem),
        'paginacao': {'pagina': pagina, 'tamanho': tamanho, 'total': total, 'total_paginas': paginas,
                      'tem_anterior': pagina > 1, 'tem_proxima': pagina < paginas},
        'resultados': [_questao(h) for h in resp['hits']['hits']],
        'tempo_ms': resp.get('took', 0),
    }


def interdisciplinar(es, indice: str, q: str, filtros: c.Filtros, exemplos: int, operador: str,
                     usar_sinonimos: bool, grupos=None) -> dict:
    expandidos = _expandir(q, usar_sinonimos, grupos)
    resp = es.search(index=indice, query=c.montar_query(q, filtros, expandidos, operador), size=0,
                     track_total_hits=True, aggs=c.agregacoes_interdisciplinar(exemplos))
    cursos = []
    for b in resp['aggregations']['cursos']['buckets']:
        areas = b.get('areas', {}).get('buckets', [])
        cursos.append({'curso': b['key'], 'area': areas[0]['key'] if areas else None, 'total': b['doc_count'],
                       'relevancia_max': (b.get('relevancia_max') or {}).get('value'),
                       'exemplos': [_questao(h) for h in b['exemplos']['hits']['hits']]})
    return {'consulta': _consulta_info(q, operador, expandidos, filtros, 'relevancia', 'desc'),
            'total_questoes': _total(resp), 'numero_cursos': len(cursos),
            'interdisciplinar': len(cursos) >= 2, 'cursos': cursos, 'tempo_ms': resp.get('took', 0)}


def estatisticas(es, indice: str, q: str | None, filtros: c.Filtros, operador: str,
                 usar_sinonimos: bool, grupos=None) -> dict:
    expandidos = _expandir(q, usar_sinonimos, grupos)
    resp = es.search(index=indice, query=c.montar_query(q, filtros, expandidos, operador), size=0,
                     track_total_hits=True, aggs=c.agregacoes_estatisticas())
    a = resp['aggregations']
    return {'consulta': _consulta_info(q, operador, expandidos, filtros, 'relevancia' if q else 'ano', 'desc'),
            'total_questoes': _total(resp), 'cursos_distintos': a['cursos_distintos']['value'],
            'anuladas': a['anuladas']['doc_count'], 'sem_competencia': a['sem_competencia']['doc_count'],
            'por_curso': _buckets(a['por_curso']), 'por_ano': _buckets(a['por_ano']),
            'por_area': _buckets(a['por_area']), 'por_tipo_questao': _buckets(a['por_tipo_questao']),
            'por_tipo_formacao': _buckets(a['por_tipo_formacao']),
            'competencia_por_ano': _aninhados(a['competencia_por_ano']),
            'curso_por_ano': _aninhados(a['curso_por_ano']), 'tempo_ms': resp.get('took', 0)}


def filtros_disponiveis(es, indice: str) -> dict:
    resp = es.search(index=indice, query={'match_all': {}}, size=0, track_total_hits=True,
                     aggs=c.agregacoes_filtros_disponiveis())
    a = resp['aggregations']
    saida = {'total_questoes': _total(resp)}
    for nome in ('curso', 'area', 'ano', 'tipo_questao', 'tipo_formacao', 'competencia'):
        saida[nome] = _buckets(a[nome])
    return saida


def detalhe(es, indice: str, id_: str) -> dict:
    resp = es.get(index=indice, id=id_)
    return _questao(resp, completo=True)
