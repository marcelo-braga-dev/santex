"""
2.1.0: os dois firmwares (Individual e Coletivo) com as mesmas funcoes
no painel - docs/plano-dois-firmwares.md.

  - o Coletivo e gravado e preparado pela USB (firmware 3.4.0: STATUS e WIFI);
  - o setor do Coletivo vem do cadastro (leitura do notebook e envio direto a
    VPS), nao mais fixo nas Enfestadeiras;
  - instalar um Coletivo deixa os outros como reserva (o notebook le um por
    vez) e uma placa reserva/bloqueada nao e lida;
  - o cadastro dos Coletivos vai a VPS (lista separada: a VPS 2.0.0 ignora).

Bancos temporarios; nenhuma placa real (portas seriais falsas).
"""

import json
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco  # noqa: E402
from test_coletor import MESTRA  # noqa: E402

import coletores_nuvem as cn  # noqa: E402
import dispositivos  # noqa: E402
import firmware_coletor as fc  # noqa: E402
import nuvem  # noqa: E402
import provisionar_coletor as pc  # noqa: E402
import setores  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANTIGO, NOVO = "704BCA02D640-01FCB9D1", "A1B2C3D4E5F6-0000ABCD"


class Base(unittest.TestCase):
    def setUp(self):
        self.b = novo_banco()
        setores.criar(self.b, {"nome": "Malharia", "tipoColeta": "multi"})
        setores.criar(self.b, {"nome": "Jacquard", "tipoColeta": "unitario"})
        dispositivos.registrar_multi(self.b, ANTIGO, "enfestadeiras", "3.3.0")


class TesteCadastroColetivo(Base):
    def test_primeiro_coletivo_entra_sozinho_no_setor_legado(self):
        d = self.b.obter_dispositivo(ANTIGO)
        self.assertEqual((d["situacao"], d["setor"]), ("ativo", "enfestadeiras"))

    def test_segundo_coletivo_fica_novo_e_nao_e_lido(self):
        dispositivos.registrar_multi(self.b, NOVO, "enfestadeiras", "3.4.0")
        self.assertEqual(self.b.obter_dispositivo(NOVO)["situacao"], "novo")
        self.assertIsNone(dispositivos.setor_para_ler(self.b, NOVO, "enfestadeiras"))
        self.assertEqual(dispositivos.setor_para_ler(self.b, ANTIGO, "enfestadeiras"), "enfestadeiras")

    def test_instalar_substitui_e_o_antigo_vira_reserva(self):
        d, reservas = dispositivos.instalar_coletivo(self.b, NOVO, "malharia", "teste")
        self.assertEqual((d["situacao"], d["setor"], reservas), ("ativo", "malharia", [ANTIGO]))
        self.assertEqual(self.b.obter_dispositivo(ANTIGO)["situacao"], "reserva")
        # a leitura segue o cadastro: o novo no setor dele, o antigo (ainda ligado) nao e lido
        self.assertEqual(dispositivos.setor_para_ler(self.b, NOVO, "enfestadeiras"), "malharia")
        self.assertIsNone(dispositivos.setor_para_ler(self.b, ANTIGO, "enfestadeiras"))
        atual = [a for a in self.b.atribuicoes(dispositivo=NOVO) if not a["ate"]]
        self.assertEqual((atual[0]["setor"], atual[0]["maquina"]), ("malharia", dispositivos.MAQUINA_COLETIVO))

    def test_setor_de_individuais_recusado(self):
        with self.assertRaises(dispositivos.ErroDispositivo):
            dispositivos.instalar_coletivo(self.b, NOVO, "jacquard")

    def test_adotar_pelo_painel_instala_o_coletivo(self):
        dispositivos.registrar_multi(self.b, NOVO, "enfestadeiras", "3.4.0")
        d = dispositivos.executar(self.b, "adotar", {"dispositivo": NOVO, "setor": "malharia"})
        self.assertEqual((d["situacao"], d["setor"]), ("ativo", "malharia"))

    def test_liberar_e_remover_da_lista(self):
        dispositivos.liberar(self.b, ANTIGO)
        d = self.b.obter_dispositivo(ANTIGO)
        self.assertEqual((d["situacao"], d["setor"]), ("reserva", None))
        d["ultimo_contato"] = "2026-01-01T00:00:00"
        self.b.salvar_dispositivo(d)
        self.assertEqual(dispositivos.arquivar(self.b, ANTIGO)["situacao"], dispositivos.ARQUIVADO)


