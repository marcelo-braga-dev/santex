"""2.0.0-alfa.27: os Coletores Individuais acham o painel sozinhos quando o IP
do computador muda - farol UDP, assinatura do servidor nas respostas e
reapontar automatico dos coletores 4.0.0-alfa.8. Pasta temporaria; nenhum
coletor de verdade e chamado (as funcoes de rede sao trocadas por falsas)."""

import json
import os
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco, servidor  # noqa: E402
from test_coletor import MESTRA, pedido  # noqa: E402

import descoberta  # noqa: E402
import dispositivos  # noqa: E402
import firmware_coletor  # noqa: E402
import receptor_push as rp  # noqa: E402
import setores  # noqa: E402

MEU_IP = "192.168.15.19"
ID = "esp-20500D5A53A8"


class TesteFarol(unittest.TestCase):
    def test_mensagem_e_leitura(self):
        self.assertEqual(descoberta.mensagem_farol(80), b"PAINEL-COLETORES 1 80")
        self.assertEqual(descoberta.ler_farol(descoberta.mensagem_farol(8080)), 8080)
        for ruim in (b"", b"PAINEL-COLETORES 2 80", b"PAINEL-COLETORES 1 x", b"PAINEL-COLETORES 1 0", b"\xff\xfe", None):
            with self.subTest(ruim=ruim):
                self.assertIsNone(descoberta.ler_farol(ruim))

    def test_sinal_de_leitura_do_coletivo(self):
        self.assertEqual(descoberta.mensagem_farol(80, lendo_coletivo=True), b"PAINEL-COLETORES 1 80 L")
        self.assertEqual(descoberta.ler_farol(b"PAINEL-COLETORES 1 80 L"), 80)  # o Individual le so a porta
        estado = {"lendo": False}
        farol = descoberta.Farol(80, 47808, ips=lambda: [], lendo_coletivo=lambda: estado["lendo"])
        farol.enviar_uma_vez()
        self.assertEqual(farol.mensagem, b"PAINEL-COLETORES 1 80")
        estado["lendo"] = True
        farol.enviar_uma_vez()
        self.assertEqual(farol.mensagem, b"PAINEL-COLETORES 1 80 L")
        farol = descoberta.Farol(80, 47808, ips=lambda: [], lendo_coletivo=lambda: 1 / 0)
        farol.enviar_uma_vez()  # erro ao consultar: avisa sem o " L" (o Coletivo nao se mexe)
        self.assertEqual(farol.mensagem, b"PAINEL-COLETORES 1 80")

    def test_aviso_do_coletivo(self):
        self.assertEqual(descoberta.ler_anuncio_coletivo(b"HORIMETRO-COLETIVO 1 704BCA02D640-01FCB9D1"), "704BCA02D640-01FCB9D1")
        for ruim in (b"HORIMETRO-COLETIVO 2 x", b"HORIMETRO-COLETIVO 1 ", b"HORIMETRO-COLETIVO 1 a b", b"PAINEL-COLETORES 1 80", b"\xff"):
            with self.subTest(ruim=ruim):
                self.assertIsNone(descoberta.ler_anuncio_coletivo(ruim))
        relogio = [100.0]
        ouvinte = descoberta.OuvinteColetivo(47808, agora=lambda: relogio[0])
        self.assertIsNone(ouvinte.endereco_recente())
        ouvinte.anotar(b"PAINEL-COLETORES 1 80", "192.168.15.19")  # o aviso do proprio painel: ignorado
        self.assertIsNone(ouvinte.endereco_recente())
        ouvinte.anotar(b"HORIMETRO-COLETIVO 1 704BCA02D640-01FCB9D1", "192.168.15.57")
        self.assertEqual(ouvinte.endereco_recente(), "192.168.15.57")
        relogio[0] += descoberta.ANUNCIO_COLETIVO_VALIDO_S + 1
        self.assertIsNone(ouvinte.endereco_recente())  # aviso velho nao vale

    def test_monitor_experimenta_primeiro_onde_o_coletivo_avisou(self):
        import tempfile
        import monitor_wifi
        pasta = tempfile.mkdtemp()
        tentados = []
        original_info, original_anuncio = monitor_wifi.ClienteEsp32.info, monitor_wifi.anuncio_coletivo

        def info_falsa(cliente, timeout=None):
            tentados.append(cliente.base)
            if cliente.base == "http://192.168.15.57":
                return {"dispositivo": "X"}
            raise OSError("sem resposta")
        try:
            monitor_wifi.ClienteEsp32.info = info_falsa
            monitor_wifi.anuncio_coletivo = lambda: "192.168.15.57"
            enderecos = monitor_wifi._Enderecos(["192.168.15.200"], pasta)
            cliente, _ = enderecos.procurar()
            self.assertEqual(cliente.base, "http://192.168.15.57")
            self.assertEqual(tentados, ["http://192.168.15.57"])  # o IP antigo nem foi tentado
            monitor_wifi.anuncio_coletivo = lambda: 1 / 0  # aviso com erro nunca atrapalha
            self.assertIsNotNone(enderecos.procurar())
        finally:
            monitor_wifi.ClienteEsp32.info, monitor_wifi.anuncio_coletivo = original_info, original_anuncio

    def test_farol_chega_por_udp(self):
        receptor = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receptor.bind(("127.0.0.1", 0))
        receptor.settimeout(3)
        porta = receptor.getsockname()[1]
        try:
            farol = descoberta.Farol(80, porta, ips=lambda: ["127.0.0.1"])
            farol.enviar_uma_vez()  # 255.255.255.255 pode nao sair pelo loopback; o /24 (127.0.0.255) e local
            # confere o formato mandando direto (o broadcast depende da placa de rede)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(farol.mensagem, ("127.0.0.1", porta))
            dados, _ = receptor.recvfrom(64)
            self.assertEqual(descoberta.ler_farol(dados), 80)
        finally:
            receptor.close()

    def test_sem_rede_nao_quebra(self):
        farol = descoberta.Farol(80, 47808, ips=lambda: ["10.255.255.254"])  # IP que nao e deste computador
        farol.enviar_uma_vez()  # bind falha: segue em silencio


