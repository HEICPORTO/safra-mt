"""Monta os documentos que vão para o Firestore (sem falar com a internet).

Desenho pensado para o plano gratuito (50 mil leituras e 20 mil gravações por dia):
    catalogo/municipios     1 documento com todos os municípios (nome, UF, lat, lon)
    previsoes/<safra>       1 documento por safra com a previsão de TODOS os municípios
                            -> o mapa do Brasil inteiro custa 2 leituras
    municipios/<código>     1 documento por município, lido só quando o usuário clica nele
    modelo/desempenho       erro por fase, larguras dos intervalos e variáveis mais importantes
    meta/atualizacao        data da última atualização

Os blocos grandes vão como texto JSON (campos `*_json`): o Firestore indexa cada chave de um
mapa, e um mapa de milhares de municípios estouraria o limite de índices por documento.
"""

from __future__ import annotations

import json
import re

import pandas as pd

LIMITE_BYTES = 900_000  # o Firestore aceita até 1 MiB por documento


def limpar_nome(nome: str) -> str:
    """'Sorriso - MT' -> 'Sorriso'."""
    return re.sub(r"\s+-\s+[A-Z]{2}$", "", str(nome)).strip()


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _arredondar(x, casas=1):
    return None if pd.isna(x) else round(float(x), casas)


def documento_catalogo(base: pd.DataFrame, centros: pd.DataFrame) -> dict:
    cad = base.groupby("cod_municipio").agg(municipio=("municipio", "last"), uf=("uf", "last"))
    c = centros.set_index("cod_municipio")
    itens = {}
    for cod, linha in cad.iterrows():
        if cod not in c.index:
            continue
        itens[cod] = [limpar_nome(linha["municipio"]), linha["uf"], float(c.loc[cod, "lat"]), float(c.loc[cod, "lon"])]
    return {"n": len(itens), "dados_json": _json(itens)}


def documentos_previsoes(prev_atual: pd.DataFrame) -> dict[str, dict]:
    """Um documento por safra prevista: {código: [previsão, inferior, superior, tendência, última safra]}."""
    docs = {}
    for ano, g in prev_atual.groupby("ano_safra"):
        itens = {
            r.cod_municipio: [
                _arredondar(r.previsao_sc_ha), _arredondar(r.inferior_sc_ha), _arredondar(r.superior_sc_ha),
                _arredondar(r.tendencia_sc_ha), _arredondar(r.ultima_safra_sc_ha),
            ]
            for r in g.itertuples()
        }
        docs[f"previsoes/{int(ano)}"] = {
            "ano_safra": int(ano),
            "fase": int(g["fase"].iloc[0]),
            "fase_nome": str(g["fase_nome"].iloc[0]),
            "atualizado_em": str(g["atualizado_em"].iloc[0]),
            "colunas": ["previsao", "inferior", "superior", "tendencia", "ultima_safra"],
            "unidade": "sc/ha",
            "n": len(itens),
            "dados_json": _json(itens),
        }
    return docs


def documentos_municipios(
    base: pd.DataFrame,
    centros: pd.DataFrame,
    prev_atual: pd.DataFrame,
    prev_fases: pd.DataFrame | None = None,
    anos_backtest: int = 10,
) -> dict[str, dict]:
    """Um documento por município: histórico, previsão atual e as últimas previsões de teste."""
    c = centros.set_index("cod_municipio")
    atual = {cod: g for cod, g in prev_atual.groupby("cod_municipio")}
    backtest = {}
    if prev_fases is not None and not prev_fases.empty:
        ultimo = prev_fases["ano"].max()
        recente = prev_fases[prev_fases["ano"] > ultimo - anos_backtest]
        largo = recente.pivot_table(index=["cod_municipio", "ano"], columns="fase", values="conjunto")
        real = recente.groupby(["cod_municipio", "ano"])["real"].first()
        tend = recente.groupby(["cod_municipio", "ano"])["tendencia_linear"].first()
        for (cod, ano), linha in largo.iterrows():
            backtest.setdefault(cod, []).append(
                [int(ano), _arredondar(real[(cod, ano)]), _arredondar(tend[(cod, ano)])]
                + [_arredondar(linha.get(f)) for f in sorted(largo.columns)]
            )
        fases_cols = sorted(largo.columns)
    else:
        fases_cols = []

    docs = {}
    for cod, g in base.sort_values("ano").groupby("cod_municipio"):
        if cod not in c.index:
            continue
        previsoes = {}
        for r in atual.get(cod, pd.DataFrame()).itertuples():
            previsoes[str(int(r.ano_safra))] = {
                "fase": int(r.fase), "fase_nome": r.fase_nome,
                "previsao": _arredondar(r.previsao_sc_ha), "inferior": _arredondar(r.inferior_sc_ha),
                "superior": _arredondar(r.superior_sc_ha), "tendencia": _arredondar(r.tendencia_sc_ha),
            }
        docs[f"municipios/{cod}"] = {
            "cod": cod,
            "nome": limpar_nome(g["municipio"].iloc[-1]),
            "uf": g["uf"].iloc[-1],
            "lat": float(c.loc[cod, "lat"]),
            "lon": float(c.loc[cod, "lon"]),
            "area_colhida_media_ha": round(float(g["area_colhida_ha"].mean())),
            "historico_json": _json([[int(a), _arredondar(p)] for a, p in zip(g["ano"], g["produtividade_sc_ha"])]),
            "previsoes_json": _json(previsoes),
            "backtest_colunas": ["ano", "real", "tendencia", *[f"fase{f}" for f in fases_cols]],
            "backtest_json": _json(sorted(backtest.get(cod, []))),
        }
    return docs


def documento_desempenho(
    desempenho: pd.DataFrame, larguras: pd.DataFrame, importancia: pd.DataFrame, periodo_teste: str
) -> dict:
    fases = []
    for fase, g in desempenho.groupby("fase"):
        m = g.set_index("baseline")
        mae_m, mae_t = float(m.loc["conjunto", "mae_sc_ha"]), float(m.loc["tendencia_linear", "mae_sc_ha"])
        fases.append({
            "fase": int(fase), "nome": str(g["fase_nome"].iloc[0]),
            "mae_modelo": round(mae_m, 2), "mae_tendencia": round(mae_t, 2),
            "r2_modelo": round(float(m.loc["conjunto", "r2"]), 3),
            "ganho_pct": round((1 - mae_m / mae_t) * 100, 1),
        })
    larg = {}
    for r in larguras.itertuples():
        larg.setdefault(str(int(r.fase)), {})[r.uf] = round(float(r.meia_largura), 2)
    imp = {}
    for fase, g in importancia.groupby("fase"):
        total = float(g["importancia"].sum()) or 1.0
        imp[str(int(fase))] = [[r.variavel, round(float(r.importancia) / total * 100, 1)] for r in g.itertuples()]
    return {
        "periodo_teste": periodo_teste,
        "fases_json": _json(fases),
        "larguras_json": _json(larg),
        "importancia_json": _json(imp),
    }


def conferir_tamanho(docs: dict[str, dict]) -> list[str]:
    """Caminhos de documentos que passam do limite seguro de tamanho."""
    return [caminho for caminho, d in docs.items() if len(_json(d).encode("utf-8")) > LIMITE_BYTES]
