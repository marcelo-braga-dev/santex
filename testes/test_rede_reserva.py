"""
2.2.0: rede reserva dos coletores (Coletor Individual 4.1.0 e Coletor
Coletivo 3.5.0). A principal e sempre a preferida; a reserva so entra em
falha real dela e o coletor volta sozinho.

  - o comando "rede" leva a reserva cifrada e assinada (o firmware confere a
    mesma conta: aqui ela e refeita do lado do aparelho);
  - a troca pelo painel so manda reserva a firmware 4.1.0 e recusa reserva
    igual a principal;
  - a gravacao pela USB grava a reserva nos dois tipos de coletor;
  - aviso no painel com o coletor na reserva ha mais de 10 min;
  - os tempos do firmware (os mais curtos pedidos pelo usuario).

Bancos temporarios; nenhuma placa real.
"""

import hashlib
import hmac
import json
import os
import re
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco  # noqa: E402
from test_provisionamento import MESTRA, PortaFalsa  # noqa: E402
from test_dois_firmwares import PortaColetivo  # noqa: E402

import dispositivos  # noqa: E402
import monitor_wifi  # noqa: E402
import provisionar_coletor as pc  # noqa: E402
import receptor_push as rp  # noqa: E402
import setores  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAVE = "ab" * 32
A = "esp-24A1B2C3D4E1"


def decifrar(chave, ts, cifrada_hex, rotulo):
    """O que o firmware faz (decifrarSenha)."""
    cifrada = bytes.fromhex(cifrada_hex)
    fluxo = b""
    bloco = 0
    while len(fluxo) < len(cifrada):
        fluxo += hmac.new(chave.encode(), f"{ts}.{rotulo}|{bloco}".encode(), hashlib.sha256).digest()
        bloco += 1
    return bytes(a ^ b for a, b in zip(cifrada, fluxo)).decode()


class TesteComando(unittest.TestCase):
    def test_reserva_cifrada_e_assinada_junto(self):
        c = rp.montar_troca_rede(CHAVE, "PRINCIPAL", "senha-principal", ts=1795700000, reserva=("RESERVA", "senha-reserva-2"))
        assinado = f"rede|{c['rede_ssid']}|{c['rede_senha']}|{c['rede2_ssid']}|{c['rede2_senha']}"
        self.assertEqual(c["rede_assinatura"], rp.assinar(CHAVE, "1795700000", assinado.encode()))
        self.assertEqual(bytes.fromhex(c["rede2_ssid"]).decode(), "RESERVA")
        self.assertEqual(decifrar(CHAVE, "1795700000", c["rede2_senha"], "senha2"), "senha-reserva-2")
        self.assertEqual(decifrar(CHAVE, "1795700000", c["rede_senha"], "senha"), "senha-principal")
        self.assertNotIn("senha-reserva-2", json.dumps(c))

    def test_sem_reserva_igual_ao_firmware_4_0(self):
        c = rp.montar_troca_rede(CHAVE, "PRINCIPAL", "senha-principal", ts=1795700000)
        self.assertNotIn("rede2_ssid", c)
        self.assertEqual(c["rede_assinatura"], rp.assinar(CHAVE, "1795700000", f"rede|{c['rede_ssid']}|{c['rede_senha']}".encode()))

    def test_apagar_a_reserva(self):
        c = rp.montar_troca_rede(CHAVE, "PRINCIPAL", "senha-principal", ts=1795700000, reserva=("", ""))
        self.assertEqual((c["rede2_ssid"], c["rede2_senha"]), ("", ""))
        self.assertEqual(c["rede_assinatura"], rp.assinar(CHAVE, "1795700000", f"rede|{c['rede_ssid']}|{c['rede_senha']}||".encode()))


class TesteTrocaPeloPainel(unittest.TestCase):
    def setUp(self):
        self.b = novo_banco()
        setores.criar(self.b, {"nome": "Jacquard", "tipoColeta": "unitario"})
        dispositivos._trocas_rede.clear()

    def coletor(self, firmware):
        dispositivos.registrar_contato(self.b, A, "unitario", firmware, "192.168.15.10", {})

    def test_reserva_so_com_firmware_4_1(self):
        self.coletor("4.0.0")
        with self.assertRaises(dispositivos.ErroDispositivo) as e:
            dispositivos.pedir_troca_rede(self.b, A, "PRINCIPAL", "senha-principal", reserva=("RESERVA", "senha-reserva"))
        self.assertIn("4.1.0", str(e.exception))
        dispositivos.pedir_troca_rede(self.b, A, "PRINCIPAL", "senha-principal")  # sem reserva: como antes

    def test_reserva_vai_no_comando(self):
        self.coletor("4.1.0")
        dispositivos.pedir_troca_rede(self.b, A, "PRINCIPAL", "senha-principal", reserva=("RESERVA", "senha-reserva"))
        comando, extra = dispositivos.retirar_comando(A, com_dados=True)
        self.assertEqual((comando, extra["reserva"]), ("rede", ("RESERVA", "senha-reserva")))
        self.assertEqual(dispositivos.troca_rede(A)["reserva"], "RESERVA")
        self.assertNotIn("senha", json.dumps(dispositivos.troca_rede(A)))

    def test_reserva_igual_a_principal_recusada(self):
        self.coletor("4.1.0")
        with self.assertRaises(dispositivos.ErroDispositivo):
            dispositivos.pedir_troca_rede(self.b, A, "PRINCIPAL", "senha-principal", reserva=("PRINCIPAL", "senha-principal"))

    def test_resultado_ok_com_o_coletor_na_reserva(self):
        self.coletor("4.1.0")
        dispositivos.pedir_troca_rede(self.b, A, "PRINCIPAL", "senha-principal", reserva=("RESERVA", ""))
        dispositivos.retirar_comando(A)
        dispositivos.atualizar_troca_rede(A, {"rede": "RESERVA", "rede_principal": "PRINCIPAL", "rede_troca": "ok"})
        self.assertEqual(dispositivos.troca_rede(A)["estado"], "ok")


