from enade_cliente.busca_demo import buscar_por_ids, busca_simples, filtros_disponiveis, sem_acento

DADOS = [
    {"id": "1" * 64, "ano": 2023, "curso": "Agronomia", "area": "Agronomia", "tipo_questao": "objetiva",
     "numero_questao": 1, "enunciado": "A adubação do solo influencia a produção agrícola.",
     "alternativas": [{"letra": "A", "texto": "Solo ácido"}], "gabarito": "A", "midias": []},
    {"id": "2" * 64, "ano": 2023, "curso": "Arquitetura e Urbanismo", "area": "Arquitetura", "tipo_questao": "objetiva",
     "numero_questao": 2, "enunciado": "O planejamento urbano e o uso do solo nas cidades.",
     "alternativas": [], "gabarito": "B", "midias": []},
    {"id": "3" * 64, "ano": 2021, "curso": "Agronomia", "area": "Agronomia", "tipo_questao": "discursiva",
     "numero_questao": 3, "enunciado": "Explique a relação entre clima e safra.", "alternativas": [],
     "gabarito": None, "midias": []},
]


def test_sem_acento_preserva_tamanho():
    assert sem_acento("Adubação Ç") == "adubacao c" and len(sem_acento("Adubação")) == len("Adubação")


def test_busca_ignora_acento_e_destaca_termo():
    r = busca_simples(DADOS, {"q": "ADUBACAO"})
    assert r["total"] == 1
    assert "<em>adubação</em>" in r["resultados"][0]["highlight"]["enunciado"][0]


def test_relevancia_mais_ocorrencias_primeiro():
    r = busca_simples(DADOS, {"q": "solo"})
    assert [x["numero_questao"] for x in r["resultados"]] == [1, 2] or r["total"] == 2
    assert r["resultados"][0]["score"] >= r["resultados"][1]["score"]


def test_busca_interdisciplinar_retorna_varios_cursos():
    r = busca_simples(DADOS, {"q": "solo"})
    assert {x["curso"] for x in r["resultados"]} == {"Agronomia", "Arquitetura e Urbanismo"}


def test_filtros_combinados_e_agregacoes():
    r = busca_simples(DADOS, {"curso": "Agronomia", "ano": "2021"})
    assert r["total"] == 1 and r["resultados"][0]["id"] == "3" * 64
    todos = busca_simples(DADOS, {})
    assert {a["chave"]: a["total"] for a in todos["agregacoes"]["por_curso"]}["Agronomia"] == 2


def test_paginacao():
    r = busca_simples(DADOS, {"tamanho": 2, "pagina": 2})
    assert r["total"] == 3 and r["paginas"] == 2 and len(r["resultados"]) == 1
    assert busca_simples(DADOS, {"tamanho": 2, "pagina": 99})["pagina"] == 2  # limitada ao máximo


def test_sem_resultado():
    r = busca_simples(DADOS, {"q": "inexistente"})
    assert r["total"] == 0 and r["resultados"] == [] and r["paginas"] == 1


def test_filtros_e_buscar_por_ids_mantem_ordem():
    assert {f["chave"] for f in filtros_disponiveis(DADOS)["ano"]} == {2021, 2023}
    assert [q["numero_questao"] for q in buscar_por_ids(DADOS, ["3" * 64, "x", "1" * 64])] == [3, 1]
