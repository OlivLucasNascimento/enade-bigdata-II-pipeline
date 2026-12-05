"""Carrega questões de um JSONL num índice de AMOSTRA do Elasticsearch, só para ensaiar o benchmark
e a demo enquanto o índice oficial enade-questoes-v4 não existe na sua máquina.

NÃO substitui o v4: a amostra padrão tem 80 questões de 2023 (evidencias/A3_questoes_com_midias.jsonl).
Números medidos nela são de ensaio e não devem ir para o relatório como resultado final.

    docker compose up -d --wait elasticsearch
    py scripts\\carregar_amostra_es.py
    py scripts\\benchmark_cache.py --fonte es --indice enade-questoes-amostra --repeticoes 30
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arquivo", default=str(RAIZ / "evidencias" / "A3_questoes_com_midias.jsonl"))
    ap.add_argument("--indice", default="enade-questoes-amostra")
    ap.add_argument("--es-url", default=None, help="padrão: ELASTICSEARCH_URL ou http://localhost:9200")
    ap.add_argument("--recriar", action="store_true", help="apaga e recria o índice de amostra")
    a = ap.parse_args()

    # Trava de segurança: o projeto proíbe apagar os índices oficiais (v1..v4).
    if "amostra" not in a.indice:
        sys.exit("Por segurança, este script só grava em índices com 'amostra' no nome.")

    from elasticsearch import Elasticsearch, helpers

    from enade_pipeline.integracao import MAPPING

    es = Elasticsearch(a.es_url or os.environ.get("ELASTICSEARCH_URL", "http://localhost:9200"))
    with open(a.arquivo, encoding="utf-8") as f:
        docs = [json.loads(linha) for linha in f if linha.strip()]

    if es.indices.exists(index=a.indice):
        if not a.recriar:
            sys.exit(f"O índice '{a.indice}' já existe. Use --recriar para apagá-lo e carregar de novo.")
        es.indices.delete(index=a.indice)
    es.indices.create(index=a.indice, settings=MAPPING["settings"], mappings=MAPPING["mappings"])
    helpers.bulk(es, ({"_index": a.indice, "_id": d["id"], "_source": d} for d in docs), raise_on_error=True)
    es.indices.refresh(index=a.indice)
    print(f"{es.count(index=a.indice)['count']} documentos em '{a.indice}' (origem: {a.arquivo})")


if __name__ == "__main__":
    main()
