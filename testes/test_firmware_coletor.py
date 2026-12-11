"""
2.0.0-alfa.13: firmware do Coletor Individual embutido no app, gravacao pela
USB (esptool simulado) e reconhecimento da placa (porta serial simulada).
Pastas temporarias; nenhum hardware.

    python -m unittest testes.test_firmware_coletor -v
"""

import json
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

    def __init__(self, linhas_9600=(), individual=False, partida=b"", coletivo_status=None):
        self.linhas = [l.encode() + b"\n" for l in linhas_9600]
        self.partida = partida  # o que a placa escreve ao reiniciar (abrir a porta a 115200)
        self.individual = individual
        self.coletivo_status = coletivo_status  # 2.1.0: Coletivo 3.4.0 responde ao STATUS
        self.enviado = []

    def flush(self):
        pass

    def readline(self):
        return self.linhas.pop(0) if self.linhas else b""

    def write(self, dados):
        self.enviado.append(dados)
        if self.individual and dados.startswith(b"ID"):
            self.linhas.append(b"ID esp-0000000000AB\n")
        if self.individual and dados.startswith(b"STATUS"):
            self.linhas.append(b'STATUS {"dispositivo": "esp-0000000000AB", "firmware": "4.0.0-alfa.5"}\n')
        if self.coletivo_status and dados.startswith(b"STATUS"):
            self.linhas.append(b"# STATUS " + json.dumps(self.coletivo_status).encode() + b"\n")

    def reset_input_buffer(self):
        pass

    def open(self):
        pass

    def __setattr__(self, nome, valor):
        if nome == "rts":  # 2.0.0-alfa.19: guarda o pulso de reinicio (RTS -> EN)
            self.__dict__.setdefault("pulsos_rts", []).append(valor)
        object.__setattr__(self, nome, valor)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TesteReconhecer(unittest.TestCase):
    def test_abrir_reinicia_a_placa(self):
        """2.0.0-alfa.19: placa que nao reinicia ao abrir a porta (firmware calado) nao pode parecer muda."""
        porta = PortaFalsa()
        serial_falso = types.ModuleType("serial")
        serial_falso.SerialException = OSError
        serial_falso.Serial = lambda *a, **k: porta
        antigo = sys.modules.get("serial")
        sys.modules["serial"] = serial_falso
        try:
            pc._abrir_reiniciando("COM7", 115200, 0.5)
        finally:
            if antigo is None:
                sys.modules.pop("serial", None)
            else:
                sys.modules["serial"] = antigo
        self.assertFalse(porta.dtr)  # IO0 alto: partida normal, nunca modo de gravacao
        self.assertEqual(porta.pulsos_rts, [False, True, False])

    def rodar(self, porta_9600, porta_115200):
        serial_falso = types.ModuleType("serial")
        serial_falso.SerialException = OSError
        serial_falso.Serial = lambda *a, **k: porta_9600
        antigos = (sys.modules.get("serial"), pc._abrir, pc.time.monotonic)
        sys.modules["serial"] = serial_falso
        def abrir(porta, recebido=None):
            if recebido is not None:
                recebido.append(porta_115200.partida)
            return porta_115200
        pc._abrir = abrir
        pausa, pc.PAUSA_MUDA_S = pc.PAUSA_MUDA_S, 0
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
            pc.PAUSA_MUDA_S = pausa

    def test_coletor_coletivo_so_recebe_comandos_seguros(self):
        # 2.1.0: o Coletivo antigo (3.3.0) nao responde ao STATUS - so STATUS e S
        # (diagnostico) sao mandados; nunca X (apaga ciclos) nem W (Wi-Fi de fabrica)
        p9600 = PortaFalsa(["Controle de producao - horimetro (controlador, 4 maquinas, RTC + flash + Wi-Fi)"])
        p115 = PortaFalsa(individual=True)
        self.assertEqual(self.rodar(p9600, p115), {"tipo": "coletivo", "status": None})
        self.assertTrue(p9600.enviado)
        self.assertTrue(all(c in (b"STATUS\n", b"S\n") for c in p9600.enviado), p9600.enviado)
        self.assertEqual(p115.enviado, [])

    def test_coletor_coletivo_3_4_com_situacao(self):
        st = {"dispositivo": "704BCA02D640-01FCB9D1", "firmware": "3.4.0", "tipo": "coletivo", "rede": "REDE"}
        p9600 = PortaFalsa(["Controle de producao - horimetro (controlador)"], coletivo_status=st)
        r = self.rodar(p9600, PortaFalsa())
        self.assertEqual((r["tipo"], r["status"]["dispositivo"], r["status"]["firmware"]), ("coletivo", st["dispositivo"], "3.4.0"))

    def test_coletor_individual(self):
        r = self.rodar(PortaFalsa(), PortaFalsa(individual=True))
        self.assertEqual((r["tipo"], r["status"]["firmware"]), ("individual", "4.0.0-alfa.5"))

    def test_placa_vazia(self):
        # placa de fabrica: escreve a mensagem de partida da ESP32 ao reiniciar
        partida = b"rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\n"
        self.assertEqual(self.rodar(PortaFalsa(), PortaFalsa(partida=partida)), {"tipo": "desconhecida", "muda": False})

    def test_placa_muda(self):
        """2.0.0-alfa.14: nenhum byte (nem ao reiniciar): avisa antes de gravar."""
        self.assertEqual(self.rodar(PortaFalsa(), PortaFalsa()), {"tipo": "desconhecida", "muda": True})


