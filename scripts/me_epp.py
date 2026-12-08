"""Benefício para ME/EPP de cada licitação aberta (dos itens publicados no PNCP): exclusiva, cota reservada,
subcontratação ou sem benefício. Grava em "meEpp" e numa linha "ME/EPP: ..." nas observações (substitui a anterior).

Uso: python me_epp.py           (abertas ainda sem a informação)
     python me_epp.py --todas   (refaz todas as abertas)
     python me_epp.py --teste   (só mostra)
"""
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import horario_disputa as h
import triagem_documentos as t

NOMES = {1: "EXCLUSIVA para ME/EPP", 2: "subcontratação de ME/EPP", 3: "cota reservada para ME/EPP",
         4: "sem exclusividade nem cota", 5: "benefício não se aplica"}


def beneficio(link):
    m = re.search(r"editais/(\d+)/(\d+)/(\d+)", link or "")
    if not m:
        return None
    itens = json.loads(h.http(f"https://pncp.gov.br/pncp-api/v1/orgaos/{m[1]}/compras/{m[2]}/{m[3]}/itens?pagina=1&tamanhoPagina=500"))
    tipos = sorted({int(i.get("tipoBeneficio") or 5) for i in itens})
    if not tipos:
        return None
    if tipos == [1]:
        txt = "licitação EXCLUSIVA para ME/EPP (LM não participa se não for ME/EPP)"
    elif len(tipos) == 1:
        txt = NOMES.get(tipos[0], "não informado").capitalize()
        if tipos[0] in (4, 5):
            txt += " — vale só o empate ficto da LC 123/2006 (preferência de ME/EPP até 5% acima no pregão / 10% na concorrência)"
    else:
        txt = "itens com benefícios diferentes: " + ", ".join(NOMES.get(x, str(x)) for x in tipos)
    return {"tipos": tipos, "texto": txt, "exclusiva": tipos == [1], "temBeneficio": any(x in (1, 2, 3) for x in tipos)}


def main():
    agora = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M")
    for doc_id, l in h.licitacoes():
        link = (l.get("pncp") or {}).get("linkPncp")
        if not link or l.get("duplicadaDe") or (l.get("dataSessao") or "9")[:16] < agora:
            continue
        if l.get("meEpp") and "--todas" not in sys.argv:
            continue
        try:
            b = beneficio(link)
        except Exception as e:
            print(f"falha {doc_id}: {e}")
            continue
        if not b:
            continue
        obs = re.sub(r"\s*ME/EPP: [^\n]*?(\.|$)(?=\s|$)", "", l.get("observacao") or "").strip()
        dados = {"meEpp": b, "observacao": (obs + " " if obs else "") + "ME/EPP: " + b["texto"] + "."}
        print(f"{(l.get('cidade') or '')[:26]:26} | {b['texto'][:100]}")
        if "--teste" not in sys.argv:
            mascara = "&".join(f"updateMask.fieldPaths={k}" for k in dados)
            corpo = json.dumps({"fields": {k: t.campo(v) for k, v in dados.items()}}).encode()
            h.http(f"{h.DOCS}/licitacoes/{doc_id}?key={h.CHAVE}&{mascara}", "PATCH", corpo)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
