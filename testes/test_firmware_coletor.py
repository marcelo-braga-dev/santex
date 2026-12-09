"""
2.0.0-alfa.13: firmware do Coletor Individual embutido no app, gravacao pela
USB (esptool simulado) e reconhecimento da placa (porta serial simulada).
Pastas temporarias; nenhum hardware.

    python -m unittest testes.test_firmware_coletor -v
"""

import os
import shutil
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ferramentas"))

import firmware_coletor as fc  # noqa: E402
import provisionar_coletor as pc  # noqa: E402


def firmware_falso(versao):
    corpo = b"\xe9" + b"\x00" * 63 + b"Coletor Individual - firmware \x00" + b"\x00" + versao.encode() + b"\x00"
    return corpo + b"\x5a" * (4096 - len(corpo))


def montar_build(pasta, versao, auxiliares=True, nomes_arduino=True):
    os.makedirs(pasta, exist_ok=True)
    nome = fc.NOMES_ARDUINO[fc.ARQ_APP] if nomes_arduino else fc.ARQ_APP
    with open(os.path.join(pasta, nome), "wb") as arq:
        arq.write(firmware_falso(versao))
    if auxiliares:
        for aux in fc.AUXILIARES:
            with open(os.path.join(pasta, fc.NOMES_ARDUINO[aux] if nomes_arduino else aux), "wb") as arq:
                arq.write(versao.encode() + aux.encode())


class TesteVersoes(unittest.TestCase):
    def test_ordem(self):
        ordem = ["4.0.0-alfa.4", "4.0.0-alfa.6", "4.0.0-alfa.10", "4.0.0-beta.1", "4.0.0-rc.1", "4.0.0", "4.0.1-alfa.1", "4.1.0"]
        self.assertEqual(sorted(ordem, key=fc.chave_versao), ordem)
        self.assertTrue(fc.mais_nova("4.0.0-alfa.6", "4.0.0-alfa.5"))
        self.assertFalse(fc.mais_nova("lixo", "4.0.0-alfa.1"))
        self.assertTrue(fc.mais_nova("4.0.0-alfa.1", None))