class TestePortaRecemLigada(unittest.TestCase):
    """2.0.0-alfa.16: placa recem-ligada so e usada depois que o Windows termina de instalar a porta."""

    def setUp(self):
        self.antigos = (pc.time.monotonic, pc.time.sleep, pc.listar_portas)
        self.relogio = [100.0]
        self.dormiu = []
        pc.time.monotonic = lambda: self.relogio[0]
        pc.time.sleep = lambda s: self.dormiu.append(s)
        pc._vistas.clear()

    def tearDown(self):
        pc.time.monotonic, pc.time.sleep, pc.listar_portas = self.antigos
        pc._vistas.clear()

    def test_aguardar_conta_desde_que_apareceu(self):
        portas = [{"porta": "COM19", "serie": "5CE4041234"}]
        pc._anotar_vistas(portas)
        self.assertEqual(portas[0]["aguardarS"], pc.PORTA_ESTAVEL_S)
        self.relogio[0] += 3
        pc._anotar_vistas(portas)
        self.assertEqual(portas[0]["aguardarS"], 1.0)
        self.relogio[0] += 5
        pc._anotar_vistas(portas)
        self.assertEqual(portas[0]["aguardarS"], 0)

    def test_outra_placa_na_mesma_porta_recomeca(self):
        pc._anotar_vistas([{"porta": "COM19", "serie": "A"}])
        self.relogio[0] += 10
        portas = [{"porta": "COM19", "serie": "B"}]
        pc._anotar_vistas(portas)
        self.assertEqual(portas[0]["aguardarS"], pc.PORTA_ESTAVEL_S)

    def test_esperar_porta_estavel(self):
        pc.listar_portas = lambda: [{"porta": "COM19", "aguardarS": 2.5}]
        pc._esperar_porta_estavel("COM19")
        self.assertEqual(self.dormiu, [2.5])
        with self.assertRaises(pc.ErroProvisionamento):
            pc._esperar_porta_estavel("COM20")  # tirada


class TesteReiniciarPorta(unittest.TestCase):
    """2.0.0-alfa.18: botao "Reiniciar porta USB" (pnputil; sem administrador o Windows pede permissao)."""

    def setUp(self):
        import subprocess
        self.subprocess = subprocess
        self.antigo = subprocess.run
        self.chamadas = []

    def tearDown(self):
        self.subprocess.run = self.antigo

    def _falso(self, codigos):
        def run(args, **kw):
            self.chamadas.append(args[0])
            return self.subprocess.CompletedProcess(args, codigos[args[0]], b"", b"")
        self.subprocess.run = run

    def test_automatico_nao_pede_permissao(self):
        self._falso({"pnputil": 5, "powershell": 0})
        self.assertFalse(pc._pnputil_reiniciar("USB\VID_1A86&PID_55D4\X", elevar=False))
        self.assertEqual(self.chamadas, ["pnputil"])

    def test_botao_pede_permissao(self):
        self._falso({"pnputil": 5, "powershell": 0})
        self.assertTrue(pc._pnputil_reiniciar("USB\VID_1A86&PID_55D4\X", elevar=True))
        self.assertEqual(self.chamadas, ["pnputil", "powershell"])

    def test_permissao_negada(self):
        self._falso({"pnputil": 5, "powershell": 1223})
        self.assertFalse(pc._pnputil_reiniciar("USB\VID_1A86&PID_55D4\X", elevar=True))


class TesteErroDaGravacao(unittest.TestCase):
    """2.0.0-alfa.14: a mensagem do esptool vira o que fazer, em portugues."""

    def test_sem_dados_na_serial(self):
        t = pc._erro_gravacao("Failed to connect to ESP32: No serial data received.")
        self.assertIn("não respondeu nada pela USB", t)
        self.assertIn("BOOT", t)
        self.assertNotIn("No serial data", t)

    def test_modo_de_gravacao(self):
        self.assertIn("não entrou no modo de gravação", pc._erro_gravacao("Wrong boot mode detected (0x13)!"))

    def test_porta_ocupada(self):
        self.assertIn("ocupada", pc._erro_gravacao("could not open port 'COM16': PermissionError(13, 'Acesso negado.')"))

    def test_outro_erro_mantem_o_texto(self):
        t = pc._erro_gravacao("Hash of data does not match")
        self.assertIn("Hash of data does not match", t)
        self.assertIn("BOOT", t)


if __name__ == "__main__":
    unittest.main()
