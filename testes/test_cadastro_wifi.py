"""
2.0.0-alfa.8: Coletor Individual cadastrado sem USB.
  - pelo celular: a placa cria a propria chave e pede cadastro
    (/api/v2/coletor/cadastro); aparece "aguardando aprovacao"; adotar aprova
    e a chave dela passa a valer;
  - pelo painel: a leitura do netsh (redes COLETOR-xxxxxx e a conexao atual).
Pasta temporaria (preparacao do test_backend); nenhum Wi-Fi e trocado.

    python -m unittest discover -s testes -v
"""

import json
import os
import secrets
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import servidor  # noqa: E402

import dispositivos  # noqa: E402
import receptor_push as rp  # noqa: E402
import setores  # noqa: E402
import wifi_windows as ww  # noqa: E402

MESTRA = "mestra-de-teste-0123456789abcdef"

INTERFACES_PT = """
Há 1 interface no sistema:

    Nome                   : Wi-Fi
    Descrição            : Qualcomm Atheros AR9285
    GUID                   : 1234
    Endereço físico       : aa:bb:cc:dd:ee:ff
    Estado                 : conectado
    SSID                   : REDE-FABRICA-01
    BSSID                  : 02:00:00:aa:bb:01
    Tipo de rede           : Infraestrutura
    Perfil                 : REDE-FABRICA-01
"""
INTERFACES_EN = """
    Name                   : Wi-Fi 2
    State                  : disconnected
"""
REDES_PT = """
SSID 1 : REDE-FABRICA-01
    Tipo de rede            : Infraestrutura
    Autenticação            : WPA2-Personal
    BSSID 1                 : 02:00:00:aa:bb:01
         Sinal             : 96%
SSID 2 : COLETOR-C4C01C
    Autenticação            : WPA2-Personal
    BSSID 1                 : 30:76:f5:c4:c0:1d
         Sinal             : 60%
    BSSID 2                 : 30:76:f5:c4:c0:1e
         Sinal             : 72%
SSID 3 : COLETOR-XYZ
         Sinal             : 50%
SSID 4 :
         Sinal             : 10%
"""


class TesteLeituraNetsh(unittest.TestCase):
    def test_interfaces(self):
        i = ww.interpretar_interfaces(INTERFACES_PT + INTERFACES_EN)
        self.assertEqual(i[0], {"interface": "Wi-Fi", "estado": "conectado", "conectado": True,
                                "ssid": "REDE-FABRICA-01", "perfil": "REDE-FABRICA-01"})
        self.assertEqual((i[1]["interface"], i[1]["conectado"]), ("Wi-Fi 2", False))

    def test_redes_e_coletores(self):
        redes = ww.interpretar_redes(REDES_PT)
        self.assertIn({"ssid": "COLETOR-C4C01C", "sinal": 72}, redes)  # o maior sinal entre os BSSIDs
        self.assertNotIn("", [r["ssid"] for r in redes])
        antigo = ww._netsh
        ww._netsh = lambda *a, **k: (REDES_PT, 0)
        try:
            coletores = ww.listar_coletores()
        finally:
            ww._netsh = antigo
        self.assertEqual(coletores, [{"ssid": "COLETOR-C4C01C", "sinal": 72, "etiqueta": "CI-C4C01C"}])  # o XYZ nao e de coletor
        self.assertEqual(ww.senha_padrao("COLETOR-c4c01c"), "coletor-C4C01C")  # igual ao firmware
        xml = ww._perfil_xml("COLETOR-C4C01C", 'a<b"&c')
        self.assertIn("<keyMaterial>a&lt;b&quot;&amp;c</keyMaterial>", xml)


