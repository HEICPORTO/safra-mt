"""Gera web/data/malha.json: contornos simplificados dos municípios (e estados) para o mapa do site.

Formato: {"m": {cod: [anel, anel, ...]}, "uf": {sigla: [anel, ...]}}; cada anel é uma lista plana
[x0,y0,x1,y1,...] com longitude/latitude em 3 casas decimais.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import requests

from safra import config
from safra.clima import CABECALHOS, baixar_malha

SAIDA = Path("web/data/malha.json")


def aneis(geom: dict) -> list[list[float]]:
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    saida = []
    for poly in polys:
        anel = poly[0]  # só o contorno externo
        if len(anel) < 4:
            continue
        plano, anterior = [], None
        for x, y in anel:
            par = (round(x, 2), round(y, 2))  # ~1 km: suficiente para o mapa do Brasil
            if par != anterior:
                plano += list(par)
                anterior = par
        if len(plano) >= 8:
            saida.append(plano)
    return saida


def main() -> None:
    cat = pd.read_csv(config.PROCESSADOS / "centros_municipios.csv", dtype={"cod_municipio": str})
    quer = set(cat["cod_municipio"])
    m = {}
    for cod_uf in config.UFS:
        malha = baixar_malha(cod_uf)
        for f in malha["features"]:
            cod = str(f["properties"]["codarea"])
            if cod in quer:
                m[cod] = aneis(f["geometry"])
        print(config.UFS[cod_uf], len(m), flush=True)
    uf = {}
    for cod_uf, sigla in config.UFS.items():
        url = (f"https://servicodados.ibge.gov.br/api/v3/malhas/estados/{cod_uf}"
               "?qualidade=minima&formato=application/vnd.geo+json")
        r = requests.get(url, timeout=120, headers=CABECALHOS)
        r.raise_for_status()
        uf[sigla] = aneis(r.json()["features"][0]["geometry"])
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text(json.dumps({"m": m, "uf": uf}, separators=(",", ":")))
    print(f"{len(m)} municípios, {SAIDA.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    sys.exit(main())