class TesteAuxiliares(unittest.TestCase):
    def test_servidor_e_rede(self):
        self.assertEqual(descoberta.separar_servidor("http://192.168.15.4"), ("192.168.15.4", 80))
        self.assertEqual(descoberta.separar_servidor("http://painel.local:8080/"), ("painel.local", 8080))
        self.assertEqual(descoberta.separar_servidor("ftp://x"), (None, None))
        self.assertEqual(descoberta.url_servidor("10.0.0.2", 80), "http://10.0.0.2")
        self.assertEqual(descoberta.url_servidor("10.0.0.2", 8080), "http://10.0.0.2:8080")
        self.assertEqual(descoberta.ip_na_rede_do(["10.1.1.5", MEU_IP], "192.168.15.33"), MEU_IP)
        self.assertEqual(descoberta.ip_na_rede_do(["10.1.1.5"], "192.168.15.33"), "10.1.1.5")


class TesteAssinaturaServidor(unittest.TestCase):
    def test_resposta_assinada_com_a_chave_do_aparelho(self):
        chave = rp.chave_do_aparelho(MESTRA, ID)
        a = rp.assinatura_servidor(chave, "1765000000", ID)
        self.assertEqual(len(a), 64)
        # o que o firmware calcula: HMAC(chave, ts + "." + "servidor|<id>")
        self.assertEqual(a, rp.assinar(chave, "1765000000", f"servidor|{ID}".encode()))
        self.assertNotEqual(a, rp.assinatura_servidor(chave, "1765000001", ID))
        self.assertNotEqual(a, rp.assinatura_servidor(rp.chave_do_aparelho(MESTRA, "esp-000000000001"), "1765000000", ID))


