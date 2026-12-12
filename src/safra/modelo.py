"""Etapa 3: tabela de treino e modelos de referência (baselines).

Os baselines são as previsões mais simples possíveis. Qualquer modelo de aprendizado de
máquina só se justifica se ganhar deles. A avaliação é temporal: para prever a safra do
ano T, cada baseline enxerga apenas os anos anteriores a T (nunca o futuro).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

ALVO = "produtividade_sc_ha"
MINIMO_HISTORICO = 5  # safras anteriores necessárias para prever um município


# ------------------------------------------------------------------ base
def montar_base(pam: pd.DataFrame, clima: pd.DataFrame) -> pd.DataFrame:
    """Une produtividade (IBGE) e clima (NASA POWER) por município e safra.

    Remove valores impossíveis de produtividade (provável erro de digitação ou de
    área) e municípios sem clima.
    """
    colunas_pam = [
        "cod_municipio", "municipio", "uf", "ano",
        "area_colhida_ha", "rendimento_kg_ha", ALVO,
    ]
    base = pam[colunas_pam].merge(clima, on=["cod_municipio", "ano"], how="inner")
    base = base[(base[ALVO] >= 5) & (base[ALVO] <= 100)]
    return base.sort_values(["cod_municipio", "ano"]).reset_index(drop=True)


# ------------------------------------------------------------- baselines
def _previsoes_municipio(grupo: pd.DataFrame, anos_teste: list[int]) -> list[dict]:
    """Previsões de cada baseline para um município, ano a ano, só com o passado."""
    linhas = []
    anos = grupo["ano"].to_numpy()
    y = grupo[ALVO].to_numpy()
    for ano in anos_teste:
        alvo = grupo.loc[grupo["ano"] == ano, ALVO]
        if alvo.empty:
            continue
        passado = anos < ano
        if passado.sum() < MINIMO_HISTORICO:
            continue
        xp, yp = anos[passado], y[passado]

        media = yp.mean()
        ultimos5 = yp[-5:].mean()
        # Tendência linear: reta ajustada nos anos anteriores, estendida até `ano`
        coef = np.polyfit(xp, yp, 1)
        tendencia = float(np.polyval(coef, ano))

        linhas.append(
            {
                "ano": int(ano),
                "real": float(alvo.iloc[0]),
                "media_historica": float(media),
                "media_5_safras": float(ultimos5),
                "tendencia_linear": tendencia,
            }
        )
    return linhas


def avaliar_baselines(base: pd.DataFrame, ano_inicio_teste: int = 2010) -> pd.DataFrame:
    """Previsão de cada baseline para cada município e safra de teste.

    Devolve uma linha por município e ano de teste, com a coluna `real` e uma coluna
    por baseline.
    """
    anos_teste = sorted(a for a in base["ano"].unique() if a >= ano_inicio_teste)
    resultado = []
    for cod, grupo in base.groupby("cod_municipio", sort=False):
        grupo = grupo.sort_values("ano")
        for linha in _previsoes_municipio(grupo, anos_teste):
            linha["cod_municipio"] = cod
            linha["uf"] = grupo["uf"].iloc[0]
            resultado.append(linha)
    return pd.DataFrame(resultado)


BASELINES = ["media_historica", "media_5_safras", "tendencia_linear"]


def metricas(
    previsoes: pd.DataFrame, por: str | None = None, colunas: list[str] | None = None
) -> pd.DataFrame:
    """MAE, RMSE, MAPE e R² de cada coluna de previsão (geral, ou agrupado por `por`).

    Por padrão avalia os baselines; passe `colunas` para avaliar outras previsões.
    """
    nomes = colunas or BASELINES

    def calcular(df: pd.DataFrame) -> pd.DataFrame:
        linhas = []
        for nome in nomes:
            erro = df[nome] - df["real"]
            ss_res = float((erro**2).sum())
            ss_tot = float(((df["real"] - df["real"].mean()) ** 2).sum())
            linhas.append(
                {
                    "baseline": nome,
                    "n": len(df),
                    "mae_sc_ha": float(erro.abs().mean()),
                    "rmse_sc_ha": float(np.sqrt((erro**2).mean())),
                    "mape_pct": float((erro.abs() / df["real"]).mean() * 100),
                    "r2": 1 - ss_res / ss_tot if ss_tot > 0 else float("nan"),
                }
            )
        return pd.DataFrame(linhas)

    if por is None:
        return calcular(previsoes)
    partes = []
    for chave, df in previsoes.groupby(por):
        tabela = calcular(df)
        tabela.insert(0, por, chave)
        partes.append(tabela)
    return pd.concat(partes, ignore_index=True)