class TesteVps(Base):
    def test_cadastro_dos_coletivos_vai_a_vps_e_define_o_setor_do_envio_direto(self):
        dispositivos.instalar_coletivo(self.b, NOVO, "malharia")
        corpo = json.loads(json.dumps(cn.cadastro_para_vps(self.b, MESTRA), default=str))
        self.assertEqual({c["dispositivo"]: c["situacao"] for c in corpo["coletivos"]}, {ANTIGO: "reserva", NOVO: "ativo"})
        self.assertNotIn("chaves", json.dumps(corpo["coletivos"]))  # Coletivo usa a chave da VPS de sempre
        vps = novo_banco()
        setores.criar(vps, {"nome": "Malharia", "tipoColeta": "multi"})
        self.assertEqual(cn.receber_cadastro(vps, corpo)["coletivos"], 2)
        self.assertEqual(nuvem._setor_do_coletivo(vps, NOVO, "enfestadeiras"), "malharia")
        self.assertEqual(nuvem._setor_do_coletivo(vps, "FFFFFFFFFFFF-00000001", "enfestadeiras"), "enfestadeiras")

    def test_coletivo_invalido_recusado_sem_gravar_nada(self):
        with self.assertRaises(ValueError):
            cn.receber_cadastro(novo_banco(), {"coletores": [], "coletivos": [{"dispositivo": "esp-24A1B2C3D4E1", "situacao": "ativo"}]})


class PortaColetivo:
    """Coletor Coletivo simulado na Serial (9600)."""

    def __init__(self, firmware="3.4.0", aceita_wifi=True):
        self.firmware, self.aceita_wifi = firmware, aceita_wifi
        self.linhas = [b"Controle de producao - horimetro (controlador)\n"]
        self.enviado = []

    def readline(self):
        return self.linhas.pop(0) if self.linhas else b""

    def write(self, dados):
        self.enviado.append(dados)
        if dados.startswith(b"STATUS") and self.firmware >= "3.4.0":
            self.linhas.append(b"# STATUS " + json.dumps({"dispositivo": NOVO, "firmware": self.firmware, "tipo": "coletivo"}).encode() + b"\n")
        if dados == b"S\n":
            self.linhas += [f"# Firmware: {self.firmware} (compilado)\n".encode(), f"# Dispositivo: {NOVO} | boot 3\n".encode()]
        if dados.startswith(b"WIFI "):
            self.linhas.append(b"# WIFI OK\n" if self.aceita_wifi else b"# WIFI ERRO formato\n")

    def flush(self):
        pass

    def reset_input_buffer(self):
        pass

    def open(self):
        pass

    def close(self):
        pass


