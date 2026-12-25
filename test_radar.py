"""python -m unittest test_radar -v      (não usa a internet: o WhatsApp de teste é um servidor local)"""
import contextlib
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import radar

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Blog</title>
<item><title>Primeiro post</title><link>https://exemplo.com/1</link><guid>g-1</guid></item>
<item><title>Segundo post</title><link>https://exemplo.com/2</link><guid>g-2</guid></item>
<item><title>Sem guid</title><link>https://exemplo.com/3</link></item></channel></rss>""".encode()
ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Nota</title><id>a-1</id>
<link rel="self" href="https://exemplo.com/feed"/><link rel="alternate" href="https://exemplo.com/a"/></entry></feed>""".encode()
GITHUB = json.dumps([{"id": 20, "tag_name": "v2.0", "name": "v2.0", "body": "## Mudanças\n- novo\n\n- rápido", "html_url": "https://exemplo.com/v2"},
                     {"id": 19, "tag_name": "v1.9", "name": "Correções", "body": None, "html_url": ""}]).encode()


class Leitores(unittest.TestCase):
    def test_rss_traz_titulo_link_e_id_de_cada_item(self):
        itens = radar.ler_rss("Blog", RSS)
        self.assertEqual([i["titulo"] for i in itens], ["Blog: Primeiro post", "Blog: Segundo post", "Blog: Sem guid"])
        self.assertEqual([i["id"] for i in itens], ["Blog:g-1", "Blog:g-2", "Blog:https://exemplo.com/3"])
        self.assertEqual(itens[0]["url"], "https://exemplo.com/1")

    def test_atom_pega_o_link_da_pagina_e_nao_o_do_feed(self):
        self.assertEqual(radar.ler_rss("X", ATOM), [{"id": "X:a-1", "versao": "Nota", "titulo": "X: Nota", "resumo": [], "url": "https://exemplo.com/a"}])

    def test_github(self):
        a, b = radar.ler_github("App", GITHUB)
        self.assertEqual((a["titulo"], a["resumo"]), ("App: v2.0", ["- novo", "- rápido"]))
        self.assertEqual((b["titulo"], b["resumo"]), ("App v1.9: Correções", []))

    def test_etiqueta_reaproveitada_conta_como_novidade(self):
        """O n8n publica sempre a mais nova também como "stable": a etiqueta é a mesma, a publicação é outra."""
        antes, depois = (radar.ler_github("n8n", json.dumps([{"id": n, "tag_name": "stable"}]).encode())[0]["id"] for n in (1, 2))
        self.assertNotEqual(antes, depois)

    def test_so_http(self):
        with self.assertRaises(ValueError):
            radar.baixar("file:///etc/passwd")


class Rodada(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        antes = radar.PASTA, radar.buscar_novos.__defaults__
        self.addCleanup(lambda: (setattr(radar, "PASTA", antes[0]), setattr(radar.buscar_novos, "__defaults__", antes[1])))
        radar.PASTA = self.pasta = Path(tmp.name)
        radar.buscar_novos.__defaults__ = (self.falso_download,)
        self.fora = set()
        (self.pasta / "feeds.json").write_text(json.dumps([
            {"nome": "Blog", "tipo": "rss", "url": "rss"}, {"nome": "App", "tipo": "github", "url": "git"}]), "utf-8")
        self.recebidos, self.codigo = [], 201
        teste = self

        class Zap(BaseHTTPRequestHandler):
            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                teste.recebidos.append((self.path, self.headers["apikey"], corpo))
                self.send_response(teste.codigo)
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Zap)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        (self.pasta / "config.env").write_text(
            f"# teste\nEVOLUTION_BASE_URL=http://127.0.0.1:{srv.server_port}/\nEVOLUTION_INSTANCE=minha\n"
            "EVOLUTION_APIKEY=chave-de-teste\nNUMERO=5500000000000\n", "utf-8")

    def falso_download(self, url):
        if url in self.fora:
            raise OSError("fora do ar")
        return {"rss": RSS, "git": GITHUB}[url]

    def rodar(self, *args):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = radar.main(list(args))
        return codigo, saida.getvalue()

    def test_manda_uma_vez_so(self):
        self.assertEqual(self.rodar()[0], 0)
        caminho, chave, corpo = self.recebidos[0]
        self.assertEqual((caminho, chave, corpo["number"]), ("/message/sendText/minha", "chave-de-teste", "5500000000000"))
        self.assertIn("Segundo post", corpo["text"])
        self.assertIn("nada novo", self.rodar()[1])
        self.assertEqual(len(self.recebidos), 1)

    def test_falha_no_envio_tenta_de_novo_depois(self):
        self.codigo = 500
        self.assertEqual(self.rodar()[0], 1)
        self.codigo = 201
        self.assertEqual(self.rodar()[0], 0)
        self.assertEqual(self.recebidos[0][2]["text"].split("\n", 1)[1], self.recebidos[1][2]["text"].split("\n", 1)[1])

    def test_testar_nao_manda_nem_marca(self):
        self.assertIn("Primeiro post", self.rodar("--testar")[1])
        self.assertEqual(self.recebidos, [])
        self.assertFalse((self.pasta / "vistos.json").exists())

    def test_filtro_da_fonte(self):
        (self.pasta / "feeds.json").write_text(json.dumps([{"nome": "App", "tipo": "github", "url": "git", "filtro": r"^v1\."}]), "utf-8")
        texto = self.rodar("--testar")[1]
        self.assertIn("v1.9", texto)
        self.assertNotIn("v2.0", texto)

    def test_uma_fonte_fora_do_ar_nao_derruba_a_outra(self):
        self.fora = {"rss"}
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 0)
        self.assertIn("[erro] Blog", saida)
        self.assertIn("v2.0", self.recebidos[0][2]["text"])

    def test_guarda_os_mais_recentes(self):
        radar.gravar_vistos([str(n) for n in range(radar.LEMBRAR + 5)])
        vistos = radar.ler_vistos()
        self.assertEqual((len(vistos), vistos[0], vistos[-1]), (radar.LEMBRAR, "5", str(radar.LEMBRAR + 4)))


if __name__ == "__main__":
    unittest.main()
