"""Etapa 4: modelos de aprendizado de máquina para a produtividade municipal.

Ideia central: em vez de prever a produtividade direto, o modelo prevê o **desvio em relação
à tendência do município** (real - tendência linear). A tendência já captura a evolução
tecnológica de longo prazo; o clima explica o que sobra (anos bons e anos de seca).

Nada do futuro entra nas variáveis: tendência, médias e "anomalias de clima" de cada safra
são calculadas só com as safras anteriores do mesmo município.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from safra import clima, modelo

ALVO = modelo.ALVO
MINIMO_HISTORICO = modelo.MINIMO_HISTORICO
_X0 = 1980  # origem do eixo do tempo, só para estabilidade numérica


# ------------------------------------------------------- baselines por ano
def baselines_expansivos(base: pd.DataFrame) -> pd.DataFrame:
    """Para cada município e safra, os baselines calculados só com o passado.

    Devolve as colunas: tendencia_linear, media_5_safras, media_historica, ultima_safra,
    n_passado. Equivale ao que `modelo.avaliar_baselines` calcula, mas para todos os anos
    de uma vez (usa somas acumuladas em vez de ajustar uma reta por ano).
    """
    d = base.sort_values(["cod_municipio", "ano"]).copy()
    g = d.groupby("cod_municipio", sort=False)
    x = (d["ano"] - _X0).astype(float)
    y = d[ALVO].astype(float)

    d["_x"], d["_y"] = x, y
    d["_xx"], d["_xy"] = x * x, x * y
    g = d.groupby("cod_municipio", sort=False)
    # somas acumuladas até a safra anterior
    n = g["_x"].transform(lambda s: s.expanding().count().shift(1))
    sx = g["_x"].transform(lambda s: s.cumsum().shift(1))
    sy = g["_y"].transform(lambda s: s.cumsum().shift(1))
    sxx = g["_xx"].transform(lambda s: s.cumsum().shift(1))
    sxy = g["_xy"].transform(lambda s: s.cumsum().shift(1))

    var = n * sxx - sx**2
    inclinacao = (n * sxy - sx * sy) / var.where(var > 0)
    media_x, media_y = sx / n, sy / n
    d["tendencia_linear"] = media_y + inclinacao * (x - media_x)
    d["media_historica"] = media_y
    d["media_5_safras"] = g["_y"].transform(lambda s: s.shift(1).rolling(5).mean())
    d["ultima_safra"] = g["_y"].shift(1)
    d["n_passado"] = n

    ok = d["n_passado"] >= MINIMO_HISTORICO
    colunas = ["tendencia_linear", "media_5_safras", "media_historica", "ultima_safra"]
    d.loc[~ok, colunas] = np.nan
    return d.drop(columns=["_x", "_y", "_xx", "_xy"])


# ---------------------------------------------------------------- features
def colunas_clima(base: pd.DataFrame) -> list[str]:
    return [c for c in base.columns if c.startswith(("prec_", "tmax_", "tmin_", "rad_", "dias_secos"))]


def montar_features(base: pd.DataFrame, centros: pd.DataFrame) -> pd.DataFrame:
    """Tabela de treino do aprendizado de máquina: uma linha por município e safra.

    Colunas: as variáveis (FEATURES), o alvo `delta` (real - tendência) e `tendencia_linear`.
    Linhas sem histórico suficiente ficam de fora.
    """
    d = baselines_expansivos(base)
    d = d.merge(centros[["cod_municipio", "lat", "lon"]], on="cod_municipio", how="left")
    d = d.sort_values(["cod_municipio", "ano"]).reset_index(drop=True)

    # Anomalia de clima: valor da safra menos a média das safras anteriores do município
    cols = colunas_clima(base)
    g = d.groupby("cod_municipio", sort=False)
    passado = g[cols].transform(lambda s: s.expanding().mean().shift(1))
    anomalias = (d[cols] - passado).add_suffix("_anom")
    d = pd.concat([d, anomalias], axis=1)

    d["uf_cod"] = d["uf"].map({u: i for i, u in enumerate(sorted(d["uf"].unique()))})
    d["tendencia_vs_media5"] = d["tendencia_linear"] - d["media_5_safras"]
    d["delta"] = d[ALVO] - d["tendencia_linear"]

    d = d[d["tendencia_linear"].notna() & d["media_5_safras"].notna()]
    return d.reset_index(drop=True)


def nomes_features(feat: pd.DataFrame) -> list[str]:
    excluidas = {
        "cod_municipio", "municipio", "uf", "area_colhida_ha", "rendimento_kg_ha", ALVO,
        "delta", "n_passado", "media_historica",
    }
    return [c for c in feat.columns if c not in excluidas]


# ----------------------------------------------------------------- modelos
def criar_modelos() -> dict:
    """Os modelos comparados. Importados aqui para o resto do módulo funcionar sem eles."""
    import lightgbm as lgb
    import xgboost as xgb
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return {
        "ridge": make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=50.0)),
        "random_forest": RandomForestRegressor(
            n_estimators=100, min_samples_leaf=20, max_features=0.4, max_samples=0.5,
            n_jobs=2, random_state=0,
        ),
        "xgboost": xgb.XGBRegressor(
            n_estimators=300, learning_rate=0.04, max_depth=5, subsample=0.8,
            colsample_bytree=0.7, min_child_weight=20, n_jobs=2, tree_method="hist",
            random_state=0,
        ),
        "lightgbm": lgb.LGBMRegressor(
            n_estimators=400, learning_rate=0.03, num_leaves=31, min_child_samples=40,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.7, n_jobs=2,
            random_state=0, verbose=-1,
        ),
    }


def avaliar_modelos(
    feat: pd.DataFrame,
    anos_teste: list[int],
    modelos: dict | None = None,
    imprimir: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validação temporal: para cada ano de teste, treina só com os anos anteriores.

    Devolve (previsões, importância das variáveis do LightGBM no último ano de teste).
    """
    from sklearn.base import clone

    modelos = modelos if modelos is not None else criar_modelos()
    colunas = nomes_features(feat)
    resultados = []
    importancia = pd.DataFrame()

    for ano in anos_teste:
        treino = feat[feat["ano"] < ano]
        teste = feat[feat["ano"] == ano]
        if len(treino) < 500 or teste.empty:
            continue
        saida = teste[["cod_municipio", "uf", "ano", ALVO, "tendencia_linear", "media_5_safras"]].copy()
        saida = saida.rename(columns={ALVO: "real"})

        for nome, modelo_base in modelos.items():
            m = clone(modelo_base)
            m.fit(treino[colunas], treino["delta"])
            saida[nome] = teste["tendencia_linear"].to_numpy() + m.predict(teste[colunas])
            if nome == "lightgbm":
                importancia = pd.DataFrame(
                    {"variavel": colunas, "importancia": m.booster_.feature_importance("gain")}
                ).sort_values("importancia", ascending=False)

        resultados.append(saida)
        if imprimir:
            print(f"  safra {ano}: treino {len(treino)} linhas, teste {len(teste)}", flush=True)

    return pd.concat(resultados, ignore_index=True), importancia


