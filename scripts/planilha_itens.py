"""Planilha orçamentária de cada licitação aberta: lê os itens (serviço, unidade, quantidade, preço total) e grava
no controle a PORCENTAGEM de cada item sobre o total, em "planilhaItens" (ordenado do maior para o menor).
Procura a planilha nos documentos do PNCP (PDF, .xlsx ou .zip). Não mexe no que a equipe editou à mão.

Uso: python planilha_itens.py            (licitações abertas ainda sem a planilha)
     python planilha_itens.py --todas    (refaz todas as abertas)
     python planilha_itens.py --teste    (só mostra)
     python planilha_itens.py --arquivo caminho.pdf [--id ID]   (lê um arquivo local; com --id grava naquela licitação)
"""
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import horario_disputa as h
import triagem_documentos as t

VERSAO = 2
DIN = r"\d{1,3}(?:\.\d{3})*,\d{2}"
UN = (r"m2|m²|m3|m³|m3xkm|m³xkm|m3\s*x\s*km|txkm|t\s*x\s*km|tkm|m|ml|km|t|ton|kg|l|un|und|unid|und\.|vb|verba|cj|h|hr|"
      r"mes|mês|dia|pt|pç|pc|kit|jg|m2xmes|ha|cx|sc|gl")
RX_ITEM = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3}){1,4}|\d{1,2}(?=\.?\s+[A-ZÀ-Ú]{3}))\.?\s")
RX_UNQ = re.compile(rf"\s({UN}|%)\.?\s+(?:BDI\s?\d?\s+)?(\d{{1,3}}(?:\.\d{{3}})*(?:,\d{{1,4}})?|\d+(?:,\d{{1,4}})?)\s", re.I)


def itens_do_texto(texto):
    """[(item, descricao, unidade, quantidade, total)] dos itens de serviço (as linhas de grupo ficam de fora)."""
    blocos, atual = [], None
    for linha in texto.splitlines():
        if RX_ITEM.match(linha):
            if atual:
                blocos.append(atual)
            atual = linha
        elif atual is not None and len(atual) < 1500:
            atual += " " + linha
    if atual:
        blocos.append(atual)
    itens, vistos = [], set()
    TITULOS.clear()
    for b in blocos:
        b = re.sub(r"\s+", " ", b) + " "
        m = RX_UNQ.search(b)
        if not m:
            # linha de grupo/subgrupo: guarda o título (sem os valores)
            num = RX_ITEM.match(b).group(1) if RX_ITEM.match(b) else ""
            tit = re.split(r"\s(-|\d{1,3}(?:\.\d{3})*,\d{2})(\s|$)", b[RX_ITEM.match(b).end():] if num else "")[0].strip(" -")
            if num and tit and num not in TITULOS:
                TITULOS[num] = tit[:80]
            continue
        valores = re.findall(DIN, b[m.end() - 1:m.end() + 110])   # só os números logo após a quantidade
        if not valores:
            continue
        total = float(valores[-1].replace(".", "").replace(",", "."))
        if total <= 0:
            continue
        num = RX_ITEM.match(b).group(1)
        desc = b[RX_ITEM.match(b).end():m.start()]
        # tira fonte e código (SINAPI 94273, SETOP ED-7623, DER-MG RO-12345, etc.)
        desc = re.sub(r"^\s*((sinapi|setop|sicro|der\S*|dnit|sudecap|cpos|emop|orse|propria|pr[oó]pri[ao]|cotac\S*|composi\S*|comp\.?|insumo)\s*)*[\w./-]*\d[\w./-]*\s+", "", desc, flags=re.I).strip()
        if len(desc) < 4 or re.match(r"(sub)?total", desc, re.I):
            continue
        chave = (num, round(total, 2))
        if chave in vistos:
            continue
        vistos.add(chave)
        itens.append((num, desc[:160], m.group(1).upper().replace(" ", ""), m.group(2), total))
    return itens


TITULOS = {}
RX_GRUPO1 = re.compile(r"^\s*(\d{1,2})\.?\s+([A-ZÀ-Ú][^\d\n]{3,80}?)\s+(?:-\s+)*(?:[\w ]*?\s)?\d{1,3}(?:\.\d{3})*,\d{2}", re.M)


