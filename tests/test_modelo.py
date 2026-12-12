"""Testes da base de treino e dos baselines, com dados sintéticos."""

import numpy as np
import pandas as pd

from safra import modelo


def _pam(anos, produtividade):
    return pd.DataFrame(
        {
            "cod_municipio": "5107925",
            "municipio": "Sorriso",
            "uf": "MT",
            "ano": list(anos),
            "area_colhida_ha": 1000.0,
            "rendimento_kg_ha": [p * 60 for p in produtividade],
            "produtividade_sc_ha": list(produtividade),
        }
    )


def _clima(anos):
    return pd.DataFrame({"cod_municipio": "5107925", "ano": list(anos), "prec_total_mm": 1000.0})


def test_montar_base_une_e_remove_valores_impossiveis():
    anos = [2000, 2001, 2002]
    pam = _pam(anos, [50.0, 500.0, 55.0])  # 500 sc/ha é impossível
    base = modelo.montar_base(pam, _clima(anos))
    assert list(base["ano"]) == [2000, 2002]
    assert "prec_total_mm" in base.columns


def test_montar_base_descarta_municipio_sem_clima():
    pam = _pam([2000, 2001], [50.0, 52.0])
    clima = _clima([2000])
    assert list(modelo.montar_base(pam, clima)["ano"]) == [2000]


def test_tendencia_linear_acerta_serie_com_tendencia_perfeita():
    anos = range(2000, 2021)
    prod = [40 + 0.5 * (a - 2000) for a in anos]  # sobe 0,5 sc/ha por ano
    base = modelo.montar_base(_pam(anos, prod), _clima(anos))
    prev = modelo.avaliar_baselines(base, ano_inicio_teste=2015)
    assert np.allclose(prev["tendencia_linear"], prev["real"], atol=1e-6)
    # a média histórica fica sempre abaixo, porque a série só sobe
    assert (prev["media_historica"] < prev["real"]).all()


def test_baseline_nao_usa_o_futuro():
    anos = list(range(2000, 2016))
    prod = [50.0] * len(anos)
    prod[-1] = 90.0  # a última safra é muito diferente
    base = modelo.montar_base(_pam(anos, prod), _clima(anos))
    prev = modelo.avaliar_baselines(base, ano_inicio_teste=2015)
    linha = prev[prev["ano"] == 2015].iloc[0]
    assert linha["real"] == 90.0
    assert round(linha["media_historica"], 6) == 50.0  # não "viu" o 90


def test_exige_historico_minimo():
    anos = list(range(2010, 2014))  # só 4 safras
    base = modelo.montar_base(_pam(anos, [50.0] * 4), _clima(anos))
    prev = modelo.avaliar_baselines(base, ano_inicio_teste=2010)
    assert prev.empty


def test_metricas_de_previsao_perfeita_e_com_erro():
    df = pd.DataFrame(
        {
            "uf": ["MT"] * 3,
            "real": [50.0, 60.0, 70.0],
            "media_historica": [50.0, 60.0, 70.0],
            "media_5_safras": [55.0, 65.0, 75.0],
            "tendencia_linear": [50.0, 60.0, 70.0],
        }
    )
    m = modelo.metricas(df).set_index("baseline")
    assert m.loc["media_historica", "mae_sc_ha"] == 0
    assert m.loc["media_5_safras", "mae_sc_ha"] == 5
    assert m.loc["media_historica", "r2"] == 1
    por_uf = modelo.metricas(df, por="uf")
    assert set(por_uf["uf"]) == {"MT"}