MODELOS = ["ridge", "random_forest", "xgboost", "lightgbm"]


def adicionar_conjunto(previsoes: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta o `conjunto`: média das previsões dos quatro modelos.

    O conjunto erra quase o mesmo que o melhor modelo isolado, mas não depende de escolher
    o vencedor olhando o teste, e por isso é o usado para os intervalos.
    """
    saida = previsoes.copy()
    saida["conjunto"] = saida[MODELOS].mean(axis=1)
    return saida


def intervalos_conformais(
    previsoes: pd.DataFrame,
    coluna: str = "conjunto",
    nivel: float = 0.8,
    janela: int = 5,
    minimo_por_uf: int = 200,
) -> pd.DataFrame:
    """Intervalo de previsão calibrado com os erros das safras anteriores (conformal).

    Para prever o ano T, olha o erro absoluto que o modelo teve nas até `janela` safras
    anteriores (todas já "futuro conhecido" em T) e usa o quantil `nivel` desses erros
    como meia-largura do intervalo. A calibração é feita por UF quando há erros
    suficientes, senão usa o Brasil todo. O primeiro ano de teste fica sem intervalo.
    """
    saida = previsoes.copy()
    saida["intervalo_inf"] = np.nan
    saida["intervalo_sup"] = np.nan
    for ano in sorted(saida["ano"].unique()):
        passado = saida[(saida["ano"] < ano) & (saida["ano"] >= ano - janela)]
        if passado.empty:
            continue
        erro = (passado["real"] - passado[coluna]).abs()
        q_brasil = erro.quantile(nivel)
        q_uf = erro.groupby(passado["uf"]).quantile(nivel)
        n_uf = erro.groupby(passado["uf"]).size()
        validas = set(n_uf[n_uf >= minimo_por_uf].index)
        agora = saida["ano"] == ano
        meia = saida.loc[agora, "uf"].map(lambda u: q_uf[u] if u in validas else q_brasil)
        saida.loc[agora, "intervalo_inf"] = saida.loc[agora, coluna] - meia
        saida.loc[agora, "intervalo_sup"] = saida.loc[agora, coluna] + meia
    return saida


def cobertura_intervalo(previsoes: pd.DataFrame) -> tuple[float, float]:
    """(fração das safras reais dentro do intervalo, largura média em sc/ha)."""
    p = previsoes.dropna(subset=["intervalo_inf"])
    dentro = (p["real"] >= p["intervalo_inf"]) & (p["real"] <= p["intervalo_sup"])
    return float(dentro.mean()), float((p["intervalo_sup"] - p["intervalo_inf"]).mean())
