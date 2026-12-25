#!/usr/bin/env python3
"""Avisa no WhatsApp quando sai novidade nas fontes que você segue (versões no GitHub, RSS e Atom).

    python radar.py            busca, manda o que for novo e guarda o que já foi visto
    python radar.py --testar   busca e só mostra na tela: não manda nada nem marca como visto

Fontes em feeds.json. Dados do WhatsApp em config.env (veja config.env.example).
Só usa a biblioteca padrão do Python, então roda até num Android velho com Termux.
"""
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

PASTA = Path(os.environ.get("RADAR_PASTA") or Path(__file__).resolve().parent)
ATOM = "{http://www.w3.org/2005/Atom}"
LEMBRAR = 1000   # quantos itens já vistos ficam guardados
POR_FONTE = 5    # quantos itens olhar em cada fonte


def ler_config():
    cfg = {}
    arq = PASTA / "config.env"
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                chave, valor = linha.split("=", 1)
                cfg[chave.strip()] = valor.strip().strip("\"'")
    return cfg


def ler_vistos():
    arq = PASTA / "vistos.json"
    return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else []


def gravar_vistos(vistos):
    """Grava num arquivo ao lado e troca, para uma queda no meio não estragar a lista."""
    novo = PASTA / "vistos.json.novo"
    novo.write_text(json.dumps(vistos[-LEMBRAR:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(novo, PASTA / "vistos.json")


def baixar(url):
    if not url.startswith(("http://", "https://")):
        raise ValueError("endereço precisa começar com http:// ou https://")
    pedido = urllib.request.Request(url, headers={"User-Agent": "radar-de-novidades"})
    with urllib.request.urlopen(pedido, timeout=20) as r:
        return r.read()


def ler_github(nome, dados):
    itens = []
    for v in json.loads(dados):
        versao = v.get("tag_name") or str(v["id"])
        titulo = v.get("name") or versao
        linhas = [x.strip() for x in (v.get("body") or "").splitlines()]
        # pelo número da publicação, e não pela etiqueta: há projeto que reaproveita etiqueta, como "stable"
        itens.append({"id": f"{nome}:{v['id']}", "versao": versao,
                      "titulo": f"{nome}: {titulo}" if versao in titulo else f"{nome} {versao}: {titulo}",
                      "resumo": [x for x in linhas if x and not x.startswith("#")][:3],
                      "url": v.get("html_url", "")})
    return itens


def _texto(entrada, *nomes):
    """Texto do primeiro campo que existir. Compara com None porque um campo sem filhos vale como falso."""
    for nome in nomes:
        campo = entrada.find(nome)
        if campo is not None and (campo.text or "").strip():
            return campo.text.strip()
    return ""


def ler_rss(nome, dados):
    """RSS 2.0 (item) e Atom (entry)."""
    raiz = ET.fromstring(dados)
    entradas = raiz.findall(".//item") or raiz.findall(f".//{ATOM}entry")
    itens = []
    for e in entradas:
        titulo = _texto(e, "title", ATOM + "title") or "(sem título)"
        url = _texto(e, "link")
        if not url:
            links = e.findall(ATOM + "link")
            certo = next((x for x in links if x.get("rel", "alternate") == "alternate"), links[0] if links else None)
            url = certo.get("href", "") if certo is not None else ""
        itens.append({"id": f"{nome}:{_texto(e, 'guid', ATOM + 'id') or url or titulo}", "versao": titulo,
                      "titulo": f"{nome}: {titulo}", "resumo": [], "url": url})
    return itens


LEITORES = {"github": ler_github, "rss": ler_rss}


def buscar_novos(vistos, buscar=baixar):
    """Itens ainda não vistos. Fonte que falha é avisada e não derruba as outras."""
    conhecidos, novos = set(vistos), []
    for fonte in json.loads((PASTA / "feeds.json").read_text(encoding="utf-8")):
        try:
            itens = LEITORES[fonte["tipo"]](fonte["nome"], buscar(fonte["url"]))
            itens = [i for i in itens if re.search(fonte.get("filtro", ""), i["versao"])][:POR_FONTE]
        except Exception as erro:
            print(f"[erro] {fonte.get('nome', '?')}: {type(erro).__name__}: {erro}", file=sys.stderr)
            continue
        for item in itens:
            if item["id"] not in conhecidos:
                conhecidos.add(item["id"])
                novos.append(item)
    return novos


def montar(itens):
    linhas = [f"*Novidades* {time.strftime('%d/%m %H:%M')}"]
    for item in itens:
        linhas += ["", f"▸ {item['titulo']}", *(f"  {x[:200]}" for x in item["resumo"])]
        if item["url"]:
            linhas.append(f"  {item['url']}")
    return "\n".join(linhas)


def mandar(cfg, texto):
    """Manda pela Evolution API. Devolve True só quando a API aceitou."""
    dados = [cfg.get(c, "") for c in ("EVOLUTION_BASE_URL", "EVOLUTION_INSTANCE", "EVOLUTION_APIKEY", "NUMERO")]
    if not all(dados):
        print("[aviso] config.env incompleto: o resumo ficou só na tela", file=sys.stderr)
        return False
    base, instancia, chave, numero = dados
    pedido = urllib.request.Request(
        f"{base.rstrip('/')}/message/sendText/{instancia}", method="POST",
        data=json.dumps({"number": numero, "text": texto}).encode("utf-8"),
        headers={"Content-Type": "application/json", "apikey": chave})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            print(f"[ok] mandado (HTTP {r.status})")
            return True
    except OSError as erro:
        print(f"[erro] WhatsApp: {erro}", file=sys.stderr)
        return False


def main(args):
    testar = "--testar" in args
    vistos = ler_vistos()
    novos = buscar_novos(vistos)
    if not novos:
        print("nada novo")
        return 0
    texto = montar(novos)
    print(texto)
    if testar:
        return 0
    if not mandar(ler_config(), texto):
        return 1  # não marca como visto: a próxima rodada tenta de novo
    gravar_vistos(vistos + [i["id"] for i in novos])
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
