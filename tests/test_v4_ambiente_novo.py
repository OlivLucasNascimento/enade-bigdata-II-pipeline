from unittest.mock import MagicMock

import pytest

from scripts import indexar_v4_rf04 as v4


def test_ambiente_padrao_exige_indices_anteriores():
    es = MagicMock()
    es.indices.exists.return_value = False

    with pytest.raises(ValueError, match="Indice anterior ausente"):
        v4.snapshots_anteriores(es)


def test_ambiente_novo_permite_indices_ausentes():
    es = MagicMock()
    es.indices.exists.return_value = False

    resultado = v4.snapshots_anteriores(
        es, ambiente_novo=True
    )

    assert resultado == {
        nome: {"existe": False}
        for nome in v4.ANTERIORES
    }

    es.count.assert_not_called()


def test_ambiente_novo_preserva_verificacao_de_indices_existentes():
    es = MagicMock()
    existente = v4.ANTERIORES[0]

    es.indices.exists.side_effect = (
        lambda index: index == existente
    )
    es.count.return_value = {"count": 0}
    es.search.return_value = {"hits": {"hits": []}}

    resultado = v4.snapshots_anteriores(
        es, ambiente_novo=True
    )

    assert resultado[existente]["count"] == 0
    assert "sha256_id_e_documento" in resultado[existente]

    for nome in v4.ANTERIORES[1:]:
        assert resultado[nome] == {"existe": False}
