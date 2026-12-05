"""Cria um índice SEPARADO (enade-questoes-api-teste) com as 80 questões de 2023 já versionadas
em evidencias/, para testar a API quando o índice v4 (280) ainda não está no seu Docker.

Nunca toca em enade-questoes-v1..v4 e nunca apaga índices.
Uso:  py scripts/semear_indice_api_teste.py
      $env:API_ELASTICSEARCH_INDEX='enade-questoes-api-teste'; py -m uvicorn enade_api.main:app
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from enade_api.config import INDICES_RESERVADOS  # noqa: E402
from enade_pipeline.integracao import MAPPING  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--es-url', default='http://localhost:9200')
    ap.add_argument('--indice', default='enade-questoes-api-teste')
    ap.add_argument('--arquivo', default=str(ROOT / 'evidencias' / 'A3_questoes_com_midias.jsonl'))
    a = ap.parse_args()
    if a.indice in INDICES_RESERVADOS:
        print(f'Recusado: {a.indice} é índice do pipeline. Use outro nome.')
        return 2
    from elasticsearch import helpers
    from enade_pipeline.seguranca_servicos import criar_cliente_elasticsearch
    es = criar_cliente_elasticsearch(a.es_url, request_timeout=30)
    docs = [json.loads(l) for l in Path(a.arquivo).read_text(encoding='utf-8').splitlines() if l.strip()]
    if not es.indices.exists(index=a.indice):
        m = copy.deepcopy(MAPPING)
        m['mappings']['properties'].update({
            'status_validacao': {'type': 'keyword'}, 'revisado_humanamente': {'type': 'boolean'},
            'origem_avaliacao': {'type': 'keyword'},
            'semantica_rf04': {'type': 'object', 'enabled': False},
            'apresentacao_visual_rf04': {'type': 'object', 'enabled': False}})
        es.indices.create(index=a.indice, settings=m['settings'], mappings=m['mappings'])
        print('Índice criado:', a.indice)
    ok, erros = helpers.bulk(es, ({'_index': a.indice, '_id': d['id'], '_source': d} for d in docs),
                             raise_on_error=False)
    es.indices.refresh(index=a.indice)
    print(f'{ok} documentos enviados, {len(erros)} erros; total no índice: {es.count(index=a.indice)["count"]}')
    return 0 if not erros else 1


if __name__ == '__main__':
    raise SystemExit(main())
