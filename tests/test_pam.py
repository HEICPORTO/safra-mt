"""Testes da limpeza da PAM com uma resposta simulada do SIDRA (sem internet)."""

import pandas as pd

from safra import pam

CABECALHO = {
    "NC": "Nível Territorial (Código)",
    "NN": "Nível Territorial",
    "MC": "Unidade de Medida (Código)",
    "MN": "Unidade de Medida",
    "V": "Valor",
    "D1C": "Município (Código)",
    "D1N": "Município",
    "D2C": "Variável (Código)",
    "D2N": "Variável",
    "D3C": "Ano (Código)",
    "D3N": "Ano",
    "D4C": "Produto das lavouras temporárias (Código)",
    "D4N": "Produto das lavouras temporárias",
}


def linha(cod, nome, var, ano, valor):
    return {
        "NC": "6", "NN": "Município", "MC": "0", "MN": "x", "V": valor,
        "D1C": cod, "D1N": nome, "D2C": str(var), "D2N": "x",
        "D3C": str(ano), "D3N": str(ano), "D4C": "40124", "D4N": "Soja (em grão)",
    }


def resposta_simulada():
    dados = [CABECALHO]
    # Sorriso 2022: colheu normalmente
    dados += [
        linha("5107925", "Sorriso (MT)", 109, 2022, "700000"),
        linha("5107925", "Sorriso (MT)", 216, 2022, "700000"),
        linha("5107925", "Sorriso (MT)", 214, 2022, "2478000"),
        linha("5107925", "Sorriso (MT)", 112, 2022, "3540"),
    ]
    # Município sem dado ("-") e sem colheita: deve sair
    dados += [
        linha("5100102", "Acorizal (MT)", 216, 2022, "-"),
        linha("5100102", "Acorizal (MT)", 112, 2022, "-"),
    ]
    # Município com área colhida zero: deve sair
    dados += [
        linha("5100201", "Água Boa (MT)", 216, 2022, "0"),
        linha("5100201", "Água Boa (MT)", 112, 2022, "0"),
    ]
    return dados


def test_limpar_converte_para_sacas_por_hectare():
    df = pam.limpar(resposta_simulada(), tabela=5457)
    assert len(df) == 1
    sorriso = df.iloc[0]
    assert sorriso["municipio"] == "Sorriso"
    assert sorriso["cod_municipio"] == "5107925"
    assert sorriso["ano"] == 2022
    assert sorriso["rendimento_kg_ha"] == 3540
    assert sorriso["produtividade_sc_ha"] == 3540 / 60  # 59 sc/ha


def test_limpar_descarta_sem_colheita_e_sem_dado():
    df = pam.limpar(resposta_simulada(), tabela=5457)
    assert "Acorizal" not in set(df["municipio"])
    assert "Água Boa" not in set(df["municipio"])


def test_juntar_nao_repete_municipio_e_ano():
    antiga = pam.limpar(resposta_simulada(), tabela=1612)
    atual = pam.limpar(resposta_simulada(), tabela=5457)
    base = pam.juntar([antiga, atual])
    assert len(base) == 1
    assert base.iloc[0]["tabela_origem"] == 5457  # a tabela mais nova vence


def test_cobertura_marca_serie_longa():
    anos = list(range(2000, 2016))  # 16 safras
    df = pd.DataFrame(
        {
            "cod_municipio": ["1"] * len(anos),
            "municipio": ["A"] * len(anos),
            "uf": ["MT"] * len(anos),
            "ano": anos,
            "area_colhida_ha": [100.0] * len(anos),
        }
    )
    cobertura = pam.resumo_cobertura(df, minimo_safras=15)
    assert bool(cobertura.loc[0, "tem_serie_longa"]) is True


def test_url_tem_a_uf_as_variaveis_e_os_anos():
    url = pam.montar_url(5457, 782, 40124, uf=31, anos=[1974, 1975])
    assert "/t/5457/" in url
    assert "in%20n3%2031" in url
    assert "/v/8331,216,214,112/" in url
    assert "/p/1974,1975/" in url
    assert url.endswith("/c782/40124")
    assert "/v/109,216,214,112/" in pam.montar_url(1612, 81, 2713)
    assert "/p/all/" in pam.montar_url(1612, 81, 2713)


def test_blocos_de_anos_cobrem_o_intervalo_sem_repetir():
    blocos = pam.blocos_de_anos(1974, 2025, tamanho=10)
    assert blocos[0][0] == 1974 and blocos[-1][-1] == 2025
    assert sum(len(b) for b in blocos) == 2025 - 1974 + 1
    assert all(len(b) <= 10 for b in blocos)


def test_limpar_acrescenta_uf():
    df = pam.limpar(resposta_simulada(), 5457)
    assert (df["cod_uf"] == 51).all() and (df["uf"] == "MT").all()
