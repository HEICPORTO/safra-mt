"""Etapa 2: clima por município (NASA POWER) e variáveis por safra.

Fluxo:
    1. baixar a malha dos municípios de MT (IBGE) e calcular o centro de cada um
    2. baixar o clima diário de cada centro (NASA POWER, 1981 em diante)
    3. resumir por safra: a safra do ano Y cobre de outubro (Y-1) a abril (Y),
       a janela de plantio, desenvolvimento e enchimento de grãos da soja no Brasil
       (no Centro-Sul o ciclo termina antes; no Sul e no Matopiba vai até abril/maio).
"""

from __future__ import annotations

import calendar
import time

import pandas as pd
import requests

from safra import config

MALHA_URL = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/estados/{uf}"
    "?intrarregiao=municipio&qualidade=minima&formato=application/vnd.geo+json"
)
POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"

# Parâmetro NASA POWER -> nome da coluna
PARAMETROS = {
    "PRECTOTCORR": "prec_mm",       # chuva diária (mm)
    "T2M_MAX": "tmax_c",            # temperatura máxima (°C)
    "T2M_MIN": "tmin_c",            # temperatura mínima (°C)
    "ALLSKY_SFC_SW_DWN": "rad_mj",  # radiação solar (MJ/m²/dia)
}
SEM_DADO = -999

# Meses da safra, na ordem do ciclo (outubro do ano anterior até abril)
MESES_SAFRA = [10, 11, 12, 1, 2, 3, 4]
NOME_MES = {10: "out", 11: "nov", 12: "dez", 1: "jan", 2: "fev", 3: "mar", 4: "abr"}

ANO_INICIO = 1981  # início da série diária da NASA POWER


# ---------------------------------------------------------------- centros
def _centroide_anel(anel: list[list[float]]) -> tuple[float, float, float]:
    """Centroide e área (assinada) de um anel de polígono, no plano lon/lat."""
    area = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(anel, anel[1:] + anel[:1]):
        cruz = x0 * y1 - x1 * y0
        area += cruz
        cx += (x0 + x1) * cruz
        cy += (y0 + y1) * cruz
    area /= 2
    if area == 0:
        xs = [p[0] for p in anel]
        ys = [p[1] for p in anel]
        return sum(xs) / len(xs), sum(ys) / len(ys), 0.0
    return cx / (6 * area), cy / (6 * area), area


def centroide(geometria: dict) -> tuple[float, float]:
    """Centro (lat, lon) de um Polygon ou MultiPolygon do GeoJSON."""
    if geometria["type"] == "Polygon":
        poligonos = [geometria["coordinates"]]
    elif geometria["type"] == "MultiPolygon":
        poligonos = geometria["coordinates"]
    else:
        raise ValueError(f"Geometria não suportada: {geometria['type']}")

    soma_area = soma_x = soma_y = 0.0
    for poligono in poligonos:
        x, y, area = _centroide_anel(poligono[0])  # só o anel externo
        peso = abs(area)
        soma_area += peso
        soma_x += x * peso
        soma_y += y * peso
    if soma_area == 0:
        x, y, _ = _centroide_anel(poligonos[0][0])
        return y, x
    return soma_y / soma_area, soma_x / soma_area


def centros_municipios(geojson: dict) -> pd.DataFrame:
    """Tabela cod_municipio, lat, lon a partir da malha municipal do IBGE."""
    linhas = []
    for feicao in geojson["features"]:
        props = feicao.get("properties", {})
        codigo = props.get("codarea") or props.get("CD_MUN") or props.get("codigo")
        lat, lon = centroide(feicao["geometry"])
        linhas.append({"cod_municipio": str(codigo), "lat": round(lat, 4), "lon": round(lon, 4)})
    return pd.DataFrame(linhas)


CABECALHOS = {"User-Agent": "Mozilla/5.0 (compatible; safra-mt/0.1; +https://github.com/HEICPORTO/safra-mt)", "Accept": "application/json"}


def baixar_malha(uf: int, tentativas: int = 3) -> dict:
    url = MALHA_URL.format(uf=uf)
    ultimo_erro = None
    for i in range(tentativas):
        try:
            r = requests.get(url, timeout=120, headers=CABECALHOS)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            ultimo_erro = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Falha ao baixar a malha municipal: {ultimo_erro}")


# ------------------------------------------------------------------ clima
def montar_url_power(lat: float, lon: float, inicio: str, fim: str) -> str:
    parametros = ",".join(PARAMETROS)
    return (
        f"{POWER_URL}?parameters={parametros}&community=AG"
        f"&longitude={lon}&latitude={lat}&start={inicio}&end={fim}&format=JSON"
    )


def baixar_clima(lat: float, lon: float, inicio: str, fim: str, tentativas: int = 4) -> dict:
    url = montar_url_power(lat, lon, inicio, fim)
    ultimo_erro = None
    for i in range(tentativas):
        try:
            r = requests.get(url, timeout=180)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            ultimo_erro = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"Falha ao baixar clima ({lat}, {lon}): {ultimo_erro}")


