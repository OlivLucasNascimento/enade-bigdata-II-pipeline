import io
import json

import pytest

from enade_cliente.exportacao import exportar_json, exportar_pdf

Q = [
    {"id": "a" * 64, "ano": 2023, "curso": "Agronomia", "area": "Agronomia", "tipo_questao": "objetiva",
     "numero_questao": 7, "texto_base": "Texto base com <tags> & símbolos.",
     "enunciado": "Qual a função da adubação?\nI. Nutrir o solo\nII. Aumentar a produção",
     "alternativas": [{"letra": "A", "texto": "Apenas I"}, {"letra": "B", "texto": "I e II ≥ 1"}],
     "gabarito": "B", "anulada": False, "pendente_revisao": True,
     "midias": [{"tipo": "pagina_pdf_renderizada", "arquivo": "data/midias/p/figura.png", "descricao": "Gráfico"}]},
    {"id": "b" * 64, "ano": 2021, "curso": "Arquitetura e Urbanismo", "area": "Arquitetura", "tipo_questao": "discursiva",
     "numero_questao": 2, "enunciado": "Discuta o planejamento urbano.", "alternativas": [], "gabarito": None,
     "pendente_revisao": False, "midias": []},
]


def texto_pdf(dados: bytes) -> str:
    pypdf = pytest.importorskip("pypdf")
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(dados)).pages)


def n_imagens(dados: bytes) -> int:
    pypdf = pytest.importorskip("pypdf")
    return sum(len(p.images) for p in pypdf.PdfReader(io.BytesIO(dados)).pages)


def png(caminho):
    from PIL import Image

    caminho.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (600, 400), (30, 120, 200)).save(caminho)


def test_json_envelope_e_acentos():
    doc = json.loads(exportar_json(Q).decode("utf-8"))
    assert doc["total"] == 2 and doc["questoes"][0]["id"] == "a" * 64
    assert "aviso" in doc  # há questão pendente de revisão
    assert "símbolos" in exportar_json(Q).decode("utf-8")  # ensure_ascii=False


def test_json_sem_aviso_quando_tudo_revisado():
    q = [dict(Q[1])]
    assert "aviso" not in json.loads(exportar_json(q))


def test_pdf_valido_com_conteudo(tmp_path):
    dados = exportar_pdf(Q, raiz_dados=tmp_path)
    assert dados[:5] == b"%PDF-"
    t = texto_pdf(dados)
    for esperado in ("Questão 7", "Agronomia", "ENADE 2023", "adubação", "Gabarito: B", "Questão 2", "símbolos"):
        assert esperado in t, esperado
    assert "<tags>" in t  # markup do reportlab foi escapado, não interpretado
    assert "imagem indisponível" in t  # figura.png não existe em tmp_path


def test_pdf_embute_imagem_existente(tmp_path):
    png(tmp_path / "data/midias/p/figura.png")
    dados = exportar_pdf(Q, raiz_dados=tmp_path)
    assert n_imagens(dados) == 1
    assert "imagem indisponível" not in texto_pdf(dados)


@pytest.mark.parametrize("caminho", ["../fora.png", "/etc/passwd.png", "data/../../fora.png", "data/midias/x.txt"])
def test_pdf_recusa_caminhos_fora_da_raiz(tmp_path, caminho):
    png(tmp_path.parent / "fora.png")
    q = [dict(Q[0], midias=[{"arquivo": caminho}])]
    dados = exportar_pdf(q, raiz_dados=tmp_path)
    assert n_imagens(dados) == 0 and "imagem indisponível" in texto_pdf(dados)


def test_pdf_lista_vazia():
    assert "Nenhuma questão" in texto_pdf(exportar_pdf([]))
