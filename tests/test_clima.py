"""Testes do módulo de clima, sem acesso à internet."""

import pandas as pd

from safra import clima


def _resposta_power(anos=range(2018, 2021)):
    """Resposta simulada da NASA POWER: uma chuva fixa, com um dado faltando (-999)."""
    datas = pd.date_range(f"{min(anos)}-01-01", f"{max(anos)}-12-31")
    chaves = [d.strftime("%Y%m%d") for d in datas]
    parametros = {
        "PRECTOTCORR": {k: 5.0 for k in chaves},
        "T2M_MAX": {k: 32.0 for k in chaves},
        "T2M_MIN": {k: 20.0 for k in chaves},
        "ALLSKY_SFC_SW_DWN": {k: 20.0 for k in chaves},
    }
    parametros["PRECTOTCORR"][chaves[300]] = -999  # dado faltando
    return {"properties": {"parameter": parametros}}


def test_centroide_de_quadrado():
    geo = {"type": "Polygon", "coordinates": [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]]}
    lat, lon = clima.centroide(geo)
    assert round(lat, 3) == 1.0 and round(lon, 3) == 1.0


def test_centroide_multipoligono_usa_o_maior():
    pequeno = [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]
    grande = [[[10, 10], [20, 10], [20, 20], [10, 20], [10, 10]]]
    lat, lon = clima.centroide({"type": "MultiPolygon", "coordinates": [pequeno, grande]})
    assert lat > 14 and lon > 14


def test_centros_municipios_le_codigo():
    geo = {
        "features": [
            {
                "properties": {"codarea": "5107925"},
                "geometry": {"type": "Polygon", "coordinates": [[[-56, -13], [-55, -13], [-55, -12], [-56, -12], [-56, -13]]]},
            }
        ]
    }
    df = clima.centros_municipios(geo)
    assert df.loc[0, "cod_municipio"] == "5107925"
    assert round(df.loc[0, "lat"], 1) == -12.5


def test_url_power_tem_parametros_e_periodo():
    url = clima.montar_url_power(-12.5, -55.7, "19810101", "20241231")
    assert "PRECTOTCORR" in url and "latitude=-12.5" in url and "start=19810101" in url


def test_clima_diario_troca_menos_999_por_vazio():
    diario = clima.clima_diario(_resposta_power())
    assert diario["prec_mm"].isna().sum() == 1
    assert {"data", "prec_mm", "tmax_c", "tmin_c", "rad_mj"} <= set(diario.columns)


def test_variaveis_safra_janela_e_total():
    diario = clima.clima_diario(_resposta_power())
    safra = clima.variaveis_safra(diario)
    # 2018-01-01..2020-12-31: safra 2019 e 2020 estão completas; 2018 e 2021 não
    assert list(safra["ano"]) == [2019, 2020]
    linha = safra[safra["ano"] == 2019].iloc[0]
    # outubro a abril = 212 dias a 5 mm = 1060, menos 1 dia sem dado (28/10/2018) = 1055
    assert round(linha["prec_total_mm"]) == 1055
    assert linha["dias_secos"] == 0
    assert "prec_out_mm" in safra.columns and "rad_abr_mj" in safra.columns
