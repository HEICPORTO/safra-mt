"""Etapa 2: baixa o clima (NASA POWER) dos municípios de MT e resume por safra.

Pré-requisito: scripts/01_baixar_pam.py já rodou (usa a lista de municípios com soja).

Saídas em data/processed/:
    centros_municipios.csv   centro (lat, lon) de cada município
    clima_safra_mt.parquet   uma linha por município e safra, com as variáveis de clima
"""

from __future__ import annotations

import json
import sys
import time

import pandas as pd

from safra import clima, config

ARQ_PAM = config.PROCESSADOS / "pam_soja_mt.parquet"
PASTA_BRUTOS = config.BRUTOS / "clima"


def main() -> int:
    if not ARQ_PAM.exists():
        print("Rode antes: python scripts/01_baixar_pam.py", file=sys.stderr)
        return 1

    PASTA_BRUTOS.mkdir(parents=True, exist_ok=True)
    config.PROCESSADOS.mkdir(parents=True, exist_ok=True)

    municipios_soja = set(pd.read_parquet(ARQ_PAM)["cod_municipio"].astype(str))
    print(f"Municípios com soja no IBGE: {len(municipios_soja)}")

    print("Baixando a malha municipal (IBGE)...")
    centros = clima.centros_municipios(clima.baixar_malha())
    centros = centros[centros["cod_municipio"].isin(municipios_soja)].reset_index(drop=True)
    faltando = municipios_soja - set(centros["cod_municipio"])
    if faltando:
        print(f"Aviso: {len(faltando)} municípios sem geometria na malha: {sorted(faltando)[:5]}...")
    centros.to_csv(config.PROCESSADOS / "centros_municipios.csv", index=False)
    print(f"Centros calculados: {len(centros)}")

    ano_fim = pd.Timestamp.today().year - 1
    inicio, fim = f"{clima.ANO_INICIO}0101", f"{ano_fim}1231"

    partes, falhas = [], []
    for i, linha in centros.iterrows():
        cod = linha["cod_municipio"]
        arq = PASTA_BRUTOS / f"power_{cod}.json"
        try:
            if arq.exists():
                resposta = json.loads(arq.read_text())
            else:
                resposta = clima.baixar_clima(linha["lat"], linha["lon"], inicio, fim)
                arq.write_text(json.dumps(resposta))
                time.sleep(1)  # educação com a API
            safra = clima.variaveis_safra(clima.clima_diario(resposta))
            safra.insert(0, "cod_municipio", cod)
            partes.append(safra)
        except Exception as erro:  # noqa: BLE001 - segue para o próximo município
            falhas.append((cod, str(erro)[:120]))
        if (i + 1) % 10 == 0:
            print(f"  {i + 1}/{len(centros)} municípios")

    if not partes:
        print("Nenhum município baixado.", file=sys.stderr)
        return 1

    final = pd.concat(partes, ignore_index=True)
    final.to_parquet(config.PROCESSADOS / "clima_safra_mt.parquet", index=False)

    print("\n=== RESUMO ===")
    print(f"Municípios com clima: {final['cod_municipio'].nunique()}")
    print(f"Safras: {int(final['ano'].min())} a {int(final['ano'].max())}")
    print(f"Linhas (município x safra): {len(final)}")
    print(f"Chuva média da safra (mm): {final['prec_total_mm'].mean():.0f}")
    if falhas:
        print(f"\nFalhas: {len(falhas)}")
        for cod, msg in falhas[:5]:
            print(f"  {cod}: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
