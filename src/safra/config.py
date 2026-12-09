"""Caminhos e constantes do projeto."""

from pathlib import Path

# Raiz do repositório (src/safra/config.py -> três níveis acima)
RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "data"
BRUTOS = DADOS / "raw"
PROCESSADOS = DADOS / "processed"
EXTERNOS = DADOS / "external"

# IBGE: código da UF Mato Grosso
UF_MT = 51

# Soja: kg por saca
KG_POR_SACA = 60

# Produção Agrícola Municipal (PAM) no SIDRA.
# Duas tabelas cobrem a série completa. Códigos conferidos na API em 07/12/2026.
SIDRA_BASE = "https://apisidra.ibge.gov.br/values"
TABELAS_PAM = [
    # tabela, classificação, código da soja (em grão), período coberto
    {"tabela": 1612, "classificacao": 81, "produto": 2713, "periodo": "1974-2017"},
    {"tabela": 5457, "classificacao": 782, "produto": 40124, "periodo": "2018-"},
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
