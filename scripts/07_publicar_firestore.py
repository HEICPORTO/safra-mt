"""Etapa 5b: grava previsões e catálogo no Firestore (Firebase).

Uso:
    python scripts/07_publicar_firestore.py --dry-run   # só monta e confere, não grava
    python scripts/07_publicar_firestore.py             # grava (precisa da chave do Firebase)

A chave da conta de serviço vem da variável de ambiente FIREBASE_SERVICE_ACCOUNT (o
conteúdo do arquivo .json). No GitHub ela fica em Settings > Secrets > Actions. Nunca
coloque a chave no código nem no repositório.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

from safra import config, publicar

LOTE = 400  # o Firestore aceita até 500 operações por lote


def carregar():
    p = config.PROCESSADOS
    obrigatorios = ["base_treino.parquet", "centros_municipios.csv", "previsao_atual.parquet",
                    "desempenho_por_fase.csv", "larguras_intervalo.csv", "importancia_por_fase.csv"]
    faltando = [a for a in obrigatorios if not (p / a).exists()]
    if faltando:
        raise SystemExit(f"Faltam arquivos (rode as etapas anteriores): {faltando}")
    base = pd.read_parquet(p / "base_treino.parquet")
    centros = pd.read_csv(p / "centros_municipios.csv", dtype={"cod_municipio": str})
    prev_atual = pd.read_parquet(p / "previsao_atual.parquet")
    prev_fases = pd.read_parquet(p / "previsoes_fases.parquet") if (p / "previsoes_fases.parquet").exists() else None
    desempenho = pd.read_csv(p / "desempenho_por_fase.csv")
    larguras = pd.read_csv(p / "larguras_intervalo.csv")
    importancia = pd.read_csv(p / "importancia_por_fase.csv")
    return base, centros, prev_atual, prev_fases, desempenho, larguras, importancia


def montar_tudo():
    base, centros, prev_atual, prev_fases, desempenho, larguras, importancia = carregar()
    docs = {"catalogo/municipios": publicar.documento_catalogo(base, centros)}
    docs.update(publicar.documentos_previsoes(prev_atual))
    periodo = "sem teste" if prev_fases is None else f"{int(prev_fases['ano'].min())}-{int(prev_fases['ano'].max())}"
    docs["modelo/desempenho"] = publicar.documento_desempenho(desempenho, larguras, importancia, periodo)
    docs.update(publicar.documentos_municipios(base, centros, prev_atual, prev_fases))
    docs["meta/atualizacao"] = {
        "atualizado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "safras": sorted(int(a) for a in prev_atual["ano_safra"].unique()),
        "municipios": int(prev_atual["cod_municipio"].nunique()),
    }
    return docs


def gravar(docs: dict[str, dict]) -> None:
    import firebase_admin
    from firebase_admin import credentials, firestore

    chave = os.environ.get("FIREBASE_SERVICE_ACCOUNT")
    if not chave:
        raise SystemExit("Defina a variável FIREBASE_SERVICE_ACCOUNT com o conteúdo da chave .json.")
    firebase_admin.initialize_app(credentials.Certificate(json.loads(chave)))
    db = firestore.client()

    # Ordem: o que o site lê primeiro; o carimbo de atualização por último
    ordem = (
        [c for c in docs if c.startswith(("catalogo/", "previsoes/", "modelo/"))]
        + [c for c in docs if c.startswith("municipios/")]
        + [c for c in docs if c.startswith("meta/")]
    )
    for i in range(0, len(ordem), LOTE):
        lote = db.batch()
        for caminho in ordem[i : i + LOTE]:
            lote.set(db.document(caminho), docs[caminho])
        for tentativa in range(3):
            try:
                lote.commit()
                break
            except Exception as erro:  # noqa: BLE001
                if tentativa == 2:
                    raise
                print(f"  lote falhou ({str(erro)[:80]}), tentando de novo...")
                time.sleep(5 * (tentativa + 1))
        print(f"  {min(i + LOTE, len(ordem))}/{len(ordem)} documentos gravados", flush=True)


def main(argv: list[str]) -> int:
    docs = montar_tudo()
    grandes = publicar.conferir_tamanho(docs)
    if grandes:
        print(f"Documentos grandes demais: {grandes}", file=sys.stderr)
        return 1

    por_colecao: dict[str, int] = {}
    for caminho in docs:
        por_colecao[caminho.split("/")[0]] = por_colecao.get(caminho.split("/")[0], 0) + 1
    maior = max(docs, key=lambda c: len(json.dumps(docs[c], ensure_ascii=False)))
    print("Documentos montados:", por_colecao)
    print(f"Maior documento: {maior} ({len(json.dumps(docs[maior], ensure_ascii=False)) / 1024:.0f} KB)")

    if "--dry-run" in argv:
        print("Modo de teste: nada foi gravado.")
        return 0
    print(f"Gravando {len(docs)} documentos no Firestore...")
    gravar(docs)
    print("Pronto.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