class TesteEmbutido(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.emb = os.path.join(self.tmp, "build")
        self.inst = os.path.join(self.tmp, "dados", "firmware_coletor")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_instala_quando_nao_ha_nada(self):
        montar_build(self.emb, "4.0.0-alfa.6")
        meta = fc.instalar_embutido(self.inst, None, embutida=self.emb)
        self.assertEqual((meta["versao"], meta["origem"]), ("4.0.0-alfa.6", "embutido"))
        self.assertEqual(sorted(os.listdir(self.inst)), sorted([fc.ARQ_APP, *fc.AUXILIARES]))
        self.assertEqual([e for e, _ in fc.arquivos_usb(self.inst)], ["0x1000", "0x8000", "0xe000", "0x10000"])
        # de novo, mesma versao: nada muda
        self.assertIsNone(fc.instalar_embutido(self.inst, meta, embutida=self.emb))

    def test_mais_novo_substitui_e_mais_velho_nao(self):
        montar_build(self.emb, "4.0.0-alfa.5")
        meta = fc.instalar_embutido(self.inst, None, embutida=self.emb)
        shutil.rmtree(self.emb)
        montar_build(self.emb, "4.0.0-alfa.6")
        nova = fc.instalar_embutido(self.inst, meta, embutida=self.emb)
        self.assertEqual(nova["versao"], "4.0.0-alfa.6")
        with open(os.path.join(self.inst, fc.ARQ_BOOT), "rb") as arq:
            self.assertTrue(arq.read().startswith(b"4.0.0-alfa.6"))  # auxiliares do mesmo build
        # um .bin mais novo enviado pelo painel continua valendo
        enviado = {"versao": "4.0.0-alfa.9", "sha256": "x" * 64, "origem": "enviado"}
        self.assertIsNone(fc.instalar_embutido(self.inst, enviado, embutida=self.emb))

    def test_nunca_no_meio_da_campanha_mas_completa_auxiliares(self):
        montar_build(self.emb, "4.0.0-alfa.6")
        os.makedirs(self.inst)
        with open(os.path.join(self.inst, fc.ARQ_APP), "wb") as arq:
            arq.write(firmware_falso("4.0.0-alfa.5"))
        meta = {"versao": "4.0.0-alfa.5", "sha256": "y" * 64}
        self.assertIsNone(fc.instalar_embutido(self.inst, meta, campanha_andando=True, embutida=self.emb))
        self.assertTrue(fc.arquivos_usb(self.inst))  # os auxiliares faltavam: copiados
        self.assertEqual(fc.ler_pasta(self.inst)["versao"], "4.0.0-alfa.5")  # o programa nao mudou

    def test_pasta_vazia_ou_arquivo_estranho(self):
        self.assertIsNone(fc.instalar_embutido(self.inst, None, embutida=self.emb))
        os.makedirs(self.emb)
        with open(os.path.join(self.emb, fc.ARQ_APP), "wb") as arq:
            arq.write(b"\xe9" + b"\x00" * 4000)  # nao e o do Coletor Individual
        self.assertIsNone(fc.ler_pasta(self.emb))
        montar_build(self.emb, "4.0.0-alfa.6", auxiliares=False, nomes_arduino=False)
        self.assertFalse(fc.ler_pasta(self.emb)["usb"])


class TesteGravacao(unittest.TestCase):
    def setUp(self):
        self.chamadas = []
        falso = types.ModuleType("esptool")

        def main(argumentos):
            self.chamadas.append(list(argumentos))
            print("Writing at 0x00010000 [=====>    ] 50.0% 100/200 bytes")
            if "falhar" in argumentos[3]:
                raise RuntimeError("Failed to connect to ESP32: No serial data received.")
        falso.main = main
        self.antigo = sys.modules.get("esptool")
        sys.modules["esptool"] = falso
        self.sono = pc.time.sleep
        pc.time.sleep = lambda s: None

    def tearDown(self):
        if self.antigo is None:
            sys.modules.pop("esptool", None)
        else:
            sys.modules["esptool"] = self.antigo
        pc.time.sleep = self.sono

    def test_placa_nova_apaga_e_grava_os_4_arquivos(self):
        arquivos = [("0x1000", "b.bin"), ("0x8000", "p.bin"), ("0xe000", "a0.bin"), ("0x10000", "app.bin")]
        pc._gravar_firmware("COM7", arquivos, apagar=True)
        self.assertEqual(self.chamadas[0][-1], "erase-flash")
        grava = self.chamadas[1]
        self.assertIn("write-flash", grava)
        self.assertEqual(grava[-8:], ["0x1000", "b.bin", "0x8000", "p.bin", "0xe000", "a0.bin", "0x10000", "app.bin"])
        self.assertEqual(grava[:4], ["--chip", "esp32", "--port", "COM7"])

    def test_coletor_antigo_nao_apaga(self):
        pc._gravar_firmware("COM7", [("0x10000", "app.bin")], apagar=False)
        self.assertEqual(len(self.chamadas), 1)
        self.assertNotIn("erase-flash", self.chamadas[0])

    def test_progresso_e_erro_amigavel(self):
        vistos = []
        antigo = pc._progresso
        pc._progresso = lambda etapa, pct: vistos.append((etapa, int(pct)))
        try:
            pc._gravar_firmware("COM7", [("0x10000", "app.bin")])
        finally:
            pc._progresso = antigo
        self.assertIn(("gravando", 50), vistos)
        with self.assertRaises(pc.ErroProvisionamento) as ctx:
            pc._gravar_firmware("falhar", [("0x10000", "app.bin")])
        self.assertIn("BOOT", str(ctx.exception))


class PortaFalsa:
    """Placa simulada: devolve linhas prontas (e responde ao ID/STATUS se for um Coletor Individual)."""

    def __init__(self, linhas_9600=(), individual=False):
        self.linhas = [l.encode() + b"\n" for l in linhas_9600]
        self.individual = individual
        self.enviado = []

    def readline(self):
        return self.linhas.pop(0) if self.linhas else b""

    def write(self, dados):
        self.enviado.append(dados)
        if self.individual and dados.startswith(b"ID"):
            self.linhas.append(b"ID esp-0000000000AB\n")
        if self.individual and dados.startswith(b"STATUS"):
            self.linhas.append(b'STATUS {"dispositivo": "esp-0000000000AB", "firmware": "4.0.0-alfa.5"}\n')

    def reset_input_buffer(self):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TesteReconhecer(unittest.TestCase):
    def rodar(self, porta_9600, porta_115200):
        serial_falso = types.ModuleType("serial")
        serial_falso.SerialException = OSError
        serial_falso.Serial = lambda *a, **k: porta_9600
        antigos = (sys.modules.get("serial"), pc._abrir, pc.time.monotonic)
        sys.modules["serial"] = serial_falso
        pc._abrir = lambda porta: porta_115200
        relogio = [0.0]

        def monotonic():
            relogio[0] += 0.5
            return relogio[0]
        pc.time.monotonic = monotonic
        try:
            return pc.reconhecer_placa("COM7")
        finally:
            if antigos[0] is None:
                sys.modules.pop("serial", None)
            else:
                sys.modules["serial"] = antigos[0]
            pc._abrir, pc.time.monotonic = antigos[1], antigos[2]

    def test_coletor_coletivo_so_e_escutado(self):
        p9600 = PortaFalsa(["Controle de producao - horimetro (controlador, 4 maquinas, RTC + flash + Wi-Fi)"])
        p115 = PortaFalsa(individual=True)
        self.assertEqual(self.rodar(p9600, p115), {"tipo": "coletivo"})
        self.assertEqual((p9600.enviado, p115.enviado), ([], []))  # nenhum comando mandado a ele

    def test_coletor_individual(self):
        r = self.rodar(PortaFalsa(), PortaFalsa(individual=True))
        self.assertEqual((r["tipo"], r["status"]["firmware"]), ("individual", "4.0.0-alfa.5"))

    def test_placa_vazia(self):
        self.assertEqual(self.rodar(PortaFalsa(), PortaFalsa()), {"tipo": "desconhecida"})


if __name__ == "__main__":
    unittest.main()