def grupos(itens, texto=""):
    """Soma os itens por grupo (1º nível da numeração). Grupo com mais de 60% é aberto nos subgrupos."""
    for m in RX_GRUPO1.finditer(texto):
        TITULOS.setdefault(m.group(1), m.group(2).strip(" -"))
    total = sum(i[4] for i in itens) or 1

    def somar(nivel, filtro=""):
        g = {}
        for n, d, u, q, v in itens:
            p = n.split(".")
            if filtro and not n.startswith(filtro + "."):
                continue
            k = ".".join(p[:nivel])
            g[k] = g.get(k, 0) + v
        return g
    g1 = somar(1)
    # planilha de um grupo só (ex.: "1. OBRA ...") -> usa o 2º nível
    if len(g1) == 1:
        g1 = somar(2)
    saida = {}
    for k, v in g1.items():
        if v / total > 0.6 and len(somar(k.count(".") + 2, k)) > 1:
            saida.update(somar(k.count(".") + 2, k))
        else:
            saida[k] = v
    desc = {n: d for n, d, u, q, v in itens}
    return [{"grupo": k, "servico": (TITULOS.get(k) or desc.get(k) or f"Grupo {k}").upper(), "total": round(v, 2),
             "pct": round(100 * v / total, 2)} for k, v in sorted(saida.items(), key=lambda x: -x[1])]


def resumo(itens):
    total = sum(i[4] for i in itens)
    lista = [{"item": n, "servico": d, "un": u, "qtd": q, "total": round(v, 2), "pct": round(100 * v / total, 2)}
             for n, d, u, q, v in sorted(itens, key=lambda i: -i[4])]
    return total, lista


def curto(d):
    d = re.sub(r"\s*\(?AF_\d+/\d+\S*\)?", "", d).strip(" .,-")
    d = re.sub(r"^(SINAPI|SICRO|SEINFRA|SETOP|SICOR|SUDECAP)\s+", "", d, flags=re.I)
    return d[:60].rsplit(" ", 1)[0] if len(d) > 60 else d


def nome_servico(i):
    d = re.sub(r"\s*\(?AF_\d+/\d+\S*\)?", "", i["servico"]).strip(" .,-")
    return (d[:70].rsplit(" ", 1)[0] if len(d) > 70 else d).upper() + f" ({i['qtd']} {i['un']})"


def gravar(doc_id, l, itens, arq):
    """Grava itens e percentuais no controle (os serviços só se a equipe não editou). Devolve um resumo."""
    if itens:
        total, lista = resumo(itens)
        try:
            valor = float(l.get("valor") or 0)
        except (TypeError, ValueError):
            valor = 0
        confere = bool(valor) and abs(total - valor) / valor < 0.05
        dados = {"planilhaItens": lista[:40], "planilha": {"versao": VERSAO, "arquivo": arq[:120], "total": round(total, 2),
                                                          "itens": len(lista), "confereValor": confere}}
        gs = grupos(itens)
        # texto de edital lido como planilha: um "grupo" com quase tudo, ou nomes que são frases do edital
        if gs and (gs[0]["pct"] >= 95 or re.match(r"(O|A|AS|OS|DAS?|DOS?|CONSIDERANDO|DESCRI|ANEXO|MATRIZ|FUNDAMENTA|GRUPO \d|LIMPEZA \d)\b",
                                                  gs[0]["servico"])):
            confere = False
        if not confere:
            # soma não bate com o valor estimado: provavelmente não é a planilha (ou leitura falhou) -> não grava %
            dados = {"planilha": {"versao": VERSAO, "arquivo": arq[:120], "total": round(total, 2), "itens": len(lista),
                                  "confereValor": False, "conferir": True}}
        elif "servicos" not in (l.get("camposEditados") or []):
            # por GRUPO de serviço (1º nível da planilha; grupo com mais de 60% aberto nos subgrupos)
            gs = grupos(itens)
            dados["servicos"] = [{"nome": curto(g["servico"]),
                                  "pct": g["pct"]} for g in gs[:25]]
            dados["planilha"]["grupos"] = len(gs)
        topo = "; ".join(f"{s_['nome'][:30]} {s_['pct']:.1f}%" for s_ in dados.get("servicos", [])[:4])
    else:
        dados = {"planilha": {"versao": VERSAO, "itens": 0, "naoEncontrada": True}}
        topo = "planilha não encontrada nos documentos"
    if "planilhaItens" not in dados:
        topo = topo if not itens else f"planilha lida não confere com o valor estimado (soma {total:,.2f}) — não gravado"
        dados["planilhaItens"] = []
        # desfaz % gravados antes pela versão 1 (que não conferia a soma)
        if (l.get("planilha") or {}).get("versao") == 1 and "servicos" not in (l.get("camposEditados") or []):
            dados["servicos"] = []
    if "--teste" not in sys.argv:
        mascara = "&".join(f"updateMask.fieldPaths={k}" for k in dados)
        corpo = json.dumps({"fields": {k: t.campo(v) for k, v in dados.items()}}).encode()
        h.http(f"{h.DOCS}/licitacoes/{doc_id}?key={h.CHAVE}&{mascara}", "PATCH", corpo)
    return topo


