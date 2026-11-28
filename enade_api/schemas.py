"""Modelos de resposta (aparecem no Swagger/OpenAPI)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Origem(BaseModel):
    model_config = ConfigDict(extra='ignore')
    pdf_url: str | None = None
    pdf_sha256: str | None = None
    pagina_inicial: int | None = None
    pagina_final: int | None = None


class QuestaoResumo(BaseModel):
    model_config = ConfigDict(extra='ignore')
    id: str = Field(description='SHA-256 da questão (mesmo _id do Elasticsearch).')
    ano: int
    area: str
    curso: str
    tipo_formacao: str = Field(description='FG (formação geral), CE (componente específico) ou nao_identificado.')
    numero_questao: int
    tipo_questao: str = Field(description='objetiva ou discursiva.')
    gabarito: str | None = None
    anulada: bool | None = None
    pendente_revisao: bool | None = None
    status_validacao: str | None = Field(None, description='Os dados do acervo são rascunhos técnicos até a revisão editorial.')
    enunciado_resumo: str = Field('', description='Primeiros 300 caracteres do enunciado.')
    relevancia: float | None = Field(None, description='Score BM25 (só em buscas por texto).')
    destaques: dict[str, list[str]] | None = Field(
        None, description='Trechos com <mark>termo</mark>, por campo. O texto é HTML-escapado, só <mark> é marcação.')
    origem: Origem | None = None


class QuestaoDetalhe(QuestaoResumo):
    texto_base: str | None = None
    enunciado: str
    alternativas: list[dict[str, Any]] = []
    competencias: list[str] = []
    objetos_conhecimento: list[str] = []
    alertas: list[str] = []
    midias: list[dict[str, Any]] = []
    semantica_rf04: dict[str, Any] | None = Field(
        None, description='Representação RF04 (só nas 8 questões com conferência humana). As imagens em si NÃO são servidas.')


class Paginacao(BaseModel):
    pagina: int
    tamanho: int
    total: int = Field(description='Total de questões que satisfazem a consulta (contagem exata).')
    total_paginas: int
    tem_anterior: bool
    tem_proxima: bool


class ConsultaInfo(BaseModel):
    q: str | None = None
    operador: str | None = None
    termos_expandidos: list[str] = Field([], description='Sinônimos adicionados à busca (peso 0,5).')
    filtros: dict[str, Any] = {}
    ordenar: str
    ordem: str


class RespostaBusca(BaseModel):
    consulta: ConsultaInfo
    paginacao: Paginacao
    resultados: list[QuestaoResumo]
    tempo_ms: int = Field(description='Tempo informado pelo Elasticsearch (took).')


class Bucket(BaseModel):
    chave: str | int
    total: int


class BucketAninhado(BaseModel):
    chave: str | int
    total: int
    por_ano: list[Bucket]


class RespostaEstatisticas(BaseModel):
    consulta: ConsultaInfo
    total_questoes: int
    cursos_distintos: int
    anuladas: int
    sem_competencia: int = Field(description='Questões sem competência preenchida (RF05 pendente no acervo atual).')
    por_curso: list[Bucket]
    por_ano: list[Bucket]
    por_area: list[Bucket]
    por_tipo_questao: list[Bucket]
    por_tipo_formacao: list[Bucket]
    competencia_por_ano: list[BucketAninhado]
    curso_por_ano: list[BucketAninhado]
    tempo_ms: int


class CursoRelevante(BaseModel):
    curso: str
    area: str | None = None
    total: int
    relevancia_max: float | None = None
    exemplos: list[QuestaoResumo]


class RespostaInterdisciplinar(BaseModel):
    consulta: ConsultaInfo
    total_questoes: int
    numero_cursos: int
    interdisciplinar: bool = Field(description='true se o termo aparece em 2 ou mais cursos.')
    cursos: list[CursoRelevante]
    tempo_ms: int


class FiltrosDisponiveis(BaseModel):
    total_questoes: int
    curso: list[Bucket]
    area: list[Bucket]
    ano: list[Bucket]
    tipo_questao: list[Bucket]
    tipo_formacao: list[Bucket]
    competencia: list[Bucket]


class Saude(BaseModel):
    status: str
    elasticsearch: str
    indice: str
    documentos: int | None = None


class Erro(BaseModel):
    codigo: str
    mensagem: str
    detalhes: Any | None = None


class RespostaErro(BaseModel):
    erro: Erro
