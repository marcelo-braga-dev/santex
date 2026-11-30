"""
Testes do provisionamento do Coletor Individual (ferramentas/
provisionar_coletor.py) contra um APARELHO FALSO que imita os comandos da
Serial do firmware 4.0 (firmware/coletor_individual). Nenhum hardware.

    python -m unittest discover -s testes -v
"""

import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import TMP  # noqa: E402,F401 - prepara a pasta temporaria e o sys.path

import provisionar_coletor as pc  # noqa: E402
import receptor_push as rp  # noqa: E402

MESTRA = "mestra-de-teste-0123456789abcdef"
ID = "esp-24A1B2C3D4E5"


class PortaFalsa:
    """O lado do firmware: responde como tratarComando() do .ino."""

    def __init__(self, recusar=None, sem_resposta=False):
        self.nvs = {"servidor": "http://10.20.0.1"}
        self.saida = []
        self.recusar = recusar or set()
        self.sem_resposta = sem_resposta
        self.recebidos = []

    def write(self, dados):
        for linha in dados.decode().splitlines():
            self.recebidos.append(linha)
            if self.sem_resposta:
                continue
            nome, _, valor = linha.strip().partition(" ")
            nome = nome.upper()
            if nome in self.recusar:
                self.saida.append(f"ERRO {nome}")
            elif nome == "ID":
                self.saida.append(f"ID {ID}")
            elif nome in ("SSID", "SENHA", "SERVIDOR", "CHAVE", "APSENHA"):
                self.nvs[nome.lower()] = valor
                self.saida.append(f"OK {nome}")
            elif nome == "HORA":
                self.nvs["hora"] = int(valor)
                self.saida.append("OK HORA")
            elif nome == "REINICIAR":
                self.saida.append("OK REINICIAR")
            elif nome == "STATUS":
                st = {"dispositivo": ID, "etiqueta": "CI-C3D4E5", "firmware": "4.0.0-alfa.1",
                      "provisionado": len(self.nvs.get("chave", "")) == 64 and bool(self.nvs.get("ssid")),
                      "ssid": self.nvs.get("ssid", ""), "servidor": self.nvs.get("servidor", "")}
                self.saida.append("STATUS " + json.dumps(st))
            else:
                self.saida.append("ERRO comando desconhecido")

    def readline(self):
        return (self.saida.pop(0) + "\r\n").encode() if self.saida else b""

    def reset_input_buffer(self):
        self.saida.clear()


class TesteProvisionamento(unittest.TestCase):
    def provisionar(self, porta, **kw):
        args = {"mestra": MESTRA, "ssid": "PRODUCAO-COLETORES", "senha": "senha-da-rede", "servidor": "http://10.20.0.1/",
                "ap_senha": "socorro123", "hora": 1795700000}
        args.update(kw)
        return pc.provisionar(pc.Aparelho(porta, log=lambda *_: None), **args)

    def test_grava_tudo_e_a_chave_e_a_que_o_servidor_aceita(self):
        porta = PortaFalsa()
        st = self.provisionar(porta)
        self.assertTrue(st["provisionado"])
        self.assertEqual((porta.nvs["ssid"], porta.nvs["senha"], porta.nvs["servidor"], porta.nvs["apsenha"], porta.nvs["hora"]),
                         ("PRODUCAO-COLETORES", "senha-da-rede", "http://10.20.0.1", "socorro123", 1795700000))
        self.assertEqual(porta.recebidos[-1], "REINICIAR")
        # um pedido assinado com a chave GRAVADA no aparelho passa na autenticacao do servidor
        chave = porta.nvs["chave"]
        self.assertEqual(len(chave), 64)
        corpo = json.dumps({"v": 2, "dispositivo": ID, "perfil": "unitario", "ciclos": [], "estado": []}).encode()
        ts = int(time.time())
        dados, disp = rp.autenticar({"X-Ts": str(ts), "X-Assinatura": rp.assinar(chave, ts, corpo)}, corpo, MESTRA)
        self.assertEqual(disp, ID)
        # a mestra nunca vai para o aparelho
        self.assertFalse(any(MESTRA in linha for linha in porta.recebidos))

    def test_erros(self):
        casos = [
            ("sem mestra", PortaFalsa(), {"mestra": ""}),
            ("servidor https", PortaFalsa(), {"servidor": "https://10.20.0.1"}),
            ("ssid vazio", PortaFalsa(), {"ssid": ""}),
            ("senha curta", PortaFalsa(), {"senha": "123"}),
            ("aparelho recusa a chave", PortaFalsa(recusar={"CHAVE"}), {}),
            ("aparelho mudo", PortaFalsa(sem_resposta=True), {}),
        ]
        antes = pc.Aparelho.identificar.__defaults__
        pc.Aparelho.identificar.__defaults__ = (2,)  # o aparelho mudo nao demora 15 s
        try:
            for nome, porta, kw in casos:
                with self.subTest(nome), self.assertRaises(pc.ErroProvisionamento):
                    self.provisionar(porta, **kw)
        finally:
            pc.Aparelho.identificar.__defaults__ = antes

    def test_rede_aberta_e_registro_sem_segredos(self):
        porta = PortaFalsa()
        st = self.provisionar(porta, senha="", reiniciar=False)
        self.assertEqual(porta.nvs["senha"], "")
        self.assertNotIn("REINICIAR", porta.recebidos)
        caminho = os.path.join(tempfile.mkdtemp(dir=TMP), "reg.csv")
        pc.registrar(st, "PRODUCAO-COLETORES", "http://10.20.0.1", caminho)
        pc.registrar(st, "PRODUCAO-COLETORES", "http://10.20.0.1", caminho)
        with open(caminho, encoding="utf-8") as arquivo:
            texto = arquivo.read()
        self.assertEqual(texto.count("CI-C3D4E5"), 2)
        self.assertNotIn(porta.nvs["chave"], texto)
        self.assertTrue(texto.startswith("provisionado_em,etiqueta,dispositivo"))


if __name__ == "__main__":
    unittest.main()