class TesteUsbColetivo(unittest.TestCase):
    def preparar(self, porta, **kw):
        serial_falso = types.ModuleType("serial")
        serial_falso.SerialException = OSError
        serial_falso.Serial = lambda *a, **k: porta
        antigos = (sys.modules.get("serial"), pc._esperar_porta_estavel, pc.time.monotonic, pc.time.sleep)
        sys.modules["serial"] = serial_falso
        pc._esperar_porta_estavel = lambda porta: None
        relogio = [0.0]

        def monotonic():
            relogio[0] += 0.5
            return relogio[0]
        pc.time.monotonic, pc.time.sleep = monotonic, lambda s: None
        try:
            return pc.preparar_coletivo_pela_usb("COM9", "Rede Fábrica", "senha-123", **kw)
        finally:
            sys.modules["serial"] = antigos[0]
            pc._esperar_porta_estavel, pc.time.monotonic, pc.time.sleep = antigos[1:]

    def test_grava_hora_e_rede_em_hexadecimal(self):
        porta = PortaColetivo()
        st = self.preparar(porta)
        self.assertEqual((st["dispositivo"], st["rede"], st["tipo"]), (NOVO, "Rede Fábrica", "coletivo"))
        wifi = [c for c in porta.enviado if c.startswith(b"WIFI ")][0].decode().split()
        self.assertEqual(bytes.fromhex(wifi[1]).decode("utf-8"), "Rede Fábrica")
        self.assertEqual(bytes.fromhex(wifi[2]).decode("utf-8"), "senha-123")
        self.assertTrue(any(c.startswith(b"T20") for c in porta.enviado))
        self.assertNotIn("senha", json.dumps(st))
        # so os comandos seguros (nunca X nem W)
        self.assertTrue(all(c.split(b" ")[0].strip() in (b"STATUS", b"S", b"WIFI") or c.startswith(b"T20") for c in porta.enviado))

    def test_firmware_antigo_pede_para_gravar(self):
        with self.assertRaises(pc.ErroProvisionamento) as e:
            self.preparar(PortaColetivo(firmware="3.3.0"))
        self.assertIn("grave o firmware", str(e.exception))

    def test_rede_recusada(self):
        with self.assertRaises(pc.ErroProvisionamento):
            self.preparar(PortaColetivo(aceita_wifi=False))

    def test_senha_curta_recusada_antes_de_abrir_a_porta(self):
        with self.assertRaises(pc.ErroProvisionamento):
            pc.preparar_coletivo_pela_usb("COM9", "Rede", "1234567")


class TesteFirmwareColetivo(unittest.TestCase):
    def test_versao_do_ino_e_da_biblioteca(self):
        with open(os.path.join(RAIZ, "firmware", "coletor_coletivo", "coletor_coletivo.ino"), encoding="utf-8") as f:
            ino = f.read()
        self.assertIn(f'FIRMWARE_VERSAO = "{fc.VERSAO_COLETIVO}"', ino)
        self.assertIn('linha == "STATUS"', ino)
        self.assertIn('linha.startsWith("WIFI ")', ino)

    def test_quatro_arquivos_para_a_usb(self):
        pasta = os.path.join(RAIZ, "firmware", "coletor_coletivo", "build", "esp32.esp32.esp32")
        arquivos = fc.arquivos_usb_coletivo(pasta)
        if arquivos is None:
            self.skipTest("firmware do Coletivo não compilado neste computador")
        self.assertEqual([e for e, _c in arquivos], ["0x1000", "0x8000", "0xe000", "0x10000"])



class TesteDialogosDoPainel(unittest.TestCase):
    """2.1.0: o painel usa a janela própria (js/dialogo.js), nunca alert/confirm/prompt."""

    def test_sem_dialogos_do_navegador(self):
        import re
        arquivos = [os.path.join(RAIZ, "painel", "index.html")] + [
            os.path.join(RAIZ, "painel", "js", n) for n in os.listdir(os.path.join(RAIZ, "painel", "js")) if n.endswith(".js") and n != "dialogo.js"]
        for caminho in arquivos:
            with open(caminho, encoding="utf-8") as f:
                texto = f.read()
            achados = re.findall(r"(?<![\w.$])(alert|confirm|prompt)\(", texto)
            self.assertEqual(achados, [], os.path.basename(caminho))

    def test_modulo_carregado_antes_do_painel(self):
        with open(os.path.join(RAIZ, "painel", "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn('<script src="js/dialogo.js"></script>', html)
        self.assertLess(html.index("js/dialogo.js"), html.index("Dialogo.confirmar("))
        with open(os.path.join(RAIZ, "painel", "js", "dialogo.js"), encoding="utf-8") as f:
            js = f.read()
        for nome in ("aviso:", "erro:", "confirmar:", "pedir:"):
            self.assertIn(nome, js)


if __name__ == "__main__":
    unittest.main()