def clima_diario(resposta: dict) -> pd.DataFrame:
    """Converte a resposta da NASA POWER em tabela diária (-999 vira vazio)."""
    series = resposta["properties"]["parameter"]
    quadro = pd.DataFrame({nome: pd.Series(series[cod]) for cod, nome in PARAMETROS.items()})
    quadro.index = pd.to_datetime(quadro.index, format="%Y%m%d")
    quadro.index.name = "data"
    quadro = quadro.where(quadro != SEM_DADO)
    return quadro.sort_index().reset_index()


# ------------------------------------------------------------- por safra
def _ano_safra(data: pd.Series) -> pd.Series:
    """Safra do ano Y: outubro a dezembro de Y-1 e janeiro a abril de Y."""
    return data.dt.year + (data.dt.month >= 10).astype(int)


def variaveis_safra(diario: pd.DataFrame) -> pd.DataFrame:
    """Resume o clima diário de um município em uma linha por safra.

    Colunas: ano, prec_total_mm, dias_secos, e por mês (out..abr):
    prec_<mes>_mm, tmax_<mes>_c, tmin_<mes>_c, rad_<mes>_mj.
    Safras incompletas (faltando algum mês da janela) são descartadas.
    """
    d = diario[diario["data"].dt.month.isin(MESES_SAFRA)].copy()
    d["ano"] = _ano_safra(d["data"])
    d["mes"] = d["data"].dt.month

    mensal = d.groupby(["ano", "mes"]).agg(
        prec=("prec_mm", "sum"),
        tmax=("tmax_c", "mean"),
        tmin=("tmin_c", "mean"),
        rad=("rad_mj", "mean"),
        dias=("prec_mm", "count"),
    )
    mensal = mensal.reset_index()

    largo = mensal.pivot(index="ano", columns="mes")
    saida = pd.DataFrame(index=largo.index)
    for mes in MESES_SAFRA:
        nome = NOME_MES[mes]
        saida[f"prec_{nome}_mm"] = largo[("prec", mes)]
        saida[f"tmax_{nome}_c"] = largo[("tmax", mes)]
        saida[f"tmin_{nome}_c"] = largo[("tmin", mes)]
        saida[f"rad_{nome}_mj"] = largo[("rad", mes)]

    saida["prec_total_mm"] = saida[[f"prec_{NOME_MES[m]}_mm" for m in MESES_SAFRA]].sum(axis=1)

    secos = d.assign(seco=(d["prec_mm"] < 1).astype(int)).groupby("ano")["seco"].sum()
    saida["dias_secos"] = secos

    # descarta safras com meses faltando
    completo = mensal.groupby("ano")["mes"].nunique() == len(MESES_SAFRA)
    saida = saida[completo.reindex(saida.index, fill_value=False)]
    return saida.reset_index()


def variaveis_safra_parcial(diario: pd.DataFrame) -> pd.DataFrame:
    """Como `variaveis_safra`, mas aceita safras em andamento.

    Só entram meses **completos** (um mês pela metade distorceria a soma de chuva). Os meses
    que ainda não terminaram ficam vazios (NaN), assim como o total da safra e os dias
    secos. Safras sem nenhum mês completo são descartadas.
    """
    d = diario[diario["data"].dt.month.isin(MESES_SAFRA)].copy()
    d["ano"] = _ano_safra(d["data"])
    d["mes"] = d["data"].dt.month

    mensal = d.groupby(["ano", "mes"]).agg(
        prec=("prec_mm", "sum"),
        tmax=("tmax_c", "mean"),
        tmin=("tmin_c", "mean"),
        rad=("rad_mj", "mean"),
        linhas=("prec_mm", "size"),
    ).reset_index()
    ano_calendario = mensal["ano"] - (mensal["mes"] >= 10).astype(int)
    dias_do_mes = [calendar.monthrange(int(a), int(m))[1] for a, m in zip(ano_calendario, mensal["mes"])]
    mensal = mensal[mensal["linhas"] == pd.Series(dias_do_mes, index=mensal.index)]
    if mensal.empty:
        return pd.DataFrame()

    largo = mensal.pivot(index="ano", columns="mes")
    saida = pd.DataFrame(index=largo.index)
    for mes in MESES_SAFRA:
        nome = NOME_MES[mes]
        for variavel, sufixo in (("prec", "mm"), ("tmax", "c"), ("tmin", "c"), ("rad", "mj")):
            coluna = f"{variavel}_{nome}_{sufixo}"
            saida[coluna] = largo[(variavel, mes)] if (variavel, mes) in largo.columns else float("nan")

    prec_cols = [f"prec_{NOME_MES[m]}_mm" for m in MESES_SAFRA]
    saida["prec_total_mm"] = saida[prec_cols].sum(axis=1, min_count=len(prec_cols))

    completas = saida["prec_total_mm"].notna()
    secos = d.assign(seco=(d["prec_mm"] < 1).astype(int)).groupby("ano")["seco"].sum()
    saida["dias_secos"] = secos.reindex(saida.index).where(completas)
    return saida.reset_index()
