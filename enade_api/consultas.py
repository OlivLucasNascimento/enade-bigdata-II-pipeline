"""Construção PURA das consultas Elasticsearch (sem rede), fácil de testar.

Campos do índice v4 usados (ver enade_pipeline.integracao.MAPPING):
  keyword: curso, area, tipo_questao, tipo_formacao, competencias, gabarito, id
  integer: ano, numero_questao | boolean: anulada, pendente_revisao
  text (analisador brazilian): enunciado, texto_base, alternativas.texto, midias.descricao
"""
from __future__ import annotations

from dataclasses import dataclass, field

LIMITE_JANELA = 10_000  # index.max_result_window padrão do Elasticsearch

CAMPOS_TEXTO = ['enunciado^3', 'texto_base^2', 'alternativas.texto', 'midias.descricao']
CAMPOS_DESTAQUE = ['enunciado', 'texto_base', 'alternativas.texto', 'midias.descricao']

# Campos pesados que a listagem não devolve (o detalhe devolve tudo).
EXCLUIR_NA_LISTA = ['texto_base', 'alternativas', 'midias', 'semantica_rf04',
                    'apresentacao_visual_rf04']
CAMPOS_ORDENACAO = {'ano': 'ano', 'curso': 'curso', 'numero_questao': 'numero_questao'}


@dataclass
class Filtros:
    curso: list[str] = field(default_factory=list)
    area: list[str] = field(default_factory=list)
    ano: list[int] = field(default_factory=list)
    tipo_questao: list[str] = field(default_factory=list)
    tipo_formacao: list[str] = field(default_factory=list)
    competencia: list[str] = field(default_factory=list)
    anulada: bool | None = None
    pendente_revisao: bool | None = None

    def como_dict(self) -> dict:
        """Apenas filtros efetivamente aplicados (eco na resposta)."""
        saida = {}
        for k in ('curso', 'area', 'ano', 'tipo_questao', 'tipo_formacao', 'competencia'):
            v = getattr(self, k)
            if v:
                saida[k] = v
        for k in ('anulada', 'pendente_revisao'):
            if getattr(self, k) is not None:
                saida[k] = getattr(self, k)
        return saida


def clausulas_filtro(f: Filtros) -> list[dict]:
    """Filtros combinam com AND entre campos e OR entre valores do mesmo campo."""
    campos = {'curso': 'curso', 'area': 'area', 'ano': 'ano', 'tipo_questao': 'tipo_questao',
              'tipo_formacao': 'tipo_formacao', 'competencia': 'competencias'}
    clausulas = [{'terms': {campo: getattr(f, nome)}} for nome, campo in campos.items() if getattr(f, nome)]
    if f.anulada is not None:
        clausulas.append({'term': {'anulada': f.anulada}})
    if f.pendente_revisao is not None:
        clausulas.append({'term': {'pendente_revisao': f.pendente_revisao}})
    return clausulas


def consulta_texto(q: str, expandidos: list[str] | None = None, operador: str = 'or') -> dict:
    """Relevância BM25 com boost por campo + bônus para frase próxima (slop 2).

    - `best_fields` com tie_breaker: o melhor campo manda, os demais desempatam.
    - sinônimos entram como cláusula alternativa com peso menor (0,5), então o
      termo original sempre ranqueia acima de um resultado só por sinônimo.
    """
    if operador not in ('and', 'or'):
        raise ValueError('operador deve ser and ou or')
    principal = {'multi_match': {'query': q, 'type': 'best_fields', 'fields': CAMPOS_TEXTO,
                                 'operator': operador, 'tie_breaker': 0.3}}
    alternativas = [principal]
    if expandidos:
        alternativas.append({'multi_match': {'query': ' '.join(expandidos), 'type': 'best_fields',
                                             'fields': CAMPOS_TEXTO, 'operator': 'or',
                                             'tie_breaker': 0.3, 'boost': 0.5}})
    return {'bool': {
        'must': [{'bool': {'should': alternativas, 'minimum_should_match': 1}}],
        'should': [{'multi_match': {'query': q, 'type': 'phrase', 'fields': ['enunciado^4', 'texto_base^2'],
                                    'slop': 2, 'boost': 2}}],
    }}


