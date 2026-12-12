"""Etapa 2: baixa o clima (NASA POWER) dos municípios com soja e resume por safra.

Pré-requisito: scripts/01_baixar_pam.py já rodou (usa a lista de municípios com soja).

Uso:
    python scripts/02_baixar_clima.py            # todos os municípios com 5+ safras
    python scripts/02_baixar_clima.py MT GO      # só estas UFs

Saídas em data/processed/:
    centros_municipios.csv   centro (lat, lon) de cada município
    clima_safra_br.parquet   uma linha por município e safra, com as variáveis de clima
"""

from __future__ import annotations

import json
import sys
import time

import pandas as pd

from safra import clima, config

ARQ_PAM = config.PROCESSADOS / "pam_soja_br.parquet"
PASTA_BRUTOS = config.BRUTOS / "clima"
MINIMO_SAFRAS = 5  # município com menos safras que isso não entra no modelo


def main(argv: list[str]) -> int:
    if not ARQ_PAM.exists():
        print("Rode antes: python scripts/01_baixar_pam.py", file=sys.stderr)
        return 1

    PASTA_BRUTOS.mkdir(parents=True, exist_ok=True)
    config.PROCESSADOS.mkdir(parents=True, exist_ok=True)

    pam = pd.read_parquet(ARQ_PAM)
    safras = pam.groupby("cod_municipio")["ano"].nunique()
    alvo = set(safras[safras >= MINIMO_SAFRAS].index.astype(str))
    if argv:
        siglas = {s.upper() for s in argv}
        alvo &= set(pam.loc[pam["uf"].isin(siglas), "cod_municipio"].astype(str))
    print(f"Municípios com {MINIMO_SAFRAS}+ safras de soja: {len(alvo)}")

    # Centros: uma malha por UF
    cods_uf = sorted({int(c[:2]) for c in alvo})
    centros_lista = []
    for cod_uf in cods_uf:
        malha = clima.baixar_malha(cod_uf)
        centros_lista.append(clima.centros_municipios(malha))
        time.sleep(0.5)
    centros = pd.concat(centros_lista, ignore_index=True)
    centros = centros[centros["cod_municipio"].isin(alvo)].reset_index(drop=True)
    sem_geo = alvo - set(centros["cod_municipio"])
    if sem_geo:
        print(f"Aviso: {len(sem_geo)} municípios sem geometria na malha: {sorted(sem_geo)[:5]}...")
    centros.to_csv(config.PROCESSADOS / "centros_municipios.csv", index=False)
    print(f"Centros calculados: {len(centros)}")

    ano_fim = pd.Timestamp.today().year - 1
    inicio, fim = f"{clima.ANO_INICIO}0101", f"{ano_fim}1231"

    partes, falhas = [], []
    t0 = time.time()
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
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(centros)} municípios ({(time.time() - t0) / 60:.0f} min)", flush=True)

    if not partes:
        print("Nenhum município baixado.", file=sys.stderr)
        return 1

    final = pd.concat(partes, ignore_index=True)
    final.to_parquet(config.PROCESSADOS / "clima_safra_br.parquet", index=False)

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
    sys.exit(main(sys.argv[1:]))
