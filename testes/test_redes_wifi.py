"""2.0.0-alfa.25: cadastro das redes Wi-Fi dos coletores (so neste computador)."""

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco, servidor  # noqa: E402

import redes_wifi  # noqa: E402
from redes_wifi import ErroRede  # noqa: E402


class TesteCadastro(unittest.TestCase):
    def test_salvar_editar_remover_sem_expor_senha(self):
        b = novo_banco()
        self.assertEqual(redes_wifi.publica(b), [])
        rid = redes_wifi.salvar(b, "Repetidor", "senha-forte-1")
        redes_wifi.salvar(b, "Aberta", "")
        lista = redes_wifi.publica(b)
        self.assertEqual([r["ssid"] for r in lista], ["Aberta", "Repetidor"])
        self.assertNotIn("senha-forte-1", json.dumps(lista))
        self.assertEqual([r["temSenha"] for r in lista], [False, True])
        self.assertEqual(redes_wifi.senha_de(b, "Repetidor"), "senha-forte-1")
        self.assertIsNone(redes_wifi.senha_de(b, "Outra"))
        # editar sem senha mantem a guardada; com senha troca
        redes_wifi.salvar(b, "Repetidor 2", "", rid)
        self.assertEqual(redes_wifi.senha_de(b, "Repetidor 2"), "senha-forte-1")
        redes_wifi.salvar(b, "Repetidor 2", "outra-senha", rid)
        self.assertEqual(redes_wifi.senha_de(b, "Repetidor 2"), "outra-senha")
        redes_wifi.remover(b, rid)
        self.assertEqual([r["ssid"] for r in redes_wifi.publica(b)], ["Aberta"])
        with self.assertRaises(ErroRede):
            redes_wifi.remover(b, rid)

    def test_validacao_e_repetida(self):
        b = novo_banco()
        redes_wifi.salvar(b, "Fabrica", "12345678")
        for ssid, senha in (("", "12345678"), ("x" * 33, ""), ("Curta", "1234567"), ("Longa", "x" * 64)):
            with self.assertRaises(ErroRede):
                redes_wifi.salvar(b, ssid, senha)
        with self.assertRaises(ErroRede):
            redes_wifi.salvar(b, "Fabrica", "87654321")

    def test_migra_a_rede_guardada_antes_e_conta_uso(self):
        b = novo_banco()
        b.salvar_segredo(redes_wifi.LEGADO, json.dumps({"ssid": "Antiga", "senha": "senha-antiga"}))
        aparelhos = [{"saude": {"rede": "Antiga"}, "situacao": "ativo"},
                     {"saude": {"rede": "Antiga"}, "situacao": "arquivado"},
                     {"saude": {"rede": "Outra"}, "situacao": "ativo"}, {"saude": None}]
        lista = redes_wifi.publica(b, aparelhos)
        self.assertEqual([(r["ssid"], r["emUso"]) for r in lista], [("Antiga", 1)])
        self.assertEqual(redes_wifi.senha_de(b, "Antiga"), "senha-antiga")
        # removida a ultima, a antiga nao volta pela migracao
        redes_wifi.remover(b, lista[0]["id"])
        self.assertEqual(redes_wifi.publica(b), [])

    def test_lembrar_ao_gravar(self):
        b = novo_banco()
        redes_wifi.lembrar(b, "Repetidor", "senha-1234")
        redes_wifi.lembrar(b, "Repetidor", "senha-nova")
        self.assertEqual(len(redes_wifi.publica(b)), 1)
        self.assertEqual(redes_wifi.senha_de(b, "Repetidor"), "senha-nova")


class TesteRotaRedes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = servidor._ServidorExclusivo(("::1", 0), servidor.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://[::1]:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def pedir(self, caminho, corpo=None):
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(self.base + caminho, data=dados, method="POST" if dados else "GET",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_cadastro_pela_rota_nunca_devolve_a_senha(self):
        st, txt = self.pedir("/redes-wifi", {"acao": "salvar", "ssid": "Rota Teste", "senha": "segredo-da-rota"})
        self.assertEqual(st, 200)
        self.assertNotIn("segredo-da-rota", txt)
        rede = next(r for r in json.loads(txt)["redes"] if r["ssid"] == "Rota Teste")
        self.assertTrue(rede["temSenha"])
        st, txt = self.pedir("/redes-wifi")
        self.assertEqual(st, 200)
        self.assertNotIn("segredo-da-rota", txt)
        self.assertNotIn("segredo-da-rota", self.pedir("/coletores/usb")[1])
        # a senha guardada e usada quando o formulario manda so o nome
        self.assertEqual(servidor._senha_da_rede("Rota Teste", ""), "segredo-da-rota")
        self.assertEqual(servidor._senha_da_rede("Rota Teste", "digitada-123"), "digitada-123")
        st, txt = self.pedir("/redes-wifi", {"acao": "salvar", "ssid": "Curta", "senha": "123"})
        self.assertEqual(st, 400)
        st, _ = self.pedir("/redes-wifi", {"acao": "remover", "id": rede["id"]})
        self.assertEqual(st, 200)


if __name__ == "__main__":
    unittest.main()
