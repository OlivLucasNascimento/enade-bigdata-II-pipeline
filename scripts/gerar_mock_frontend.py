"""Gera frontend/mock/questoes.js (dados simulados da interface) a partir de um JSONL de questões.

Padrão: evidencias/A3_questoes_com_midias.jsonl (80 questões de 2023, versionado no Git).
Com o v4 completo (280 questões) rode, por exemplo:
    py scripts\\gerar_mock_frontend.py --entrada data\\extraidos_280_v4\\questoes.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

CAMPOS = ("id", "ano", "curso", "area", "tipo_questao", "numero_questao", "texto_base", "enunciado",
          "alternativas", "gabarito", "anulada", "pendente_revisao")


def reduzir(q: dict) -> dict:
    item = {k: q.get(k) for k in CAMPOS}
    # só mídias com arquivo de imagem (as demais são apenas coordenadas no PDF)
    item["midias"] = [{k: m.get(k) for k in ("tipo", "arquivo", "descricao", "pagina")}
                      for m in q.get("midias") or [] if m.get("arquivo")]
    return item


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entrada", default="evidencias/A3_questoes_com_midias.jsonl")
    ap.add_argument("--saida", default="frontend/mock/questoes.js")
    a = ap.parse_args()
    with open(a.entrada, encoding="utf-8") as f:
        itens = [reduzir(json.loads(l)) for l in f if l.strip()]
    destino = Path(a.saida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("// Gerado por scripts/gerar_mock_frontend.py — dados simulados da interface.\n"
                       "window.MOCK_QUESTOES = " + json.dumps(itens, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"{len(itens)} questões -> {destino} ({destino.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
