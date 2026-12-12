"""Etapa 4: modelos de aprendizado de máquina para a produtividade municipal.

Ideia central: em vez de prever a produtividade direto, o modelo prevê o **desvio em relação
à tendência do município** (real - tendência linear). A tendência já captura a evolução
tecnológica de longo prazo; o clima explica o que sobra (anos bons e anos de seca).

Nada do futuro entra nas variáveis: tendência, médias e "anomalias de clima" de cada safra
são calculadas só com as safras anteriores do mesmo município.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from safra import clima, modelo

ALVO = modelo.ALVO

# Fases da safra: o que se sabe do clima em cada momento do ciclo (mês completo mais recente).
# O modelo de cada fase só enxerga os meses já fechados; assim a previsão pode ser feita
# durante a safra, e o erro cai conforme o ciclo avança.
FASES = {
    1: ("plantio", [10, 11]),           # até o fim de novembro
    2: ("vegetativo", [10, 11, 12]),    # até dezembro
    3: ("floracao", [10, 11, 12, 1]),   # até janeiro
    4: ("enchimento", [10, 11, 12, 1, 2]),        # até fevereiro
    5: ("maturacao", [10, 11, 12, 1, 2, 3]),      # até março
    6: ("colheita", [10, 11, 12, 1, 2, 3, 4]),    # safra completa (até abril)
}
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

    # Safras sem produtividade (a que se quer prever) não entram nas somas do histórico
    x_obs = x.where(y.notna())
    d["_x"], d["_y"] = x_obs, y
    d["_xx"], d["_xy"] = x_obs * x_obs, x_obs * y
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
    d["media_5_safras"] = g["_y"].transform(
        lambda s: s.dropna().rolling(5).mean().reindex(s.index).ffill().shift(1)
    )
    d["ultima_safra"] = g["_y"].transform(lambda s: s.ffill().shift(1))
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

    # Chuva acumulada até o fim de cada fase (e sua anomalia), para os modelos por fase
    for k, (_, meses) in FASES.items():
        if k == max(FASES):
            continue
        cols_k = [f"prec_{clima.NOME_MES[m]}_mm" for m in meses]
        if not all(c in d.columns for c in cols_k):
            continue
        d[f"acum{k}_prec_mm"] = d[cols_k].sum(axis=1, min_count=len(cols_k))
        media_passada = d.groupby("cod_municipio", sort=False)[f"acum{k}_prec_mm"].transform(
            lambda s_: s_.expanding().mean().shift(1)
        )
        d[f"acum{k}_prec_mm_anom"] = d[f"acum{k}_prec_mm"] - media_passada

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
    return [c for c in feat.columns if c not in excluidas and not c.startswith("acum")]


def colunas_da_fase(feat: pd.DataFrame, fase: int) -> list[str]:
    """Variáveis que existem em uma fase da safra: só os meses de clima já fechados."""
    meses = {clima.NOME_MES[m] for m in FASES[fase][1]}
    nomes_mes = set(clima.NOME_MES.values())
    colunas = []
    for c in nomes_features(feat):
        partes = c.split("_")
        if partes[0] in ("prec", "tmax", "tmin", "rad") and len(partes) > 1 and partes[1] in nomes_mes:
            if partes[1] in meses:
                colunas.append(c)
        elif c.startswith(("prec_total", "dias_secos")):
            if fase == max(FASES):  # só existem com a safra completa
                colunas.append(c)
        else:
            colunas.append(c)
    if fase < max(FASES):
        colunas += [f"acum{fase}_prec_mm", f"acum{fase}_prec_mm_anom"]
    return colunas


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
    colunas: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validação temporal: para cada ano de teste, treina só com os anos anteriores.

    Devolve (previsões, importância das variáveis do LightGBM no último ano de teste).
    """
    from sklearn.base import clone

    modelos = modelos if modelos is not None else criar_modelos()
    colunas = colunas or nomes_features(feat)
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