class PortaComReserva(PortaFalsa):
    """O firmware 4.1.0: SSID2/SENHA2 e "ssid2" no STATUS."""

    def write(self, dados):
        for linha in dados.decode().splitlines():
            nome, _, valor = linha.strip().partition(" ")
            if nome.upper() in ("SSID2", "SENHA2"):
                self.recebidos.append(linha)
                self.nvs[nome.lower()] = valor
                self.saida.append(f"OK {nome.upper()}")
                continue
            if nome.upper() == "STATUS":
                self.recebidos.append(linha)
                st = {"dispositivo": "esp-24A1B2C3D4E5", "firmware": "4.1.0", "provisionado": True,
                      "ssid": self.nvs.get("ssid", ""), "ssid2": self.nvs.get("ssid2", ""), "servidor": self.nvs.get("servidor", "")}
                self.saida.append("STATUS " + json.dumps(st))
                continue
            super().write(linha.encode())


class TesteUsb(unittest.TestCase):
    def provisionar(self, porta, **kw):
        args = {"mestra": MESTRA, "ssid": "PRINCIPAL", "senha": "senha-principal", "servidor": "http://10.20.0.1", "hora": 1795700000}
        args.update(kw)
        return pc.provisionar(pc.Aparelho(porta, log=lambda *_: None), **args)

    def test_individual_grava_a_reserva(self):
        porta = PortaComReserva()
        st = self.provisionar(porta, ssid2="RESERVA", senha2="senha-reserva")
        self.assertEqual((porta.nvs["ssid2"], porta.nvs["senha2"], st["ssid2"]), ("RESERVA", "senha-reserva", "RESERVA"))

    def test_individual_sem_reserva_apaga_a_antiga(self):
        porta = PortaComReserva()
        porta.nvs["ssid2"] = "ANTIGA"
        self.provisionar(porta)
        self.assertEqual(porta.nvs["ssid2"], "")

    def test_individual_4_0_com_reserva_pede_o_firmware(self):
        with self.assertRaises(pc.ErroProvisionamento) as e:
            self.provisionar(PortaFalsa(), ssid2="RESERVA", senha2="senha-reserva")
        self.assertIn("4.1.0", str(e.exception))

    def test_reserva_igual_a_principal(self):
        with self.assertRaises(pc.ErroProvisionamento):
            self.provisionar(PortaComReserva(), ssid2="PRINCIPAL")

    def coletivo(self, porta, **kw):
        serial_falso = types.ModuleType("serial")
        serial_falso.SerialException = OSError
        serial_falso.Serial = lambda *a, **k: porta
        relogio = [0.0]

        def monotonic():
            relogio[0] += 0.5
            return relogio[0]
        with mock.patch.dict(sys.modules, {"serial": serial_falso}), mock.patch.object(pc, "_esperar_porta_estavel", lambda p: None), \
                mock.patch.object(pc.time, "monotonic", monotonic), mock.patch.object(pc.time, "sleep", lambda s: None):
            return pc.preparar_coletivo_pela_usb("COM9", "PRINCIPAL", "senha-principal", **kw)

    def test_coletivo_3_5_com_reserva(self):
        porta = PortaColetivo(firmware="3.5.0")
        st = self.coletivo(porta, ssid2="RESERVA", senha2="senha-reserva")
        wifi = [c for c in porta.enviado if c.startswith(b"WIFI ")][0].decode().split()
        self.assertEqual(len(wifi), 5)
        self.assertEqual((bytes.fromhex(wifi[3]).decode(), bytes.fromhex(wifi[4]).decode()), ("RESERVA", "senha-reserva"))
        self.assertEqual(st["rede_reserva"], "RESERVA")

    def test_coletivo_3_5_sem_reserva_apaga(self):
        porta = PortaColetivo(firmware="3.5.0")
        self.coletivo(porta)
        wifi = [c for c in porta.enviado if c.startswith(b"WIFI ")][0].decode().split()
        self.assertEqual(wifi[3:], ["-", "-"])

    def test_coletivo_3_4_com_reserva_pede_o_firmware(self):
        with self.assertRaises(pc.ErroProvisionamento) as e:
            self.coletivo(PortaColetivo(firmware="3.4.0"), ssid2="RESERVA", senha2="senha-reserva")
        self.assertIn("3.5.0", str(e.exception))

    def test_coletivo_3_4_sem_reserva_como_antes(self):
        porta = PortaColetivo(firmware="3.4.0")
        self.coletivo(porta)
        self.assertEqual(len([c for c in porta.enviado if c.startswith(b"WIFI ")][0].split()), 3)