def montar_query(q: str | None, f: Filtros, expandidos: list[str] | None = None, operador: str = 'or') -> dict:
    filtros = clausulas_filtro(f)
    if q:
        corpo = consulta_texto(q, expandidos, operador)
        corpo['bool']['filter'] = filtros
        return corpo
    return {'bool': {'filter': filtros}} if filtros else {'match_all': {}}


def destaque(fragmentos: int = 2) -> dict:
    # encoder html: o texto vem de PDF e pode ter <, > ou &; só <mark> é marcação nossa.
    return {'pre_tags': ['<mark>'], 'post_tags': ['</mark>'], 'encoder': 'html',
            'fields': {c: {'number_of_fragments': fragmentos if c != 'alternativas.texto' else 3,
                           'fragment_size': 160} for c in CAMPOS_DESTAQUE}}


def ordenacao(q: str | None, ordenar: str, ordem: str) -> list:
    """Sempre termina com `id` para a paginação ser estável entre páginas."""
    if ordenar == 'relevancia' and q:
        return [{'_score': 'desc'}, {'ano': 'desc'}, {'id': 'asc'}]
    if ordenar in CAMPOS_ORDENACAO:
        return [{CAMPOS_ORDENACAO[ordenar]: ordem}, {'ano': 'desc'}, {'numero_questao': 'asc'}, {'id': 'asc'}]
    return [{'ano': 'desc'}, {'curso': 'asc'}, {'numero_questao': 'asc'}, {'id': 'asc'}]


def janela(pagina: int, tamanho: int) -> int:
    """Offset da página; levanta ValueError se passar da janela do Elasticsearch."""
    inicio = (pagina - 1) * tamanho
    if inicio + tamanho > LIMITE_JANELA:
        raise ValueError(f'pagina*tamanho excede {LIMITE_JANELA} resultados; refine os filtros')
    return inicio


def agregacoes_estatisticas() -> dict:
    return {
        'por_curso': {'terms': {'field': 'curso', 'size': 100}},
        'por_ano': {'terms': {'field': 'ano', 'size': 50, 'order': {'_key': 'asc'}}},
        'por_area': {'terms': {'field': 'area', 'size': 100}},
        'por_tipo_questao': {'terms': {'field': 'tipo_questao', 'size': 10}},
        'por_tipo_formacao': {'terms': {'field': 'tipo_formacao', 'size': 10}},
        # RF15: histograma de competência no tempo (competência x ano)
        'competencia_por_ano': {'terms': {'field': 'competencias', 'size': 50},
                                'aggs': {'por_ano': {'terms': {'field': 'ano', 'size': 50, 'order': {'_key': 'asc'}}}}},
        'curso_por_ano': {'terms': {'field': 'curso', 'size': 100},
                          'aggs': {'por_ano': {'terms': {'field': 'ano', 'size': 50, 'order': {'_key': 'asc'}}}}},
        'anuladas': {'filter': {'term': {'anulada': True}}},
        'cursos_distintos': {'cardinality': {'field': 'curso'}},
        'sem_competencia': {'missing': {'field': 'competencias'}},
    }


def agregacoes_filtros_disponiveis() -> dict:
    return {nome: {'terms': {'field': campo, 'size': 200, 'order': {'_key': 'asc'}}}
            for nome, campo in [('curso', 'curso'), ('area', 'area'), ('ano', 'ano'),
                                ('tipo_questao', 'tipo_questao'), ('tipo_formacao', 'tipo_formacao'),
                                ('competencia', 'competencias')]}


def agregacoes_interdisciplinar(exemplos: int) -> dict:
    """RF14: agrupa os acertos por curso; ordena cursos pela melhor relevância."""
    return {'cursos': {
        'terms': {'field': 'curso', 'size': 100, 'order': {'relevancia_max': 'desc'}},
        'aggs': {
            'relevancia_max': {'max': {'script': {'source': '_score'}}},
            'areas': {'terms': {'field': 'area', 'size': 1}},
            'exemplos': {'top_hits': {'size': exemplos, 'highlight': destaque(1),
                                      '_source': {'excludes': EXCLUIR_NA_LISTA}}},
        }}}