# ------------------------------------------------------------- por fase
def avaliar_fases(
    feat: pd.DataFrame,
    anos_teste: list[int],
    fases: list[int] | None = None,
    imprimir: bool = False,
) -> tuple[pd.DataFrame, dict[int, pd.DataFrame]]:
    """Validação temporal de cada fase da safra. Devolve (previsões com coluna `fase`, importâncias)."""
    todas, importancias = [], {}
    for fase in fases or list(FASES):
        if imprimir:
            print(f"Fase {fase} ({FASES[fase][0]})", flush=True)
        colunas = colunas_da_fase(feat, fase)
        prev, imp = avaliar_modelos(feat, anos_teste, colunas=colunas, imprimir=False)
        prev = adicionar_conjunto(prev)
        prev.insert(0, "fase", fase)
        todas.append(prev)
        importancias[fase] = imp
    return pd.concat(todas, ignore_index=True), importancias


def tabela_meia_largura(
    previsoes: pd.DataFrame,
    coluna: str = "conjunto",
    nivel: float = 0.8,
    janela: int = 5,
    minimo_por_uf: int = 200,
) -> pd.DataFrame:
    """Meia-largura do intervalo de previsão por fase e UF, para a próxima safra.

    Usa o erro absoluto das últimas `janela` safras testadas (calibração conformal). A linha
    `uf == "BR"` vale para qualquer UF com poucos dados.
    """
    ultimo = previsoes["ano"].max()
    recente = previsoes[previsoes["ano"] > ultimo - janela]
    linhas = []
    for fase, grupo in recente.groupby("fase"):
        erro = (grupo["real"] - grupo[coluna]).abs()
        linhas.append({"fase": fase, "uf": "BR", "meia_largura": float(erro.quantile(nivel)), "n": len(erro)})
        for uf, e in erro.groupby(grupo["uf"]):
            if len(e) >= minimo_por_uf:
                linhas.append({"fase": fase, "uf": uf, "meia_largura": float(e.quantile(nivel)), "n": len(e)})
    return pd.DataFrame(linhas)


def treinar_e_prever(feat: pd.DataFrame, ano_alvo: int, fase: int, modelos: dict | None = None) -> pd.DataFrame:
    """Treina com todas as safras anteriores a `ano_alvo` e prevê `ano_alvo` na fase dada.

    As linhas de `ano_alvo` podem não ter produtividade (safra em andamento ou ainda não
    publicada pelo IBGE): só precisam ter as variáveis da fase.
    """
    from sklearn.base import clone

    modelos = modelos if modelos is not None else criar_modelos()
    colunas = colunas_da_fase(feat, fase)
    treino = feat[(feat["ano"] < ano_alvo) & feat["delta"].notna()]
    alvo = feat[feat["ano"] == ano_alvo]
    saida = alvo[["cod_municipio", "uf", "ano", "tendencia_linear", "media_5_safras", "ultima_safra"]].copy()
    for nome, modelo_base in modelos.items():
        m = clone(modelo_base)
        m.fit(treino[colunas], treino["delta"])
        saida[nome] = alvo["tendencia_linear"].to_numpy() + m.predict(alvo[colunas])
    saida["conjunto"] = saida[MODELOS].mean(axis=1)
    saida.insert(3, "fase", fase)
    return saida


# ------------------------------------------------------ safra em andamento
def safras_a_prever(hoje: date, ultimo_ano_ibge: int) -> list[int]:
    """Safra em andamento e, se o IBGE ainda não publicou, a que acabou de encerrar."""
    atual = hoje.year + 1 if hoje.month >= 10 else hoje.year
    return [a for a in (atual - 1, atual) if a > ultimo_ano_ibge]


def fase_da_safra(parcial: pd.DataFrame, ano: int) -> int:
    """Maior fase cujos meses de clima já estão completos na maioria dos municípios (0 = nenhuma)."""
    linhas = parcial[parcial["ano"] == ano]
    if linhas.empty:
        return 0
    fase = 0
    for k, (_, meses) in FASES.items():
        cols = [f"prec_{clima.NOME_MES[m]}_mm" for m in meses]
        if linhas[cols].notna().all(axis=1).mean() >= 0.5:
            fase = k
    return fase