class TesteAvisoELeitura(unittest.TestCase):
    def test_aviso_depois_de_10_min_na_reserva(self):
        b = novo_banco()
        setores.criar(b, {"nome": "Jacquard", "tipoColeta": "unitario"})
        saude = {"rede": "RESERVA", "rede_principal": "PRINCIPAL", "rede_reserva": "RESERVA", "na_reserva": True,
                 "reserva_s": 9 * 60, "reserva_motivo": "sem_rede"}
        dispositivos.registrar_contato(b, A, "unitario", "4.1.0", "192.168.15.10", saude)
        dispositivos.adotar(b, A, "jacquard", 1)
        self.assertFalse([a for a in dispositivos.alertas(b) if a["tipo"] == "reserva"])
        dispositivos.registrar_contato(b, A, "unitario", "4.1.0", "192.168.15.10", {**saude, "reserva_s": 11 * 60})
        aviso = [a for a in dispositivos.alertas(b) if a["tipo"] == "reserva"]
        self.assertEqual(len(aviso), 1)
        self.assertIn("PRINCIPAL", aviso[0]["texto"])

    def test_coletivo_informa_a_reserva(self):
        s = monitor_wifi.saude_do_info({"rede_empresa": "RESERVA", "rede_principal": "PRINCIPAL", "rede_reserva": "RESERVA",
                                        "na_reserva": True, "reserva_s": 120, "reserva_motivo": "sem_rota", "trocas_rede": 3})
        self.assertEqual((s["rede"], s["rede_principal"], s["na_reserva"], s["reserva_s"], s["trocas_rede"]),
                         ("RESERVA", "PRINCIPAL", True, 120, 3))


class TestePainel(unittest.TestCase):
    """2.2.1: Rede reserva sem mexer na principal (por coletor e em todos)."""

    def test_acoes_no_painel(self):
        with open(os.path.join(RAIZ, "painel", "js", "dispositivos.js"), encoding="utf-8") as f:
            js = f.read()
        for trecho in ('botao("reserva"', '"confirmar-reserva"', '"rw-reserva-todos"', "function aptoReserva",
                       'ssid: principalDe(d), senha: "", reserva: r.ssid'):
            self.assertIn(trecho, js)

    def test_mesma_principal_so_muda_a_reserva(self):
        b = novo_banco()
        dispositivos._trocas_rede.clear()
        dispositivos.registrar_contato(b, A, "unitario", "4.1.0", "192.168.15.10", {"rede": "PRINCIPAL"})
        dispositivos.pedir_troca_rede(b, A, "PRINCIPAL", "senha-principal", reserva=("RESERVA", "senha-reserva"))
        _, extra = dispositivos.retirar_comando(A, com_dados=True)
        c = rp.montar_troca_rede(CHAVE, extra["ssid"], extra["senha"], ts=1795700000, reserva=extra["reserva"])
        self.assertEqual(bytes.fromhex(c["rede_ssid"]).decode(), "PRINCIPAL")  # a mesma: o firmware so grava a reserva
        self.assertEqual(bytes.fromhex(c["rede2_ssid"]).decode(), "RESERVA")


class TesteFirmwares(unittest.TestCase):
    """Os tempos combinados com o usuario (intervalos curtos) nos dois firmwares."""

    TEMPOS = {"RESERVA_SEM_REDE_MS": 60000, "RESERVA_SEM_ROTA_MS": 120000, "RESERVA_VARRER_MS": 60000,
              "VOLTA_TESTE_MS": 60000, "VOLTA_RECUO_MIN_MS": 300000, "VOLTA_RECUO_MAX_MS": 1200000}

    def conferir(self, caminho, versao):
        with open(os.path.join(RAIZ, *caminho.split("/")), encoding="utf-8") as f:
            ino = f.read()
        self.assertIn(f'FIRMWARE_VERSAO = "{versao}"', ino)
        for nome, ms in self.TEMPOS.items():
            achou = re.search(rf"{nome} = ([^;]+);", ino)
            self.assertTrue(achou, nome)
            self.assertEqual(eval(achou.group(1).replace("UL", "")), ms, nome)  # noqa: S307 - so numeros do .ino
        self.assertIn("RESERVA_VISTAS = 3", ino)

    def test_individual(self):
        self.conferir("firmware/coletor_individual/coletor_individual.ino", "4.1.0")

    def test_coletivo(self):
        self.conferir("firmware/coletor_coletivo/coletor_coletivo.ino", "3.5.0")


if __name__ == "__main__":
    unittest.main()
