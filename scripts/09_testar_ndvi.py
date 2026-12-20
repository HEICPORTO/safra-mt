"""Teste de viabilidade do NDVI: busca imagens Sentinel-2 (Earth Search, AWS, sem cadastro)
em um ponto e calcula o NDVI numa janela pequena. Só imprime um relatório."""
import json, sys, time
import numpy as np
import rasterio
from rasterio.windows import from_bounds
from pyproj import Transformer
from pystac_client import Client

LAT, LON = -12.5425, -55.7211        # ponto de teste (região de Sorriso-MT)
RAIO = 150                            # metros em volta do ponto
INI, FIM = "2025-11-01", "2026-03-31"

t0 = time.time()
cli = Client.open("https://earth-search.aws.element84.com/v1")
busca = cli.search(collections=["sentinel-2-l2a"], intersects={"type": "Point", "coordinates": [LON, LAT]},
                   datetime=f"{INI}/{FIM}", query={"eo:cloud_cover": {"lt": 80}}, max_items=60)
itens = sorted(busca.items(), key=lambda i: i.datetime)
print(f"imagens encontradas: {len(itens)} (busca em {time.time()-t0:.1f}s)")
saida = []
for it in itens:
    try:
        epsg = it.properties.get("proj:epsg") or int(str(it.properties["proj:code"]).split(":")[1])
        x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(LON, LAT)
        caixa = (x - RAIO, y - RAIO, x + RAIO, y + RAIO)
        def refl(nome):   # reflectância = DN * escala + deslocamento (a partir de 2022 o deslocamento é -0,1)
            rb = (it.assets[nome].extra_fields.get("raster:bands") or [{}])[0]
            return rb.get("scale", 0.0001), rb.get("offset", -0.1)
        def ler(nome, shape=None, corrigir=True):
            with rasterio.open(it.assets[nome].href) as r:
                dn = r.read(1, window=from_bounds(*caixa, transform=r.transform), out_shape=shape, boundless=False).astype("float32")
            if not corrigir:
                return dn
            esc, off = refl(nome)
            return np.clip(dn * esc + off, 0, 1.5)
        red = ler("red"); nir = ler("nir", red.shape); scl = ler("scl", red.shape, corrigir=False)
        ok = np.isin(scl, [4, 5, 6, 7]) & ((nir + red) > 0.01)      # vegetação, solo, água, não classificado; sem nuvem/sombra
        ndvi = (nir - red) / np.where((nir + red) == 0, 1, nir + red)
        v = ndvi[ok]
        saida.append({"data": it.datetime.strftime("%Y-%m-%d"), "nuvens_cena_%": round(it.properties.get("eo:cloud_cover", -1), 1),
                      "pixels_validos": int(ok.sum()), "pixels": int(ok.size), "ndvi_medio": round(float(v.mean()), 3) if v.size else None})
    except Exception as e:
        saida.append({"data": it.datetime.strftime("%Y-%m-%d"), "erro": str(e)[:120]})
for s in saida:
    print(json.dumps(s, ensure_ascii=False))
bons = [s for s in saida if s.get("ndvi_medio") is not None]
print(f"\nresumo: {len(bons)} datas com NDVI de {len(saida)} tentadas; tempo total {time.time()-t0:.0f}s")
if not bons:
    sys.exit(1)
