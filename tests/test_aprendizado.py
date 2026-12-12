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


def _base_mensal(n_anos=15, semente=0):
    """Base sintética com chuva mensal, para testar as fases."""
    rng = np.random.default_rng(semente)
    b = _base(n_anos=n_anos, semente=semente)
    from safra import clima

    for m in clima.MESES_SAFRA:
        nome = clima.NOME_MES[m]
        b[f"prec_{nome}_mm"] = 150 + rng.normal(0, 30, len(b))
        b[f"tmax_{nome}_c"] = 31 + rng.normal(0, 1, len(b))
        b[f"tmin_{nome}_c"] = 20 + rng.normal(0, 1, len(b))
        b[f"rad_{nome}_mj"] = 20 + rng.normal(0, 1, len(b))
    return b


def test_colunas_da_fase_so_tem_meses_ja_fechados():
    feat = aprendizado.montar_features(_base_mensal(), _centros())
    plantio = aprendizado.colunas_da_fase(feat, 1)
    assert "prec_out_mm" in plantio and "prec_nov_mm" in plantio
    assert "prec_dez_mm" not in plantio and "tmax_fev_c" not in plantio
    assert "prec_total_mm" not in plantio and "dias_secos" not in plantio
    assert "acum1_prec_mm" in plantio and "acum1_prec_mm_anom" in plantio
    completa = aprendizado.colunas_da_fase(feat, 6)
    assert "prec_abr_mm" in completa and "prec_total_mm" in completa
    assert not any(c.startswith("acum") for c in completa)


def test_fases_vao_acrescentando_variaveis():
    feat = aprendizado.montar_features(_base_mensal(), _centros())
    tamanhos = [len(aprendizado.colunas_da_fase(feat, k)) for k in sorted(aprendizado.FASES)]
    assert tamanhos == sorted(tamanhos)


def test_acumulado_da_fase_soma_os_meses_certos():
    feat = aprendizado.montar_features(_base_mensal(), _centros())
    linha = feat.iloc[0]
    assert abs(linha["acum2_prec_mm"] - (linha["prec_out_mm"] + linha["prec_nov_mm"] + linha["prec_dez_mm"])) < 1e-9


def test_tabela_meia_largura_tem_brasil_e_ufs_com_dados():
    linhas = []
    for ano in range(2015, 2020):
        for i in range(300):
            linhas.append({"fase": 1, "uf": "MT" if i < 290 else "AC", "ano": ano, "real": 50.0, "conjunto": 48.0})
    t = aprendizado.tabela_meia_largura(pd.DataFrame(linhas), minimo_por_uf=200)
    assert set(t["uf"]) == {"BR", "MT"}  # AC tem poucos dados: usa o do Brasil
    assert abs(t.loc[t["uf"] == "BR", "meia_largura"].iloc[0] - 2.0) < 1e-9


def test_safra_sem_produtividade_nao_contamina_o_historico():
    base = _base(n_anos=15)
    prever = base[base["ano"] == 2014].copy()  # a safra "a prever"
    prever[modelo.ALVO] = np.nan
    historico = base[base["ano"] < 2014]
    com = aprendizado.baselines_expansivos(pd.concat([historico, prever], ignore_index=True))
    so_hist = aprendizado.baselines_expansivos(historico)
    linha = com[com["ano"] == 2014].iloc[0]
    # a tendência de 2014 vem só das safras observadas até 2013
    x = historico["ano"].to_numpy()
    y = historico[modelo.ALVO].to_numpy()
    esperado = np.polyval(np.polyfit(x, y, 1), 2014)
    assert abs(linha["tendencia_linear"] - esperado) < 1e-6
    assert abs(linha["media_5_safras"] - y[-5:].mean()) < 1e-9
    assert abs(linha["ultima_safra"] - y[-1]) < 1e-9
    assert len(so_hist) == len(historico)


def test_pular_uma_safra_usa_a_ultima_observada():
    base = _base(n_anos=15)
    faltando = base[base["ano"] != 2013].copy()  # IBGE ainda não publicou 2013, por exemplo
    alvo = base[base["ano"] == 2014].copy()
    alvo[modelo.ALVO] = np.nan
    r = aprendizado.baselines_expansivos(pd.concat([faltando[faltando["ano"] < 2013], alvo], ignore_index=True))
    linha = r[r["ano"] == 2014].iloc[0]
    ultima = base.loc[base["ano"] == 2012, modelo.ALVO].iloc[0]
    assert abs(linha["ultima_safra"] - ultima) < 1e-9


def test_safras_a_prever_por_epoca_do_ano():
    from datetime import date

    # dezembro de 2026: a safra 2027 começou e a 2026 (colhida em jan-abr) o IBGE ainda não publicou
    assert aprendizado.safras_a_prever(date(2026, 12, 12), 2025) == [2026, 2027]
    # em fevereiro de 2027 a safra em andamento é a 2027
    assert aprendizado.safras_a_prever(date(2027, 2, 10), 2025) == [2026, 2027]
    # se o IBGE já publicou 2026, só resta a safra em andamento
    assert aprendizado.safras_a_prever(date(2027, 10, 5), 2026) == [2027, 2028]
    assert aprendizado.safras_a_prever(date(2027, 6, 1), 2026) == [2027]


def test_fase_da_safra_pelos_meses_fechados():
    cols = {f"prec_{m}_mm": np.nan for m in ["out", "nov", "dez", "jan", "fev", "mar", "abr"]}
    linhas = pd.DataFrame([{**cols, "ano": 2027, "prec_out_mm": 100.0, "prec_nov_mm": 120.0}] * 10)
    assert aprendizado.fase_da_safra(linhas, 2027) == 1  # outubro e novembro fechados: plantio
    linhas["prec_dez_mm"] = 130.0
    assert aprendizado.fase_da_safra(linhas, 2027) == 2
    assert aprendizado.fase_da_safra(linhas, 2030) == 0  # safra sem dados
