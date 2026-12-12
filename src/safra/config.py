"""Caminhos e constantes do projeto."""

from pathlib import Path

# Raiz do repositório (src/safra/config.py -> três níveis acima)
RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "data"
BRUTOS = DADOS / "raw"
PROCESSADOS = DADOS / "processed"
EXTERNOS = DADOS / "external"

# IBGE: código da UF Mato Grosso (o projeto começou por ele)
UF_MT = 51

# Todas as UFs do Brasil: código IBGE -> sigla
UFS = {
    11: "RO", 12: "AC", 13: "AM", 14: "RR", 15: "PA", 16: "AP", 17: "TO",
    21: "MA", 22: "PI", 23: "CE", 24: "RN", 25: "PB", 26: "PE", 27: "AL", 28: "SE", 29: "BA",
    31: "MG", 32: "ES", 33: "RJ", 35: "SP",
    41: "PR", 42: "SC", 43: "RS",
    50: "MS", 51: "MT", 52: "GO", 53: "DF",
}

# A API do SIDRA recusa pedidos com mais de 100 mil valores. Por isso o download
# é feito por UF e em blocos de anos.
ANO_PAM_INICIO = 1974
ANOS_POR_BLOCO = 10

# Soja: kg por saca
KG_POR_SACA = 60

# Produção Agrícola Municipal (PAM) no SIDRA.
# Duas tabelas cobrem a série completa. Códigos conferidos na API em 07/12/2026.
SIDRA_BASE = "https://apisidra.ibge.gov.br/values"
TABELAS_PAM = [
    # A tabela 5457 já traz a série completa (1974 em diante). A 1612, usada no início,
    # devolvia exatamente os mesmos números, então foi retirada.
    {"tabela": 5457, "classificacao": 782, "produto": 40124, "periodo": "1974-"},
]

# Variáveis do SIDRA usadas
VARIAVEIS = {
    109: "area_plantada_ha",   # tabela 1612
    8331: "area_plantada_ha",  # tabela 5457 (mesmo conceito, outro código)
    216: "area_colhida_ha",
    214: "producao_t",
    112: "rendimento_kg_ha",
}

# Quais códigos pedir em cada tabela (a 5457 usa 8331 para área plantada)
VARIAVEIS_POR_TABELA = {
    1612: [109, 216, 214, 112],
    5457: [8331, 216, 214, 112],
}
