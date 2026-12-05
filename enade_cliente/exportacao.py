"""RF21 — Exportação da lista de questões em JSON ou PDF.

``questoes`` é uma lista de documentos no formato do índice ``enade-questoes-v4``
(``_source`` do Elasticsearch). As funções devolvem ``bytes`` prontos para download.

As imagens do PDF vêm de ``midias[].arquivo`` (ex.: ``data/midias/a3_paginas/x_p03.png``),
resolvidas a partir de ``raiz_dados`` (a pasta do projeto que contém ``data/``). Esses
arquivos NÃO estão no Git; sem eles o PDF sai com um aviso no lugar da imagem.
"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.sax.saxutils import escape

AVISO_RASCUNHO = (
    "Questões extraídas automaticamente de provas oficiais do ENADE (INEP). "
    "Itens marcados com pendente_revisao=true ainda não passaram por revisão editorial completa."
)
EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg"}
_MARCADOR_LISTA = re.compile(r"^(?:[IVX]+\s*[.)-]|[a-eA-E]\)|\d+\s*[.)]|[•\-–])\s")


# --------------------------------------------------------------------------- JSON
def exportar_json(questoes: Sequence[dict[str, Any]], *, gerado_em: datetime | None = None) -> bytes:
    agora = (gerado_em or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    envelope: dict[str, Any] = {
        "formato": "enade-lista-questoes",
        "versao": 1,
        "gerado_em": agora,
        "total": len(questoes),
        "questoes": list(questoes),
    }
    if any(q.get("pendente_revisao") for q in questoes):
        envelope["aviso"] = AVISO_RASCUNHO
    return json.dumps(envelope, ensure_ascii=False, indent=2).encode("utf-8")


# --------------------------------------------------------------------------- PDF
def _registrar_fonte() -> tuple[str, str]:
    """Fonte TrueType com acentos e símbolos; cai para Helvetica se nada for encontrado."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    import reportlab

    vera = Path(reportlab.__file__).parent / "fonts"
    candidatos = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
        (str(vera / "Vera.ttf"), str(vera / "VeraBd.ttf")),
    ]
    for normal, negrito in candidatos:
        if Path(normal).is_file() and Path(negrito).is_file():
            try:
                pdfmetrics.registerFont(TTFont("ENADE", normal))
                pdfmetrics.registerFont(TTFont("ENADE-Bold", negrito))
                pdfmetrics.registerFontFamily("ENADE", normal="ENADE", bold="ENADE-Bold",
                                              italic="ENADE", boldItalic="ENADE-Bold")
                return "ENADE", "ENADE-Bold"
            except Exception:  # fonte corrompida: tenta a próxima
                continue
    return "Helvetica", "Helvetica-Bold"


def _texto(valor: Any) -> str:
    """Texto de origem -> markup seguro do reportlab. Quebras de linha de PDF viram espaço,
    exceto antes de itens de lista (I., II., a), 1.)."""
    if valor is None:
        return ""
    linhas = str(valor).replace("\r", "").split("\n")
    saida = ""
    for linha in linhas:
        linha = linha.strip()
        if not linha:
            saida += "<br/><br/>" if saida and not saida.endswith("<br/>") else ""
            continue
        if not saida or saida.endswith("<br/>"):
            saida += escape(linha)
        elif _MARCADOR_LISTA.match(linha):
            saida += "<br/>" + escape(linha)
        else:
            saida += " " + escape(linha)
    return saida


def _resolver_imagem(raiz: Path | None, arquivo: str) -> Path | None:
    """Caminho do arquivo dentro de ``raiz``; recusa caminhos absolutos e ``..``."""
    if raiz is None or not isinstance(arquivo, str) or not arquivo:
        return None
    relativo = Path(arquivo.replace("\\", "/"))
    if relativo.is_absolute() or relativo.suffix.lower() not in EXTENSOES_IMAGEM:
        return None
    base = raiz.resolve()
    alvo = (base / relativo).resolve()
    try:
        alvo.relative_to(base)
    except ValueError:
        return None
    return alvo if alvo.is_file() else None