class TesteCadastroPeloCelular(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["COLETOR_CHAVE_MESTRA"] = MESTRA
        cls.srv = servidor._ServidorExclusivo(("::1", 0), servidor.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://[::1]:{cls.srv.server_address[1]}"
        if not servidor.banco.obter_setor("estamparia"):
            setores.criar(servidor.banco, {"nome": "Estamparia", "tipoColeta": "unitario"})

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        os.environ.pop("COLETOR_CHAVE_MESTRA", None)

    def post(self, caminho, corpo, cab=None):
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode()
        req = urllib.request.Request(self.base + caminho, data=dados, method="POST",
                                     headers={"Content-Type": "application/json", **(cab or {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def envio_assinado(self, disp, chave):
        corpo = json.dumps({"v": 2, "dispositivo": disp, "perfil": "unitario", "ciclos": [], "estado": []}).encode()
        ts = int(time.time())
        return self.post("/api/v2/coletor", corpo, {"X-Ts": str(ts), "X-Assinatura": rp.assinar(chave, ts, corpo)})

    def test_pedido_aprovacao_e_chave_propria(self):
        b = servidor.banco
        disp, chave = "esp-0000000000E1", secrets.token_hex(32)
        st, r = self.post("/api/v2/coletor/cadastro", {"v": 2, "dispositivo": disp, "firmware": "4.0.0-alfa.4", "chave": chave})
        self.assertEqual((st, r["aprovado"]), (200, False))
        self.assertGreater(r["hora"], 1700000000)  # a placa acerta o relogio ja no cadastro
        d = next(x for x in dispositivos.lista_para_painel(b) if x["dispositivo"] == disp)
        self.assertEqual((d["situacao"], d["aguardandoAprovacao"]), ("novo", True))
        self.assertNotIn(chave, json.dumps(dispositivos.lista_para_painel(b)))  # a chave nunca vai para o painel
        # antes de aprovar, a chave dela nao autentica
        self.assertEqual(self.envio_assinado(disp, chave)[0], 401)
        # adotar = aprovar
        dispositivos.adotar(b, disp, "estamparia", 2)
        self.assertFalse(next(x for x in dispositivos.lista_para_painel(b) if x["dispositivo"] == disp)["aguardandoAprovacao"])
        st, r = self.post("/api/v2/coletor/cadastro", {"v": 2, "dispositivo": disp, "chave": chave})
        self.assertTrue(r["aprovado"])
        st, r = self.envio_assinado(disp, chave)
        self.assertEqual((st, r["adotado"]), (200, True))
        # a derivada da mestra continua valendo (placa regravada pela USB nunca
        # fica trancada; so quem tem a mestra a calcula) - e outra chave, nao
        self.assertEqual(self.envio_assinado(disp, rp.chave_do_aparelho(MESTRA, disp))[0], 200)
        self.assertEqual(self.envio_assinado(disp, secrets.token_hex(32))[0], 401)
        # placa regravada pede chave nova: fica pendente; "aprovar" aceita sem tirar da maquina
        nova = secrets.token_hex(32)
        self.assertFalse(self.post("/api/v2/coletor/cadastro", {"v": 2, "dispositivo": disp, "chave": nova})[1]["aprovado"])
        self.assertEqual(self.envio_assinado(disp, chave)[0], 200)  # a antiga continua ate aprovar
        d = dispositivos.executar(b, "aprovar", {"dispositivo": disp})
        self.assertEqual((d["situacao"], d["maquina"]), ("ativo", 2))
        self.assertEqual(self.envio_assinado(disp, nova)[0], 200)
        with self.assertRaises(dispositivos.ErroDispositivo):
            dispositivos.executar(b, "aprovar", {"dispositivo": disp})  # nada pendente

    def test_pedidos_invalidos_e_bloqueado(self):
        b = servidor.banco
        for corpo in (b"{x", {"v": 1, "dispositivo": "esp-0000000000E2", "chave": "a" * 64},
                      {"v": 2, "dispositivo": "AA-1", "chave": "a" * 64}, {"v": 2, "dispositivo": "esp-0000000000E2", "chave": "curta"}):
            with self.subTest(corpo=corpo):
                self.assertEqual(self.post("/api/v2/coletor/cadastro", corpo)[0], 400)
        servidor.limite_coletor._falhas.clear()
        dispositivos.registrar_contato(b, "esp-0000000000E3", "unitario")
        dispositivos.bloquear(b, "esp-0000000000E3")
        self.assertEqual(self.post("/api/v2/coletor/cadastro", {"v": 2, "dispositivo": "esp-0000000000E3", "chave": "b" * 64})[0], 403)

    def test_preparo_pelo_painel_apaga_a_chave_propria(self):
        """Uma placa que pediu cadastro pelo celular e depois foi preparada
        pelo painel (USB/Wi-Fi) volta a usar a chave derivada da mestra."""
        b = servidor.banco
        disp = "esp-0000000000E4"
        self.post("/api/v2/coletor/cadastro", {"v": 2, "dispositivo": disp, "chave": "c" * 64})
        self.assertIsNotNone(b.chaves_do_aparelho(disp))
        b.esquecer_chave(disp)
        self.assertIsNone(b.chaves_do_aparelho(disp))
        dispositivos.registrar_contato(b, disp, "unitario")
        self.assertEqual(self.envio_assinado(disp, rp.chave_do_aparelho(MESTRA, disp))[0], 200)


if __name__ == "__main__":
    unittest.main()
