"""Etapa 4: treina e compara modelos de aprendizado de máquina contra os baselines.

Pré-requisito: etapa 3 (base_treino.parquet) e etapa 2 (centros_municipios.csv).

Uso:
    python scripts/04_modelos.py            # testa nas safras 2010 a 2025
    python scripts/04_modelos.py 2018       # testa só de 2018 em diante (mais rápido)

Saídas em data/processed/:
    previsoes_modelos.parquet     previsão de cada modelo, o conjunto e o intervalo de 80%
    metricas_modelos.csv          erro geral de cada modelo e baseline
    metricas_modelos_uf.csv       erro por UF
    importancia_variaveis.csv     o que mais pesa nas previsões do LightGBM
"""

from __future__ import annotations

import sys
import time

import pandas as pd

from safra import aprendizado, config, modelo

ANO_INICIO_TESTE = 2010


def main(argv: list[str]) -> int:
    inicio = int(argv[0]) if argv else ANO_INICIO_TESTE
    arq_base = config.PROCESSADOS / "base_treino.parquet"
    arq_centros = config.PROCESSADOS / "centros_municipios.csv"
    for arq in (arq_base, arq_centros):
        if not arq.exists():
            print(f"Falta {arq.name}. Rode as etapas anteriores.", file=sys.stderr)
            return 1

    base = pd.read_parquet(arq_base)
    centros = pd.read_csv(arq_centros, dtype={"cod_municipio": str})
    feat = aprendizado.montar_features(base, centros)
    print(f"Tabela de treino: {len(feat)} linhas, {len(aprendizado.nomes_features(feat))} variáveis")

    anos = sorted(a for a in feat["ano"].unique() if a >= inicio)
    t0 = time.time()
    previsoes, importancia = aprendizado.avaliar_modelos(feat, anos, imprimir=True)
    previsoes = aprendizado.adicionar_conjunto(previsoes)
    previsoes = aprendizado.intervalos_conformais(previsoes)
    print(f"Tempo de treino e teste: {(time.time() - t0) / 60:.1f} min")

    comparados = ["media_5_safras", "tendencia_linear", *aprendizado.MODELOS, "conjunto"]
    geral = modelo.metricas(previsoes, colunas=comparados)
    por_uf = modelo.metricas(previsoes, por="uf", colunas=comparados)
    cobertura, largura = aprendizado.cobertura_intervalo(previsoes)

    previsoes.to_parquet(config.PROCESSADOS / "previsoes_modelos.parquet", index=False)
    geral.to_csv(config.PROCESSADOS / "metricas_modelos.csv", index=False)
    por_uf.to_csv(config.PROCESSADOS / "metricas_modelos_uf.csv", index=False)
    importancia.to_csv(config.PROCESSADOS / "importancia_variaveis.csv", index=False)

    print(f"\n=== RESULTADO (teste: safras {anos[0]} a {anos[-1]}, só com o passado) ===")
    mostrar = geral.sort_values("mae_sc_ha").copy()
    for c in ("mae_sc_ha", "rmse_sc_ha", "mape_pct", "r2"):
        mostrar[c] = mostrar[c].round(2)
    print(mostrar.to_string(index=False))

    ref = float(geral.loc[geral["baseline"] == "tendencia_linear", "mae_sc_ha"].iloc[0])
    melhor = geral.sort_values("mae_sc_ha").iloc[0]
    ganho = (1 - melhor["mae_sc_ha"] / ref) * 100
    print(f"\nMelhor: {melhor['baseline']} ({melhor['mae_sc_ha']:.2f} sc/ha). Ganho sobre a tendência: {ganho:.1f}%")
    print(f"Intervalo de 80% (conjunto): a safra real ficou dentro em {cobertura * 100:.0f}% dos casos; largura média {largura:.0f} sc/ha")

    print("\nErro médio (MAE, sc/ha) nas UFs com mais previsões:")
    top = previsoes["uf"].value_counts().head(8).index
    tabela = (
        por_uf[por_uf["uf"].isin(top)]
        .pivot(index="uf", columns="baseline", values="mae_sc_ha")
        .round(2)[comparados]
    )
    print(tabela.to_string())

    print("\nVariáveis que mais pesam (LightGBM):")
    topo = importancia.head(10).copy()
    topo["importancia"] = (topo["importancia"] / importancia["importancia"].sum() * 100).round(1)
    print(topo.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