class TesteRotaAssinada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["COLETOR_CHAVE_MESTRA"] = MESTRA
        cls.srv = servidor._ServidorExclusivo(("::1", 0), servidor.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://[::1]:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        os.environ.pop("COLETOR_CHAVE_MESTRA", None)

    def post(self, cab, corpo):
        req = urllib.request.Request(self.base + "/api/v2/coletor", data=corpo, method="POST",
                                     headers={"Content-Type": "application/json", **cab})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_respostas_levam_srv_assinatura(self):
        disp = "esp-AABBCCDDEE27"
        chave = rp.chave_do_aparelho(MESTRA, disp)
        cab, corpo = pedido(dispositivo=disp)
        st, r = self.post(cab, corpo)
        self.assertEqual(st, 200)
        self.assertEqual(r["srv_assinatura"], rp.assinatura_servidor(chave, cab["X-Ts"], disp))
        # relogio fora: a resposta com a hora tambem vai assinada (o firmware so acerta a hora com ela)
        cab, corpo = pedido(dispositivo=disp, ts=int(time.time()) - 900)
        st, r = self.post(cab, corpo)
        self.assertEqual((st, r["erro"]), (401, "relogio"))
        self.assertEqual(r["srv_assinatura"], rp.assinatura_servidor(chave, cab["X-Ts"], disp))
        # assinatura errada: nada assinado
        st, r = self.post(*pedido(dispositivo=disp, mestra="errada"))
        self.assertEqual(st, 401)
        self.assertNotIn("srv_assinatura", r)
        servidor.limite_coletor._falhas.clear()

    def test_descoberta_nunca_liga_fora_da_porta_80(self):
        self.assertEqual(servidor._iniciar_descoberta(porta=8123), ())

    def test_nome_na_rede_vem_primeiro_so_na_porta_80(self):
        r = servidor._situacao_usb(porta_servidor=80)
        if r["servidores"]:  # computador sem rede: lista vazia
            self.assertTrue(r["servidores"][0].endswith(".local"), r["servidores"])
        self.assertFalse(any(s.endswith(".local") for s in servidor._situacao_usb(porta_servidor=8123)["servidores"]))


class Falsos:
    """Rede falsa: {ip: info do /info}; servidores vivos; POSTs recebidos."""

    def __init__(self, infos=None, vivos=()):
        self.infos = dict(infos or {})
        self.vivos = set(vivos)
        self.posts = []
        self.olhados = []

    def get_info(self, ip, timeout=2.0):
        self.olhados.append(ip)
        return self.infos.get(ip)

    def post_config(self, ip, campos):
        self.posts.append((ip, dict(campos)))
        return 200, "Salvo. Reiniciando..."

    def servidor_responde(self, host, porta):
        return (host, porta) in self.vivos


def info(dispositivo=ID, servidor="http://192.168.15.4", firmware="4.0.0-alfa.8", **extra):
    return {"dispositivo": dispositivo, "etiqueta": "CI-" + dispositivo[-6:], "firmware": firmware,
            "ssid": "REDE-COLETORES-TESTE", "servidor": servidor, **extra}


class TesteReapontar(unittest.TestCase):
    def setUp(self):
        self.b = novo_banco()
        setores.criar(self.b, {"nome": "Jacquard", "tipoColeta": "unitario"})
        self.relogio = [1000.0]
        self.senha = "senha-do-equip"

    def coletor(self, dispositivo=ID, ip="192.168.15.20", firmware="4.0.0-alfa.8", calado_min=10, adotar=True):
        dispositivos.registrar_contato(self.b, dispositivo, "unitario", firmware, ip, {})
        if adotar:
            dispositivos.adotar(self.b, dispositivo, "jacquard", 4)
        d = self.b.obter_dispositivo(dispositivo)
        d["ultimo_contato"] = (datetime.now() - timedelta(minutes=calado_min)).isoformat(timespec="seconds")
        self.b.salvar_dispositivo(d)

    def reapontador(self, falsos, ips=(MEU_IP,)):
        r = descoberta.Reapontador(self.b, 80, lambda: self.senha, firmware_coletor.mais_nova, ips=lambda: list(ips),
                                   get_info=falsos.get_info, post_config=falsos.post_config,
                                   servidor_responde=falsos.servidor_responde, agora=lambda: self.relogio[0],
                                   iniciado_em=0)
        r._varrer = lambda meus: {i["dispositivo"]: (ip, i) for ip, i in falsos.infos.items()}  # sem varrer a rede de verdade
        return r

    def test_ip_do_computador_mudou_reaponta_sozinho(self):
        self.coletor()
        f = Falsos({"192.168.15.20": info()})
        r = self.reapontador(f)
        self.assertEqual(r.verificar(), 1)
        self.assertEqual(f.posts, [("192.168.15.20", {"senha_equip": "senha-do-equip", "ssid": "REDE-COLETORES-TESTE", "senha": "",
                                                      "servidor": f"http://{MEU_IP}"})])
        self.assertTrue(any("reapontado" in str(a) for a in self.b.ultimas_alteracoes()))  # fica na auditoria
        # nao repete na mesma hora
        self.assertEqual(r.verificar(), 0)
        self.relogio[0] += descoberta.REPETIR_APARELHO_S
        self.assertEqual(r.verificar(), 1)

    def test_nao_mexe_quando_nao_deve(self):
        casos = {
            "falou ha pouco": dict(coletor={"calado_min": 1}, info=info()),
            "nao adotado": dict(coletor={"adotar": False}, info=info()),
            "firmware sem /config": dict(coletor={"firmware": "4.0.0-alfa.7"}, info=info(firmware="4.0.0-alfa.7")),
            "ja aponta para ca": dict(coletor={}, info=info(servidor=f"http://{MEU_IP}")),
            "usa o achado para ca": dict(coletor={}, info=info(saude={"servidor": f"http://{MEU_IP}"})),
            "servidor dele vivo": dict(coletor={}, info=info(), vivos={("192.168.15.4", 80)}),
            "alfa.9 com nome na rede": dict(coletor={"firmware": "4.0.0-alfa.9"},
                                           info=info(servidor="http://painel.local", firmware="4.0.0-alfa.9")),
            "outro aparelho no IP": dict(coletor={}, info=info(dispositivo="esp-000000000099")),
        }
        for nome, caso in casos.items():
            with self.subTest(nome):
                self.setUp()
                self.coletor(**caso["coletor"])
                f = Falsos({"192.168.15.20": caso["info"]}, caso.get("vivos", ()))
                self.reapontador(f).verificar()
                self.assertEqual(f.posts, [])

    def test_alfa8_com_nome_na_rede_e_reapontado(self):
        # o 4.0.0-alfa.8 guarda o IP do painel.local e nao pergunta de novo ate reiniciar
        self.coletor()
        f = Falsos({"192.168.15.20": info(servidor="http://painel.local")})
        self.assertEqual(self.reapontador(f).verificar(), 1)

    def test_carencia_depois_de_abrir(self):
        self.coletor()
        f = Falsos({"192.168.15.20": info()})
        r = self.reapontador(f)
        r.iniciado_em = self.relogio[0] - 10
        self.assertEqual(r.verificar(), 0)
        self.assertEqual(f.olhados, [])

    def test_coletor_mudou_de_ip_e_achado_na_varredura(self):
        self.coletor(ip="192.168.15.20")
        f = Falsos({"192.168.15.31": info()})  # o roteador deu outro IP ao coletor tambem
        r = self.reapontador(f)
        self.assertEqual(r.verificar(), 1)
        self.assertEqual(f.posts[0][0], "192.168.15.31")

    def test_nao_achado_na_varredura_tenta_de_novo_logo(self):
        # 11/12/2026: 6 de 8 coletores nao responderam a tempo na 1a varredura
        # e ficavam 10 min sem nova tentativa
        self.coletor(ip="192.168.15.20")
        f = Falsos({})
        r = self.reapontador(f)
        self.assertEqual(r.verificar(), 0)
        f.infos["192.168.15.31"] = info()  # agora respondeu
        self.relogio[0] += descoberta.VARRER_A_CADA_S
        self.assertEqual(r.verificar(), 1)
        self.assertGreaterEqual(descoberta.VARRER_TIMEOUT_S, 2)

    def test_ip_antigo_do_coletor_agora_e_deste_computador(self):
        # caso real de 11/12/2026: o notebook ficou com o IP que era do COLETOR 2
        self.coletor(ip=MEU_IP)
        f = Falsos({"192.168.15.40": info()})
        r = self.reapontador(f)
        self.assertEqual(r.verificar(), 1)
        self.assertNotIn(MEU_IP, f.olhados)  # nunca pergunta a si mesmo

    def test_senha_padrao_sem_senha_do_equipamento(self):
        self.senha = ""
        self.coletor()
        f = Falsos({"192.168.15.20": info()})
        self.reapontador(f).verificar()
        self.assertEqual(f.posts[0][1]["senha_equip"], "coletor-5A53A8")


class TesteColetivoNoPainel(unittest.TestCase):
    """2.0.0-alfa.27: o Coletor Coletivo com as mesmas informacoes e acoes dos individuais."""

    def test_saude_e_versao_como_os_individuais(self):
        import monitor_wifi
        info = {"dispositivo": "704BCA02D640-01FCB9D1", "versao": "3.3.0", "firmware": "Dec 11 2026 07:34:00",
                "rede_empresa": "REDE-FABRICA-TESTE", "ip_empresa": "192.168.15.200", "canal": 1, "ligado_ha_s": 3600,
                "motivo_reset": "ligado na energia", "pendentes": 50, "capacidade": 10000, "rssi": -55,
                "bssid": "02:00:00:00:00:01", "recuperacoes_caminho": 2, "radio_reiniciado": 1, "reconexoes_forcadas": 3}
        s = monitor_wifi.saude_do_info(info)
        self.assertEqual((s["rede"], s["ip"], s["canal"], s["uptime_s"], s["reset"], s["flash_uso_pct"]),
                         ("REDE-FABRICA-TESTE", "192.168.15.200", 1, 3600, "ligado na energia", 0))
        self.assertEqual((s["recuperacoes_caminho"], s["radio_reiniciado"], s["reconexoes_forcadas"]), (2, 1, 3))
        self.assertEqual(s["firmware_compilado"], "Dec 11 2026 07:34:00")
        self.assertEqual(monitor_wifi.versao_do_coletivo(info), "3.3.0")
        self.assertEqual(monitor_wifi.versao_do_coletivo({"firmware": "Nov 23 2026"}), "Nov 23 2026")  # firmware antigo

    def test_versao_do_app_e_a_do_ino(self):
        import re
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, "firmware", "coletor_coletivo", "coletor_coletivo.ino"), encoding="utf-8") as arq:
            versao = re.search(r'FIRMWARE_VERSAO = "([^"]+)"', arq.read()).group(1)
        self.assertEqual(firmware_coletor.VERSAO_COLETIVO, versao)

    def test_bin_embutido_so_com_a_versao_certa(self):
        import tempfile
        pasta = tempfile.mkdtemp()
        self.assertIsNone(firmware_coletor.coletivo_embutido(pasta))
        caminho = os.path.join(pasta, firmware_coletor.ARQ_COLETIVO)
        with open(caminho, "wb") as arq:
            arq.write(b"\xe9" + b"\x00" * 64 + b"\x003.2.2\x00")
        self.assertIsNone(firmware_coletor.coletivo_embutido(pasta))  # .bin velho nunca e oferecido
        with open(caminho, "wb") as arq:
            arq.write(b"\xe9" + b"\x00" * 64 + b"\x00" + firmware_coletor.VERSAO_COLETIVO.encode() + b"\x00")
        self.assertEqual(firmware_coletor.coletivo_embutido(pasta)["versao"], firmware_coletor.VERSAO_COLETIVO)


if __name__ == "__main__":
    unittest.main()
