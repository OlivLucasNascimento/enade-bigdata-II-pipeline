"""Busca SIMULADA sobre um JSONL, só para demonstração, testes e benchmark sem Elasticsearch.

Ela NÃO substitui a API do Integrante 1: apenas devolve o mesmo formato de resposta
descrito em docs/CONTRATO_API_CLIENTE.md, para a interface e o cache poderem ser
desenvolvidos e testados antes da API real existir.
"""
from __future__ import annotations

import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

CAMPOS_RESULTADO = (
    "id", "ano", "curso", "area", "tipo_questao", "numero_questao", "texto_base", "enunciado",
    "alternativas", "gabarito", "anulada", "pendente_revisao", "midias",
)


def carregar_jsonl(caminho: str | Path) -> list[dict[str, Any]]:
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(linha) for linha in f if linha.strip()]


def _base(c: str) -> str:
    d = unicodedata.normalize("NFD", c)
    return d[0] if d else c


def sem_acento(texto: str) -> str:
    """Minúsculas e sem acento, preservando o tamanho (posição a posição)."""
    return "".join(_base(c) for c in texto).lower()


def _texto_busca(q: Mapping[str, Any]) -> str:
    partes = [q.get("enunciado") or "", q.get("texto_base") or ""]
    partes += [a.get("texto", "") for a in q.get("alternativas") or []]
    return "\n".join(partes)


def _destacar(texto: str, termos: list[str], max_fragmentos: int = 3, janela: int = 110) -> list[str]:
    norm = sem_acento(texto)
    if len(norm) != len(texto):  # normalização mudou o tamanho: sem destaque seguro
        return []
    spans: list[tuple[int, int]] = []
    for t in termos:
        i = norm.find(t)
        while i != -1:
            spans.append((i, i + len(t)))
            i = norm.find(t, i + len(t))
    if not spans:
        return []
    spans.sort()
    fragmentos: list[str] = []
    usado_ate = -1
    for ini, _ in spans:
        if ini < usado_ate:
            continue
        a, b = max(0, ini - janela // 2), min(len(texto), ini + janela)
        trecho_spans = [(s, e) for s, e in spans if s >= a and e <= b]
        out, cursor = [], a
        for s, e in trecho_spans:
            if s < cursor:
                continue
            out += [texto[cursor:s], "<em>", texto[s:e], "</em>"]
            cursor = e
        out.append(texto[cursor:b])
        fragmentos.append(("…" if a > 0 else "") + "".join(out).replace("\n", " ") + ("…" if b < len(texto) else ""))
        usado_ate = b
        if len(fragmentos) >= max_fragmentos:
            break
    return fragmentos


def _contar(itens: list[dict], campo: str) -> list[dict[str, Any]]:
    c = Counter(q[campo] for q in itens if q.get(campo) not in (None, ""))
    return [{"chave": k, "total": n} for k, n in sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))]


def _int(valor: Any, padrao: int, minimo: int, maximo: int) -> int:
    try:
        return max(minimo, min(maximo, int(valor)))
    except (TypeError, ValueError):
        return padrao


def busca_simples(questoes: list[dict[str, Any]], params: Mapping[str, Any]) -> dict[str, Any]:
    q_txt = (params.get("q") or "").strip()
    termos = [t for t in sem_acento(q_txt).split() if t]
    filtros = {k: params.get(k) for k in ("curso", "area", "tipo_questao") if params.get(k)}
    ano = params.get("ano")

    achados: list[tuple[float, dict[str, Any], list[str]]] = []
    for q in questoes:
        if any(str(q.get(k)) != str(v) for k, v in filtros.items()):
            continue
        if ano not in (None, "") and str(q.get("ano")) != str(ano):
            continue
        score, frag = 1.0, []
        if termos:
            norm = sem_acento(_texto_busca(q))
            if not all(t in norm for t in termos):
                continue
            score = float(sum(norm.count(t) for t in termos))
            frag = _destacar(q.get("enunciado") or "", termos) or _destacar(_texto_busca(q), termos)
        achados.append((score, q, frag))

    achados.sort(key=lambda x: (-x[0], -(x[1].get("ano") or 0), x[1].get("curso") or "", x[1].get("numero_questao") or 0))

    tamanho = _int(params.get("tamanho"), 10, 1, 50)
    total = len(achados)
    paginas = max(1, -(-total // tamanho))
    pagina = _int(params.get("pagina"), 1, 1, paginas)
    fatia = achados[(pagina - 1) * tamanho: pagina * tamanho]

    resultados = []
    for score, q, frag in fatia:
        item = {k: q.get(k) for k in CAMPOS_RESULTADO}
        item["score"] = round(score, 3)
        if frag:
            item["highlight"] = {"enunciado": frag}
        resultados.append(item)

    todos = [q for _, q, _ in achados]
    return {
        "total": total, "pagina": pagina, "tamanho": tamanho, "paginas": paginas,
        "resultados": resultados,
        "agregacoes": {
            "por_curso": _contar(todos, "curso"), "por_ano": _contar(todos, "ano"),
            "por_area": _contar(todos, "area"), "por_tipo": _contar(todos, "tipo_questao"),
        },
    }


def filtros_disponiveis(questoes: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    return {"curso": _contar(questoes, "curso"), "ano": sorted(_contar(questoes, "ano"), key=lambda x: x["chave"]),
            "area": _contar(questoes, "area"), "tipo_questao": _contar(questoes, "tipo_questao")}


def buscar_por_ids(questoes: list[dict[str, Any]], ids: list[str]) -> list[dict[str, Any]]:
    """Devolve as questões na ordem de ``ids`` (ignora ids que não existem)."""
    indice = {q["id"]: q for q in questoes}
    return [indice[i] for i in ids if i in indice]