def planilha_do_processo(link):
    """(itens, nome do arquivo) da planilha orçamentária publicada no PNCP."""
    m = re.search(r"editais/(\d+)/(\d+)/(\d+)", link or "")
    if not m:
        return [], ""
    arquivos = json.loads(h.http(f"https://pncp.gov.br/pncp-api/v1/orgaos/{m[1]}/compras/{m[2]}/{m[3]}/arquivos"))

    def ordem(a):
        n = h.norm(unquote(a.get("titulo") or "") + " " + (a.get("tipoDocumentoNome") or ""))
        if re.search(r"planilha|orcament|\bpo\b|quantitativ", n):
            return 0
        if re.search(r"\.(xlsx|zip|rar)$", n) or re.search(r"anexo|projeto|termo de referencia|\btr\b|basico", n):
            return 1
        return 2 if "edital" in n else 3
    melhor, nome = [], ""
    for a in sorted(arquivos, key=ordem)[:6]:
        if ordem(a) == 3:
            continue
        titulo = unquote(a.get("titulo") or "")
        try:
            tx = t.texto_de(titulo, h.http(a["url"]))
        except Exception as e:
            print(f"   não li {titulo[:60]}: {e}")
            continue
        its = itens_do_texto(tx)
        if len(its) > len(melhor):
            melhor, nome, tits = its, titulo, dict(TITULOS)
        if len(melhor) >= 3 and ordem(a) == 0:
            break
        time.sleep(0.5)
    if melhor:
        TITULOS.clear()
        TITULOS.update(tits)
    return melhor, nome


def main():
    if "--arquivo" in sys.argv:
        cam = sys.argv[sys.argv.index("--arquivo") + 1]
        total, lista = resumo(itens_do_texto(t.texto_de(cam, open(cam, "rb").read())))
        for i in lista:
            print(f"{i['pct']:6.2f}%  {i['total']:>14,.2f}  {i['qtd']:>12} {i['un']:6} {i['servico'][:80]}")
        print(f"total {total:,.2f}")
        if "--id" in sys.argv:   # grava num registro (licitação sem PNCP, com a planilha baixada do portal)
            i = sys.argv[sys.argv.index("--id") + 1]
            print(gravar(i, dict(h.licitacoes())[i], itens_do_texto(t.texto_de(cam, open(cam, "rb").read())), cam.replace("\\", "/").split("/")[-1]))
        return
    agora = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M")
    feitos = 0
    for doc_id, l in h.licitacoes():
        link = (l.get("pncp") or {}).get("linkPncp")
        if not link or l.get("duplicadaDe") or (l.get("dataSessao") or "9")[:16] < agora:
            continue
        if "planilhaItens" in (l.get("camposEditados") or []):
            continue
        pl = l.get("planilha") or {}
        if isinstance(pl, dict) and pl.get("versao") == VERSAO and "--todas" not in sys.argv:
            continue
        try:
            itens, arq = planilha_do_processo(link)
        except Exception as e:
            print(f"falha {doc_id}: {e}")
            continue
        print(f"{(l.get('cidade') or '')[:24]:24} | {gravar(doc_id, l, itens, arq)[:120]}")
        feitos += 1
    print(f"{feitos} licitações verificadas")


if __name__ == "__main__":
    main()
