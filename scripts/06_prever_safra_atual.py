"""Etapa 5a: previsão da safra em andamento (e da recém-encerrada, ainda sem dado do IBGE).

Para cada município:
    1. baixa o clima desde outubro da safra até poucos dias atrás (NASA POWER)
    2. descobre em que fase a safra está (quais meses já fecharam)
    3. treina os modelos daquela fase com todo o histórico e prevê
    4. acrescenta o intervalo de 80%, calibrado pelos erros das últimas safras testadas

Pré-requisitos: etapas 1 a 3 e a etapa 4b (scripts/05_modelos_por_fase.py), que gera
larguras_intervalo.csv.

Saídas em data/processed/:
    previsao_atual.parquet / previsao_atual.csv
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
import pandas as pd

from safra import aprendizado, clima, config, modelo

DEFASAGEM_DIAS = 7  # a NASA POWER publica os dados com alguns dias de atraso
TRABALHADORES = 4


def baixar_um(args):
    cod, lat, lon, inicio, fim = args
    try:
        resposta = clima.baixar_clima(lat, lon, inicio, fim)
        parcial = clima.variaveis_safra_parcial(clima.clima_diario(resposta))
        if parcial.empty:
            return cod, None, "sem mês completo"
        parcial.insert(0, "cod_municipio", cod)
        return cod, parcial, None
    except Exception as erro:  # noqa: BLE001
        return cod, None, str(erro)[:100]


def main() -> int:
    arqs = {
        "base": config.PROCESSADOS / "base_treino.parquet",
        "centros": config.PROCESSADOS / "centros_municipios.csv",
        "larguras": config.PROCESSADOS / "larguras_intervalo.csv",
    }
    for arq in arqs.values():
        if not arq.exists():
            print(f"Falta {arq.name}. Rode as etapas anteriores (inclusive a 05).", file=sys.stderr)
            return 1

    base = pd.read_parquet(arqs["base"])
    centros = pd.read_csv(arqs["centros"], dtype={"cod_municipio": str})
    larguras = pd.read_csv(arqs["larguras"])

    hoje = date.today()
    ultimo_ibge = int(base["ano"].max())
    safras = aprendizado.safras_a_prever(hoje, ultimo_ibge)
    if not safras:
        print("Nada a prever: o IBGE já publicou a safra mais recente.")
        return 0
    print(f"Hoje: {hoje}. Safras a prever: {safras} (último ano publicado pelo IBGE: {ultimo_ibge})")

    # 1. clima da safra em andamento
    fim = (hoje - timedelta(days=DEFASAGEM_DIAS)).strftime("%Y%m%d")
    inicio = f"{min(safras) - 1}1001"
    alvo = centros[centros["cod_municipio"].isin(base["cod_municipio"].unique())]
    tarefas = [(r.cod_municipio, r.lat, r.lon, inicio, fim) for r in alvo.itertuples()]
    print(f"Baixando clima de {len(tarefas)} municípios ({inicio} a {fim})...", flush=True)
    t0 = time.time()
    partes, falhas = [], []
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for i, (cod, parcial, erro) in enumerate(ex.map(baixar_um, tarefas), start=1):
            if parcial is not None:
                partes.append(parcial)
            else:
                falhas.append((cod, erro))
            if i % 200 == 0:
                print(f"  {i}/{len(tarefas)} ({(time.time() - t0) / 60:.1f} min)", flush=True)
    if not partes:
        print("Nenhum município com clima.", file=sys.stderr)
        return 1
    parcial = pd.concat(partes, ignore_index=True)
    print(f"Clima baixado: {parcial['cod_municipio'].nunique()} municípios, {len(falhas)} falhas")

    cadastro = base.sort_values("ano").groupby("cod_municipio").agg(municipio=("municipio", "last"), uf=("uf", "last"))

    resultados = []
    for ano in safras:
        fase = aprendizado.fase_da_safra(parcial, ano)
        print(f"\nSafra {ano}: fase {fase}" + (f" ({aprendizado.FASES[fase][0]})" if fase else " (sem clima fechado: só tendência)"))
        linhas = parcial[parcial["ano"] == ano].merge(cadastro, left_on="cod_municipio", right_index=True)
        nova = linhas.assign(
            **{modelo.ALVO: np.nan, "area_colhida_ha": np.nan, "rendimento_kg_ha": np.nan}
        )
        feat = aprendizado.montar_features(pd.concat([base, nova], ignore_index=True), centros)
        alvo_ano = feat[feat["ano"] == ano]
        if alvo_ano.empty:
            print("  sem linhas com histórico suficiente")
            continue

        if fase == 0:
            prev = alvo_ano[["cod_municipio", "uf", "ano", "tendencia_linear", "media_5_safras", "ultima_safra"]].copy()
            prev["fase"] = 0
            prev["conjunto"] = prev["tendencia_linear"]
            hist = feat[(feat["ano"] > ultimo_ibge - 5) & feat["delta"].notna()]
            erro = hist["delta"].abs()
            q_br = float(erro.quantile(0.8))
            q_uf = erro.groupby(hist["uf"]).quantile(0.8)
            meia = prev["uf"].map(q_uf).fillna(q_br)
        else:
            t1 = time.time()
            prev = aprendizado.treinar_e_prever(feat, ano, fase)
            print(f"  treino e previsão: {(time.time() - t1) / 60:.1f} min")
            l_fase = larguras[larguras["fase"] == fase]
            q_br = float(l_fase.loc[l_fase["uf"] == "BR", "meia_largura"].iloc[0])
            q_uf = l_fase[l_fase["uf"] != "BR"].set_index("uf")["meia_largura"]
            meia = prev["uf"].map(q_uf).fillna(q_br)

        prev["previsao_sc_ha"] = prev["conjunto"].clip(5, 100)
        prev["inferior_sc_ha"] = (prev["previsao_sc_ha"] - meia).clip(lower=0)
        prev["superior_sc_ha"] = prev["previsao_sc_ha"] + meia
        prev["fase_nome"] = "pre-safra" if fase == 0 else aprendizado.FASES[fase][0]
        resultados.append(prev)

    if not resultados:
        print("Nenhuma previsão gerada.", file=sys.stderr)
        return 1

    saida = pd.concat(resultados, ignore_index=True)
    saida = saida.merge(cadastro[["municipio"]], left_on="cod_municipio", right_index=True)
    saida = saida.rename(columns={"ano": "ano_safra", "tendencia_linear": "tendencia_sc_ha", "ultima_safra": "ultima_safra_sc_ha"})
    saida["ultima_safra_ano"] = ultimo_ibge
    saida["atualizado_em"] = hoje.isoformat()
    colunas = [
        "cod_municipio", "municipio", "uf", "ano_safra", "fase", "fase_nome",
        "previsao_sc_ha", "inferior_sc_ha", "superior_sc_ha",
        "tendencia_sc_ha", "ultima_safra_sc_ha", "ultima_safra_ano", "atualizado_em",
    ]
    saida = saida[colunas].sort_values(["ano_safra", "uf", "municipio"]).reset_index(drop=True)
    saida.to_parquet(config.PROCESSADOS / "previsao_atual.parquet", index=False)
    saida.round(2).to_csv(config.PROCESSADOS / "previsao_atual.csv", index=False)

    print("\n=== PREVISÃO ===")
    for ano, g in saida.groupby("ano_safra"):
        print(f"Safra {ano} (fase {g['fase_nome'].iloc[0]}): {len(g)} municípios, "
              f"média {g['previsao_sc_ha'].mean():.1f} sc/ha, "
              f"faixa de 80% média {(g['superior_sc_ha'] - g['inferior_sc_ha']).mean():.0f} sc/ha")
        por_uf = g.groupby("uf")["previsao_sc_ha"].agg(["count", "mean"]).sort_values("count", ascending=False).head(8)
        print(por_uf.round(1).rename(columns={"count": "municipios", "mean": "media_sc_ha"}).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
