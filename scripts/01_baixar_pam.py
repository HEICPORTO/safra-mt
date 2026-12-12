"""Etapa 1: baixa a produtividade de soja por município do Brasil (IBGE PAM, via SIDRA).

Uso (na raiz do repositório):
    python scripts/01_baixar_pam.py              # todas as UFs
    python scripts/01_baixar_pam.py MT GO PR     # só estas UFs

Saídas:
    data/raw/pam_<tabela>_<uf>.json            JSON bruto de cada UF (cache)
    data/processed/pam_soja_br.parquet         tabela limpa, uma linha por município e ano
    data/processed/cobertura_municipios.csv    quantas safras cada município tem
"""

from __future__ import annotations

import json
import sys
from datetime import date

from safra import config, pam


def escolher_ufs(siglas: list[str]) -> dict[int, str]:
    if not siglas:
        return dict(config.UFS)
    por_sigla = {sigla: cod for cod, sigla in config.UFS.items()}
    desconhecidas = [s for s in siglas if s.upper() not in por_sigla]
    if desconhecidas:
        raise SystemExit(f"UF desconhecida: {desconhecidas}")
    return {por_sigla[s.upper()]: s.upper() for s in siglas}


def main(argv: list[str]) -> int:
    config.BRUTOS.mkdir(parents=True, exist_ok=True)
    config.PROCESSADOS.mkdir(parents=True, exist_ok=True)

    ufs = escolher_ufs(argv)
    ano_fim = date.today().year - 1
    t = config.TABELAS_PAM[0]
    tabela = t["tabela"]

    limpas = []
    for cod_uf, sigla in ufs.items():
        arquivo = config.BRUTOS / f"pam_{tabela}_{sigla}.json"
        if arquivo.exists():
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        else:
            try:
                dados = pam.baixar_uf(tabela, t["classificacao"], t["produto"], cod_uf, ano_fim)
            except RuntimeError as erro:
                print(f"[{sigla}] FALHOU: {erro}")
                continue
            arquivo.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")

        if len(dados) < 2:
            print(f"[{sigla}] sem dados de soja")
            continue
        df = pam.limpar(dados, tabela)
        print(f"[{sigla}] {df['cod_municipio'].nunique() if not df.empty else 0} municípios com soja")
        if not df.empty:
            limpas.append(df)

    if not limpas:
        print("Nenhuma UF com dados.", file=sys.stderr)
        return 1

    base = pam.juntar(limpas)
    destino = config.PROCESSADOS / "pam_soja_br.parquet"
    base.to_parquet(destino, index=False)

    cobertura = pam.resumo_cobertura(base)
    cobertura.to_csv(config.PROCESSADOS / "cobertura_municipios.csv", index=False)

    por_uf = (
        cobertura.groupby("uf")
        .agg(
            municipios=("cod_municipio", "count"),
            com_15_safras=("tem_serie_longa", "sum"),
            area_media_ha=("area_colhida_media_ha", "sum"),
        )
        .sort_values("area_media_ha", ascending=False)
    )

    print("\n=== RESUMO ===")
    print(f"UFs com soja: {base['uf'].nunique()}")
    print(f"Municípios com soja: {base['cod_municipio'].nunique()}")
    print(f"Período: {base['ano'].min()} a {base['ano'].max()}")
    print(f"Municípios com 15+ safras: {int(cobertura['tem_serie_longa'].sum())}")
    print("\nPor UF (ordenado pela área média de soja):")
    print(por_uf.drop(columns="area_media_ha").head(15).to_string())
    print("\nMaiores áreas colhidas (média):")
    print(cobertura.head(10)[["municipio", "safras", "area_colhida_media_ha"]].to_string(index=False))
    print(f"\nArquivo gerado: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
