"""Etapa 4b: modelos por fase da safra (previsão durante o ciclo).

A fase diz quanto do clima da safra já é conhecido: plantio (até novembro), vegetativo
(até dezembro), floração (até janeiro), enchimento (até fevereiro), maturação (até março)
e colheita (safra completa). Cada fase tem o seu modelo; o erro cai conforme o ciclo avança.

Uso:
    python scripts/05_modelos_por_fase.py          # testa nas safras 2010 a 2025
    python scripts/05_modelos_por_fase.py 2018     # testa de 2018 em diante (mais rápido)

Saídas em data/processed/:
    previsoes_fases.parquet       previsão do conjunto em cada fase, safra e município
    desempenho_por_fase.csv       erro de cada fase (e dos baselines)
    larguras_intervalo.csv        meia-largura do intervalo de 80% por fase e UF
    importancia_por_fase.csv      variáveis que mais pesam em cada fase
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
    anos = sorted(a for a in feat["ano"].unique() if a >= inicio)

    t0 = time.time()
    previsoes, importancias = aprendizado.avaliar_fases(feat, anos, imprimir=True)
    print(f"Tempo: {(time.time() - t0) / 60:.1f} min")

    # Desempenho por fase, com os baselines nas mesmas linhas (a tendência não muda com a fase)
    linhas = []
    for fase, grupo in previsoes.groupby("fase"):
        m = modelo.metricas(grupo, colunas=["tendencia_linear", "media_5_safras", "conjunto"])
        m.insert(0, "fase", fase)
        m.insert(1, "fase_nome", aprendizado.FASES[fase][0])
        linhas.append(m)
    desempenho = pd.concat(linhas, ignore_index=True)
    larguras = aprendizado.tabela_meia_largura(previsoes)

    previsoes.to_parquet(config.PROCESSADOS / "previsoes_fases.parquet", index=False)
    desempenho.to_csv(config.PROCESSADOS / "desempenho_por_fase.csv", index=False)
    larguras.to_csv(config.PROCESSADOS / "larguras_intervalo.csv", index=False)
    imp = pd.concat(
        [d.head(15).assign(fase=f) for f, d in importancias.items()], ignore_index=True
    )
    imp.to_csv(config.PROCESSADOS / "importancia_por_fase.csv", index=False)

    print(f"\n=== ERRO POR FASE (safras {anos[0]} a {anos[-1]}) ===")
    tab = desempenho.pivot(index=["fase", "fase_nome"], columns="baseline", values="mae_sc_ha").round(2)
    r2 = desempenho[desempenho["baseline"] == "conjunto"].set_index("fase")["r2"].round(2)
    tab["r2_conjunto"] = r2.reindex(tab.index.get_level_values("fase")).to_numpy()
    tab["ganho_pct"] = ((1 - tab["conjunto"] / tab["tendencia_linear"]) * 100).round(1)
    print(tab[["tendencia_linear", "conjunto", "ganho_pct", "r2_conjunto"]].to_string())

    print("\nMeia-largura do intervalo de 80% (sc/ha, Brasil) por fase:")
    print(larguras[larguras["uf"] == "BR"][["fase", "meia_largura"]].round(1).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
