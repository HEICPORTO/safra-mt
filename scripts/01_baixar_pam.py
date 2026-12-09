"""Etapa 1: baixa a produtividade de soja por município de MT (IBGE PAM, via SIDRA).

Uso (na raiz do repositório):
    python scripts/01_baixar_pam.py

Saídas:
    data/raw/pam_<tabela>.json                 JSON bruto de cada tabela (cache)
    data/processed/pam_soja_mt.parquet         tabela limpa, uma linha por município e ano
    data/processed/cobertura_municipios.csv    quantas safras cada município tem
"""

from __future__ import annotations

import json
import sys

from safra import config, pam


def main() -> int:
    config.BRUTOS.mkdir(parents=True, exist_ok=True)
    config.PROCESSADOS.mkdir(parents=True, exist_ok=True)

    limpas = []
    for t in config.TABELAS_PAM:
        tabela = t["tabela"]
        arquivo_bruto = config.BRUTOS / f"pam_{tabela}.json"

        if arquivo_bruto.exists():
            print(f"[{tabela}] usando o arquivo salvo: {arquivo_bruto.name}")
            dados = json.loads(arquivo_bruto.read_text(encoding="utf-8"))
        else:
            print(f"[{tabela}] baixando do SIDRA ({t['periodo']})...")
            dados = pam.baixar_tabela(tabela, t["classificacao"], t["produto"])
            arquivo_bruto.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
            print(f"[{tabela}] {len(dados) - 1} valores salvos em {arquivo_bruto.name}")

        df = pam.limpar(dados, tabela)
        print(f"[{tabela}] {len(df)} linhas município x ano com colheita")
        limpas.append(df)

    base = pam.juntar(limpas)
    destino = config.PROCESSADOS / "pam_soja_mt.parquet"
    base.to_parquet(destino, index=False)

    cobertura = pam.resumo_cobertura(base)
    cobertura.to_csv(config.PROCESSADOS / "cobertura_municipios.csv", index=False)

    print("\n=== RESUMO ===")
    print(f"Municípios com soja: {base['cod_municipio'].nunique()}")
    print(f"Período: {base['ano'].min()} a {base['ano'].max()}")
    print(f"Municípios com 15+ safras: {int(cobertura['tem_serie_longa'].sum())}")
    print("\nMaiores áreas colhidas (média):")
    print(cobertura.head(10)[["municipio", "safras", "area_colhida_media_ha"]].to_string(index=False))
    print(f"\nArquivo gerado: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
