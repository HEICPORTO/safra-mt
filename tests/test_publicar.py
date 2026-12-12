"""Testes da montagem dos documentos do Firestore (sem internet)."""

import json

import pandas as pd

from safra import publicar


def _dados():
    base = pd.DataFrame(
        {
            "cod_municipio": ["1", "1", "2", "2"],
            "municipio": ["Sorriso - MT", "Sorriso - MT", "Lucas do Rio Verde - MT", "Lucas do Rio Verde - MT"],
            "uf": ["MT"] * 4,
            "ano": [2024, 2025, 2024, 2025],
            "area_colhida_ha": [1000.0, 1100.0, 900.0, 950.0],
            "produtividade_sc_ha": [60.0, 62.0, 58.0, 59.5],
        }
    )
    centros = pd.DataFrame({"cod_municipio": ["1", "2"], "lat": [-12.5, -13.0], "lon": [-55.7, -55.9]})
    prev = pd.DataFrame(
        {
            "cod_municipio": ["1", "2"], "ano_safra": [2027, 2027], "fase": [1, 1], "fase_nome": ["plantio"] * 2,
            "previsao_sc_ha": [61.234, 58.8], "inferior_sc_ha": [52.0, 50.1], "superior_sc_ha": [70.4, 67.5],
            "tendencia_sc_ha": [60.5, 58.0], "ultima_safra_sc_ha": [62.0, 59.5], "atualizado_em": ["2026-12-12"] * 2,
        }
    )
    return base, centros, prev


def test_limpar_nome_tira_a_sigla_da_uf():
    assert publicar.limpar_nome("Sorriso - MT") == "Sorriso"
    assert publicar.limpar_nome("Alta Floresta D'Oeste - RO") == "Alta Floresta D'Oeste"
    assert publicar.limpar_nome("Santa Rita") == "Santa Rita"


def test_catalogo_tem_nome_uf_e_coordenadas():
    base, centros, _ = _dados()
    doc = publicar.documento_catalogo(base, centros)
    itens = json.loads(doc["dados_json"])
    assert doc["n"] == 2
    assert itens["1"] == ["Sorriso", "MT", -12.5, -55.7]


def test_previsoes_um_documento_por_safra_com_todos_os_municipios():
    _, _, prev = _dados()
    docs = publicar.documentos_previsoes(prev)
    assert list(docs) == ["previsoes/2027"]
    d = docs["previsoes/2027"]
    assert d["fase_nome"] == "plantio" and d["n"] == 2
    assert json.loads(d["dados_json"])["1"] == [61.2, 52.0, 70.4, 60.5, 62.0]


def test_municipio_tem_historico_e_previsao():
    base, centros, prev = _dados()
    docs = publicar.documentos_municipios(base, centros, prev)
    d = docs["municipios/1"]
    assert d["nome"] == "Sorriso"
    assert json.loads(d["historico_json"]) == [[2024, 60.0], [2025, 62.0]]
    assert json.loads(d["previsoes_json"])["2027"]["previsao"] == 61.2
    assert json.loads(d["backtest_json"]) == []


def test_municipio_com_backtest_por_fase():
    base, centros, prev = _dados()
    fases = pd.DataFrame(
        {
            "fase": [1, 6, 1, 6], "cod_municipio": ["1"] * 4, "uf": ["MT"] * 4, "ano": [2024, 2024, 2025, 2025],
            "real": [60.0, 60.0, 62.0, 62.0], "tendencia_linear": [58.0] * 4, "conjunto": [59.0, 60.5, 61.0, 62.5],
        }
    )
    d = publicar.documentos_municipios(base, centros, prev, fases)["municipios/1"]
    assert d["backtest_colunas"] == ["ano", "real", "tendencia", "fase1", "fase6"]
    assert json.loads(d["backtest_json"])[0] == [2024, 60.0, 58.0, 59.0, 60.5]


def test_desempenho_resume_as_fases():
    desempenho = pd.DataFrame(
        {
            "fase": [1, 1], "fase_nome": ["plantio"] * 2, "baseline": ["tendencia_linear", "conjunto"],
            "mae_sc_ha": [8.0, 7.0], "r2": [0.1, 0.3],
        }
    )
    larguras = pd.DataFrame({"fase": [1], "uf": ["BR"], "meia_largura": [11.234]})
    imp = pd.DataFrame({"fase": [1, 1], "variavel": ["a", "b"], "importancia": [3.0, 1.0]})
    d = publicar.documento_desempenho(desempenho, larguras, imp, "2010-2025")
    fase = json.loads(d["fases_json"])[0]
    assert fase["ganho_pct"] == 12.5 and fase["mae_modelo"] == 7.0
    assert json.loads(d["larguras_json"]) == {"1": {"BR": 11.23}}
    assert json.loads(d["importancia_json"])["1"][0] == ["a", 75.0]


def test_conferir_tamanho_acusa_documento_gigante():
    docs = {"a/b": {"x": "y" * (publicar.LIMITE_BYTES + 10)}, "a/c": {"x": "ok"}}
    assert publicar.conferir_tamanho(docs) == ["a/b"]
