"""
2.0.0-alfa.6: o Coletor Individual preparado pelo painel (sem terminal) e a
atualizacao do firmware pelo Wi-Fi. Pasta temporaria (preparacao do
test_backend); a porta USB e a placa sao simuladas (nenhum hardware).

    python -m unittest discover -s testes -v
"""

import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import servidor  # noqa: E402

import dispositivos  # noqa: E402
import provisionar_coletor as pc  # noqa: E402
import receptor_push as rp  # noqa: E402
import setores  # noqa: E402

MESTRA = "mestra-de-teste-0123456789abcdef"


def firmware_falso(versao="4.0.0-alfa.9", tamanho=4096):
    corpo = b"\xe9" + b"\x00" * 63 + b"Coletor Individual - firmware \x00" + b"\x00" + versao.encode() + b"\x00"
    return corpo + b"\x5a" * (tamanho - len(corpo))


class TesteColetorPeloPainel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["COLETOR_CHAVE_MESTRA"] = MESTRA
        cls.srv = servidor._ServidorExclusivo(("::1", 0), servidor.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://[::1]:{cls.srv.server_address[1]}"
        if not servidor.banco.obter_setor("tecelagem-usb"):
            setores.criar(servidor.banco, {"nome": "Tecelagem USB", "tipoColeta": "unitario"})
        # placa simulada na "COM99"
        cls.antigos = (pc.listar_portas, pc.preparar_pela_usb, pc.reconhecer_placa)
        cls.chamadas = []
        cls.placa = {"tipo": "individual"}  # o que a "placa" na COM99 responde (2.0.0-alfa.13)

        def preparar(porta, mestra, ssid, senha, srv, ap_senha="", registro=None, gravar=None, apagar=False, ssid2="", senha2=""):
            cls.chamadas.append({"porta": porta, "mestra": mestra, "ssid": ssid, "senha": senha, "servidor": srv,
                                 "gravar": gravar, "apagar": apagar})
            if ssid == "erro":
                raise pc.ErroProvisionamento("o aparelho recusou CHAVE")
            return {"dispositivo": "esp-0000000000C1", "etiqueta": "CI-0000C1", "firmware": "4.0.0-alfa.3",
                    "provisionado": True, "ssid": ssid, "servidor": srv, "saude": {"rssi": 0}}
        pc.listar_portas = lambda: [{"porta": "COM99", "descricao": "USB-Enhanced-SERIAL CH9102", "chip": "WCH", "provavelEsp": True}]
        pc.preparar_pela_usb = preparar
        def reconhecer(porta):
            if cls.placa["tipo"] != "individual":
                return dict(cls.placa)
            return {"tipo": "individual", "status": {"dispositivo": "esp-0000000000C1", "etiqueta": "CI-0000C1",
                                                     "firmware": "4.0.0-alfa.3", "provisionado": False, "saude": {}}}
        pc.reconhecer_placa = reconhecer

    @classmethod
    def tearDownClass(cls):
        pc.listar_portas, pc.preparar_pela_usb, pc.reconhecer_placa = cls.antigos
        cls.srv.shutdown()
        cls.srv.server_close()
        os.environ.pop("COLETOR_CHAVE_MESTRA", None)

    def pedir(self, caminho, corpo=None, bruto=None):
        dados = bruto if bruto is not None else (json.dumps(corpo).encode() if corpo is not None else None)
        req = urllib.request.Request(self.base + caminho, data=dados, method="POST" if dados is not None else "GET",
                                     headers={"Content-Type": "application/octet-stream" if bruto is not None else "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                conteudo = r.read()
                return r.status, (json.loads(conteudo) if r.headers.get("Content-Type", "").startswith("application/json") else conteudo)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_preparar_pela_usb_ja_adotando(self):
        st, r = self.pedir("/coletores/usb")
        self.assertEqual((st, r["portas"][0]["porta"], r["rede"]), (200, "COM99", {"ssid": "", "temSenha": False}))
        self.assertTrue(r["temChaveMestra"])
        self.assertTrue(all(s.startswith("http://") for s in r["servidores"]))
        porta = self.srv.server_address[1]  # a porta em que este servidor atende (nunca a 80 de producao)
        self.assertTrue(all(s.endswith(f":{porta}") for s in r["servidores"]), r["servidores"])
        st, r = self.pedir("/coletores/usb", {"acao": "ler", "porta": "COM99"})
        self.assertEqual((st, r["tipo"], r["aparelho"]["etiqueta"]), (200, "individual", "CI-0000C1"))
        self.assertEqual(self.pedir("/coletores/usb", {"acao": "ler", "porta": "COM1"})[0], 400)  # porta que nao existe
        st, r = self.pedir("/coletores/usb", {"acao": "preparar", "porta": "COM99", "ssid": "COLETORES", "senha": "senha-da-rede",
                                              "lembrar": True, "servidor": "http://10.20.0.1", "setor": "tecelagem-usb",
                                              "maquina": 5, "apelido": "Tear 5"})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.chamadas[-1]["mestra"], MESTRA)
        d = r["dispositivo"]
        self.assertEqual((d["situacao"], d["setor"], d["maquina"], d["apelido"]), ("ativo", "tecelagem-usb", 5, "Tear 5"))
        self.assertIn("5", servidor.banco.obter_maquinas("tecelagem-usb"))  # a maquina foi cadastrada
        # a rede ficou guardada: o GET nunca devolve a senha, e o proximo pode ir sem ela
        st, r = self.pedir("/coletores/usb")
        self.assertEqual(r["rede"], {"ssid": "COLETORES", "temSenha": True})
        self.assertNotIn("senha-da-rede", json.dumps(r))
        self.pedir("/coletores/usb", {"acao": "preparar", "porta": "COM99", "ssid": "COLETORES", "servidor": "http://10.20.0.1"})
        self.assertEqual(self.chamadas[-1]["senha"], "senha-da-rede")
        # erro do aparelho chega ao painel como mensagem
        st, r = self.pedir("/coletores/usb", {"acao": "preparar", "porta": "COM99", "ssid": "erro", "servidor": "http://10.20.0.1"})
        self.assertEqual(st, 400)
        self.assertIn("recusou", r["erro"])
        # leitura do Coletor Coletivo pelo cabo ligada: nenhuma porta e aberta
        antigo = servidor._leitura_pelo_cabo
        servidor._leitura_pelo_cabo = lambda: True
        try:
            self.assertEqual(self.pedir("/coletores/usb", {"acao": "ler", "porta": "COM99"})[0], 409)
        finally:
            servidor._leitura_pelo_cabo = antigo

    def test_atualizar_firmware_pelo_wifi(self):
        b = servidor.banco
        # validacao do .bin
        self.assertEqual(pc.ler_firmware_bin(firmware_falso())["versao"], "4.0.0-alfa.9")
        for nome, dados in (("vazio", b""), ("magia", b"\x00" + firmware_falso()[1:]), ("outro firmware", b"\xe9" + b"\x00" * 4000),
                            ("grande", firmware_falso(tamanho=pc.TAMANHO_MAX_FIRMWARE + 10))):
            with self.subTest(nome), self.assertRaises(pc.ErroProvisionamento):
                pc.ler_firmware_bin(dados)
        disp = "esp-0000000000F1"
        dispositivos.registrar_contato(b, disp, "unitario", "4.0.0-alfa.3")
        # sem .bin enviado: nada a atualizar
        self.assertEqual(self.pedir("/dispositivos", {"acao": "atualizar", "dispositivo": disp})[0], 400)
        self.assertEqual(self.pedir("/coletores/firmware", bruto=b"\x00" * 2048)[0], 400)
        st, r = self.pedir("/coletores/firmware", bruto=firmware_falso())
        self.assertEqual((st, r["firmwareColetor"]["versao"]), (200, "4.0.0-alfa.9"))
        st, binario = self.pedir("/coletores/firmware.bin")
        self.assertEqual((st, binario), (200, firmware_falso()))
        self.assertEqual(self.pedir("/dispositivos")[1]["firmwareColetor"]["sha256"], r["firmwareColetor"]["sha256"])
        # pedido -> vai no proximo envio do aparelho, com o endereco do .bin e o SHA-256
        self.assertEqual(self.pedir("/dispositivos", {"acao": "atualizar", "dispositivo": disp})[0], 200)
        corpo = json.dumps({"v": 2, "dispositivo": disp, "firmware": "4.0.0-alfa.3", "perfil": "unitario",
                            "ciclos": [], "estado": []}).encode()
        ts = int(time.time())
        req = urllib.request.Request(self.base + "/api/v2/coletor", data=corpo, method="POST", headers={
            "Content-Type": "application/json", "X-Ts": str(ts), "X-Assinatura": rp.assinar(rp.chave_do_aparelho(MESTRA, disp), ts, corpo)})
        with urllib.request.urlopen(req, timeout=5) as resp:
            resposta = json.loads(resp.read())
        self.assertEqual(resposta["comando"], "ota")
        self.assertTrue(resposta["ota_url"].endswith("/coletores/firmware.bin"))
        self.assertEqual((resposta["ota_sha256"], resposta["ota_versao"]), (r["firmwareColetor"]["sha256"], "4.0.0-alfa.9"))
        # "atualizar todos" so pede para quem esta em outra versao
        dispositivos.registrar_contato(b, "esp-0000000000F2", "unitario", "4.0.0-alfa.9")
        st, r = self.pedir("/dispositivos", {"acao": "atualizar_todos"})
        nomes = {d["dispositivo"] for d in r["dispositivos"] if d["comandoPendente"] == "ota"}
        self.assertIn(disp, nomes)
        self.assertNotIn("esp-0000000000F2", nomes)
        # o Coletor Coletivo nao atualiza por aqui
        dispositivos.registrar_multi(b, "403FA83CFC3F-01FCB9D1", "enfestadeiras")
        self.assertEqual(self.pedir("/dispositivos", {"acao": "atualizar", "dispositivo": "403FA83CFC3F-01FCB9D1"})[0], 400)


    def test_gravar_firmware_e_substituir_pela_usb(self):
        """2.0.0-alfa.13: placa nova (sem firmware) gravada pela USB com o
        firmware guardado; maquina ocupada = substituicao; Coletor Coletivo
        nunca e gravado."""
        b = servidor.banco
        pasta = servidor._pasta_firmware()
        self.assertEqual(self.pedir("/coletores/firmware", bruto=firmware_falso("4.0.0-alfa.9"))[0], 200)
        for nome in ("bootloader.bin", "partitions.bin", "boot_app0.bin"):
            os.remove(os.path.join(pasta, nome)) if os.path.exists(os.path.join(pasta, nome)) else None
        self.placa["tipo"] = "desconhecida"
        try:
            st, r = self.pedir("/coletores/usb", {"acao": "ler", "porta": "COM99"})
            self.assertEqual((st, r["tipo"], r["aparelho"], r["firmware"]["usb"]), (200, "desconhecida", None, False))
            # sem os auxiliares (so o .bin enviado pelo painel): nao grava
            corpo = {"acao": "preparar", "porta": "COM99", "ssid": "COLETORES", "senha": "senha-da-rede",
                     "servidor": "http://10.20.0.1", "gravar": True, "apagar": True}
            st, r = self.pedir("/coletores/usb", corpo)
            self.assertEqual(st, 400)
            self.assertIn("firmware completo", r["erro"])
            for nome in ("bootloader.bin", "partitions.bin", "boot_app0.bin"):
                with open(os.path.join(pasta, nome), "wb") as arq:
                    arq.write(b"" * 64)
            self.assertTrue(self.pedir("/coletores/usb")[1]["firmware"]["usb"])
            # maquina 7 ocupada por outro coletor: substitui (o antigo vira reserva)
            antigo = "esp-0000000000D7"
            dispositivos.registrar_contato(b, antigo, "unitario", "4.0.0-alfa.9")
            dispositivos.adotar(b, antigo, "tecelagem-usb", 7)
            st, r = self.pedir("/coletores/usb", {**corpo, "setor": "tecelagem-usb", "maquina": 7, "substituir": True})
            self.assertEqual(st, 200, r)
            gravar = self.chamadas[-1]["gravar"]
            self.assertEqual([e for e, _ in gravar], ["0x1000", "0x8000", "0xe000", "0x10000"])
            self.assertTrue(self.chamadas[-1]["apagar"])
            self.assertEqual((r["dispositivo"]["setor"], r["dispositivo"]["maquina"]), ("tecelagem-usb", 7))
            self.assertEqual(b.obter_dispositivo(antigo)["situacao"], "reserva")
            # Coletor Coletivo na USB: recusa apagar
            self.placa["tipo"] = "coletivo"
            st, r = self.pedir("/coletores/usb", corpo)
            self.assertEqual(st, 409)
            self.assertIn("Coletor Coletivo", r["erro"])
        finally:
            self.placa["tipo"] = "individual"
            if (b.obter_dispositivo("esp-0000000000C1") or {}).get("situacao") == "ativo":
                dispositivos.liberar(b, "esp-0000000000C1")  # os outros testes adotam a mesma placa simulada


if __name__ == "__main__":
    unittest.main()
