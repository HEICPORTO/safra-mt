"""Etapa 3: monta a tabela de treino (produtividade + clima) e mede os baselines.

Pré-requisitos: as etapas 1 e 2 já rodaram (pam_soja_br.parquet e clima_safra_br.parquet).

Saídas em data/processed/:
    base_treino.parquet       produtividade e clima por município e safra
    previsoes_baseline.parquet  previsão de cada baseline para cada município e safra de teste
    metricas_baseline.csv     erro geral de cada baseline
    metricas_baseline_uf.csv  erro de cada baseline por UF
"""

from __future__ import annotations

import sys

import pandas as pd

from safra import config, modelo

ANO_INICIO_TESTE = 2010


def main() -> int:
    arq_pam = config.PROCESSADOS / "pam_soja_br.parquet"
    arq_clima = config.PROCESSADOS / "clima_safra_br.parquet"
    for arq in (arq_pam, arq_clima):
        if not arq.exists():
            print(f"Falta {arq.name}. Rode as etapas 1 e 2 antes.", file=sys.stderr)
            return 1

    pam = pd.read_parquet(arq_pam)
    clima = pd.read_parquet(arq_clima)
    base = modelo.montar_base(pam, clima)
    base.to_parquet(config.PROCESSADOS / "base_treino.parquet", index=False)

    previsoes = modelo.avaliar_baselines(base, ano_inicio_teste=ANO_INICIO_TESTE)
    previsoes.to_parquet(config.PROCESSADOS / "previsoes_baseline.parquet", index=False)

    geral = modelo.metricas(previsoes)
    por_uf = modelo.metricas(previsoes, por="uf")
    geral.to_csv(config.PROCESSADOS / "metricas_baseline.csv", index=False)
    por_uf.to_csv(config.PROCESSADOS / "metricas_baseline_uf.csv", index=False)

    print("=== BASE DE TREINO ===")
    print(f"Municípios: {base['cod_municipio'].nunique()}")
    print(f"Linhas (município x safra): {len(base)}")
    print(f"Safras: {int(base['ano'].min())} a {int(base['ano'].max())}")
    print(f"Variáveis de clima: {len([c for c in base.columns if c.startswith(('prec_', 'tmax_', 'tmin_', 'rad_'))])}")

    print(f"\n=== BASELINES (teste: safras {ANO_INICIO_TESTE}+, só com o passado) ===")
    print(f"Previsões avaliadas: {len(previsoes)}")
    mostrar = geral.copy()
    for c in ("mae_sc_ha", "rmse_sc_ha", "mape_pct", "r2"):
        mostrar[c] = mostrar[c].round(2)
    print(mostrar.to_string(index=False))

    melhor = geral.sort_values("mae_sc_ha").iloc[0]["baseline"]
    print(f"\nMelhor baseline: {melhor}")
    print("\nErro médio (MAE, sc/ha) por UF com mais municípios:")
    top = previsoes["uf"].value_counts().head(8).index
    tabela = (
        por_uf[por_uf["uf"].isin(top)]
        .pivot(index="uf", columns="baseline", values="mae_sc_ha")
        .round(2)
    )
    print(tabela.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
