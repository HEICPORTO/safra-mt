"""Testes das variáveis e da validação do aprendizado de máquina (dados sintéticos)."""

import numpy as np
import pandas as pd

from safra import aprendizado, modelo


def _base(n_anos=20, cod="1", uf="MT", semente=0):
    rng = np.random.default_rng(semente)
    anos = np.arange(2000, 2000 + n_anos)
    return pd.DataFrame(
        {
            "cod_municipio": cod,
            "municipio": "A",
            "uf": uf,
            "ano": anos,
            "area_colhida_ha": 100.0,
            "rendimento_kg_ha": 3000.0,
            modelo.ALVO: 40 + 0.5 * (anos - 2000) + rng.normal(0, 2, n_anos),
            "prec_total_mm": 1000 + rng.normal(0, 100, n_anos),
            "dias_secos": 40 + rng.normal(0, 5, n_anos),
        }
    )


def _centros(cod="1"):
    return pd.DataFrame({"cod_municipio": [cod], "lat": [-12.0], "lon": [-55.0]})


def test_baselines_expansivos_iguais_aos_baselines_por_ano():
    base = _base()
    exp = aprendizado.baselines_expansivos(base).set_index("ano")
    prev = modelo.avaliar_baselines(base, ano_inicio_teste=2006).set_index("ano")
    for col in ["tendencia_linear", "media_5_safras", "media_historica"]:
        assert np.allclose(exp.loc[prev.index, col], prev[col], atol=1e-8)


def test_features_nao_usam_o_futuro():
    base = _base()
    antes = aprendizado.montar_features(base, _centros())
    alterada = base.copy()
    alterada.loc[alterada["ano"] == 2019, [modelo.ALVO, "prec_total_mm"]] = [99.0, 5000.0]
    depois = aprendizado.montar_features(alterada, _centros())
    # tudo antes de 2019 tem que ficar idêntico quando só a última safra muda
    a = antes[antes["ano"] < 2019].reset_index(drop=True)
    d = depois[depois["ano"] < 2019].reset_index(drop=True)
    colunas = aprendizado.nomes_features(a) + ["delta"]
    pd.testing.assert_frame_equal(a[colunas], d[colunas])


def test_delta_e_real_menos_tendencia():
    feat = aprendizado.montar_features(_base(), _centros())
    assert np.allclose(feat["delta"], feat[modelo.ALVO] - feat["tendencia_linear"])
    assert feat["ano"].min() >= 2005  # precisa de 5 safras de histórico


def test_intervalo_conformal_cobre_perto_do_nivel_e_nao_olha_o_futuro():
    rng = np.random.default_rng(1)
    linhas = []
    for ano in range(2010, 2020):
        for i in range(400):
            real = 50 + rng.normal(0, 5)
            linhas.append({"cod_municipio": str(i), "uf": "MT", "ano": ano, "real": real,
                           "conjunto": 50.0})
    p = pd.DataFrame(linhas)
    r = aprendizado.intervalos_conformais(p, nivel=0.8, janela=5, minimo_por_uf=200)
    assert r.loc[r["ano"] == 2010, "intervalo_inf"].isna().all()  # primeiro ano: sem intervalo
    cobertura, largura = aprendizado.cobertura_intervalo(r)
    assert 0.75 < cobertura < 0.85
    assert largura > 0


def test_conjunto_e_a_media_dos_modelos():
    p = pd.DataFrame({m: [10.0 * (i + 1)] for i, m in enumerate(aprendizado.MODELOS)})
    assert aprendizado.adicionar_conjunto(p)["conjunto"].iloc[0] == 25.0