def exportar_pdf(
    questoes: Iterable[dict[str, Any]],
    *,
    raiz_dados: Path | str | None = None,
    titulo: str = "Lista de questões — ENADE",
) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

    questoes = list(questoes)
    raiz = Path(raiz_dados) if raiz_dados else None
    regular, negrito = _registrar_fonte()

    base = ParagraphStyle("base", fontName=regular, fontSize=10, leading=14)
    h_doc = ParagraphStyle("doc", parent=base, fontName=negrito, fontSize=16, leading=20, spaceAfter=4)
    h_q = ParagraphStyle("q", parent=base, fontName=negrito, fontSize=11.5, leading=15,
                         spaceBefore=14, spaceAfter=2)
    meta = ParagraphStyle("meta", parent=base, fontSize=8.5, leading=11, textColor=colors.HexColor("#555555"))
    alt = ParagraphStyle("alt", parent=base, leftIndent=14, firstLineIndent=-14, spaceBefore=2)
    gab = ParagraphStyle("gab", parent=base, spaceBefore=5, fontName=negrito)
    aviso = ParagraphStyle("aviso", parent=meta, textColor=colors.HexColor("#8a5a00"), spaceAfter=6)

    largura, altura_max = A4[0] - 4 * cm, 20 * cm
    buf = io.BytesIO()

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(2 * cm, 1.2 * cm, "ENADE Big Data II — lista exportada")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm, title=titulo,
                            author="ENADE Big Data II")
    fluxo: list = [Paragraph(escape(titulo), h_doc)]
    gerado = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    fluxo.append(Paragraph(f"{len(questoes)} questão(ões) · gerado em {gerado}", meta))
    if any(q.get("pendente_revisao") for q in questoes):
        fluxo.append(Paragraph(escape(AVISO_RASCUNHO), aviso))
    if not questoes:
        fluxo.append(Paragraph("Nenhuma questão selecionada.", base))

    for q in questoes:
        cab = f"Questão {q.get('numero_questao', '?')} — {q.get('curso', '')} — ENADE {q.get('ano', '')}"
        bloco: list = [Paragraph(_texto(cab), h_q),
                       Paragraph(_texto(f"{q.get('area', '')} · {q.get('tipo_questao', '')} · id {str(q.get('id', ''))[:12]}"), meta)]
        fluxo.append(KeepTogether(bloco))
        if q.get("texto_base"):
            fluxo.append(Paragraph(_texto(q["texto_base"]), base))
            fluxo.append(Spacer(1, 4))
        fluxo.append(Paragraph(_texto(q.get("enunciado")), base))
        for a in q.get("alternativas") or []:
            fluxo.append(Paragraph(_texto(f"{a.get('letra', '?')}) {a.get('texto', '')}"), alt))
        if q.get("anulada"):
            fluxo.append(Paragraph("Questão ANULADA pelo INEP.", gab))
        elif q.get("gabarito"):
            fluxo.append(Paragraph(f"<b>Gabarito:</b> {escape(str(q['gabarito']))}", gab))
        elif q.get("tipo_questao") == "objetiva":
            fluxo.append(Paragraph("Gabarito não vinculado.", meta))

        vistos: set[str] = set()
        for m in q.get("midias") or []:
            arquivo = m.get("arquivo") if isinstance(m, dict) else None
            if not arquivo or arquivo in vistos:
                continue
            vistos.add(arquivo)
            caminho = _resolver_imagem(raiz, arquivo)
            try:
                if caminho is None:
                    raise FileNotFoundError(arquivo)
                larg, alt_img = ImageReader(str(caminho)).getSize()
                escala = min(largura / larg, altura_max / alt_img, 1.0)
                fluxo.append(Spacer(1, 6))
                fluxo.append(Image(str(caminho), width=larg * escala, height=alt_img * escala))
                if m.get("descricao"):
                    fluxo.append(Paragraph(_texto(m["descricao"]), meta))
            except Exception:
                fluxo.append(Paragraph(_texto(f"[imagem indisponível: {arquivo}]"), meta))

    doc.build(fluxo, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()


def nome_arquivo(formato: str) -> str:
    return f"questoes_enade_{datetime.now().strftime('%Y%m%d_%H%M')}.{formato}"
