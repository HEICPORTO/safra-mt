"""Coleta e limpeza da Produção Agrícola Municipal (PAM/IBGE) de soja em MT.

Duas funções principais:
    baixar_tabela(...)  -> chama a API do SIDRA e devolve o JSON bruto
    limpar(...)         -> transforma o JSON em uma tabela limpa (município x ano)
"""

from __future__ import annotations

import time

import pandas as pd
import requests

from safra import config

# Valores não numéricos que o SIDRA usa para "sem dado"
_SEM_DADO = {"-", "..", "...", "X", ""}


def montar_url(tabela: int, classificacao: int, produto: int, uf: int = config.UF_MT) -> str:
    """Monta a URL da API: todos os municípios da UF, todos os anos, 4 variáveis, 1 produto."""
    variaveis = ",".join(str(v) for v in config.VARIAVEIS_POR_TABELA[tabela])
    return (
        f"{config.SIDRA_BASE}/t/{tabela}"
        f"/n6/in%20n3%20{uf}"
        f"/v/{variaveis}"
        f"/p/all"
        f"/c{classificacao}/{produto}"
    )


def baixar_tabela(tabela: int, classificacao: int, produto: int, tentativas: int = 3) -> list[dict]:
    """Baixa os dados de uma tabela do SIDRA. Tenta de novo se a API falhar."""
    url = montar_url(tabela, classificacao, produto)
    ultimo_erro: Exception | None = None
    for n in range(1, tentativas + 1):
        try:
            resp = requests.get(url, timeout=120)
            resp.raise_for_status()
            dados = resp.json()
            if not isinstance(dados, list) or len(dados) < 2:
                raise ValueError(f"Resposta inesperada da tabela {tabela}: {str(dados)[:200]}")
            return dados
        except (requests.RequestException, ValueError) as erro:
            ultimo_erro = erro
            if n < tentativas:
                time.sleep(2 * n)
    raise RuntimeError(f"Falha ao baixar a tabela {tabela}: {ultimo_erro}")


def _mapa_colunas(cabecalho: dict) -> dict[str, str]:
    """Descobre qual coluna D1..D4 é município, variável, ano e produto, lendo o cabeçalho.

    Isso evita depender da ordem das colunas, que a API pode mudar.
    """
    mapa: dict[str, str] = {}
    for chave, rotulo in cabecalho.items():
        if not (chave.startswith("D") and chave.endswith("N")):
            continue
        base = chave[:-1]  # "D1"
        texto = str(rotulo).lower()
        if "munic" in texto:
            mapa["municipio"] = base
        elif "vari" in texto:
            mapa["variavel"] = base
        elif texto.startswith("ano"):
            mapa["ano"] = base
        elif "produto" in texto:
            mapa["produto"] = base
    faltando = {"municipio", "variavel", "ano"} - set(mapa)
    if faltando:
        raise ValueError(f"Cabeçalho do SIDRA sem as colunas {sorted(faltando)}: {cabecalho}")
    return mapa


def limpar(dados: list[dict], tabela: int) -> pd.DataFrame:
    """Converte o JSON do SIDRA em uma linha por município e ano.

    Colunas de saída:
        cod_municipio, municipio, ano, tabela_origem,
        area_plantada_ha, area_colhida_ha, producao_t, rendimento_kg_ha,
        produtividade_sc_ha
    """
    cabecalho, linhas = dados[0], dados[1:]
    col = _mapa_colunas(cabecalho)

    registros = []
    for linha in linhas:
        var_cod = int(linha[f"{col['variavel']}C"])
        if var_cod not in config.VARIAVEIS:
            continue
        valor = str(linha["V"]).strip()
        registros.append(
            {
                "cod_municipio": str(linha[f"{col['municipio']}C"]),
                "municipio": str(linha[f"{col['municipio']}N"]).rsplit(" (", 1)[0],
                "ano": int(linha[f"{col['ano']}C"]),
                "variavel": config.VARIAVEIS[var_cod],
                "valor": float("nan") if valor in _SEM_DADO else float(valor),
            }
        )

    longo = pd.DataFrame(registros)
    if longo.empty:
        return pd.DataFrame()

    largo = longo.pivot_table(
        index=["cod_municipio", "municipio", "ano"],
        columns="variavel",
        values="valor",
        aggfunc="first",
    ).reset_index()
    largo.columns.name = None

    for nome in config.VARIAVEIS.values():
        if nome not in largo.columns:
            largo[nome] = float("nan")

    largo["produtividade_sc_ha"] = largo["rendimento_kg_ha"] / config.KG_POR_SACA
    largo["tabela_origem"] = tabela

    # Só interessa quem realmente colheu soja
    largo = largo[(largo["area_colhida_ha"] > 0) & largo["rendimento_kg_ha"].notna()]
    return largo.sort_values(["cod_municipio", "ano"]).reset_index(drop=True)


def juntar(tabelas: list[pd.DataFrame]) -> pd.DataFrame:
    """Une as duas tabelas (série antiga e atual) sem repetir município e ano."""
    todas = pd.concat([t for t in tabelas if not t.empty], ignore_index=True)
    todas = todas.drop_duplicates(subset=["cod_municipio", "ano"], keep="last")
    return todas.sort_values(["cod_municipio", "ano"]).reset_index(drop=True)


def resumo_cobertura(df: pd.DataFrame, minimo_safras: int = 15) -> pd.DataFrame:
    """Quantas safras cada município tem. Serve para decidir o recorte do projeto."""
    por_municipio = (
        df.groupby(["cod_municipio", "municipio"])
        .agg(
            safras=("ano", "nunique"),
            primeiro_ano=("ano", "min"),
            ultimo_ano=("ano", "max"),
            area_colhida_media_ha=("area_colhida_ha", "mean"),
        )
        .reset_index()
    )
    por_municipio["tem_serie_longa"] = por_municipio["safras"] >= minimo_safras
    return por_municipio.sort_values("area_colhida_media_ha", ascending=False).reset_index(drop=True)
