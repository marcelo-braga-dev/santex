"""
Testes do cadastro de dispositivos (2.0, fase 2, etapa 2.2): registro no
contato, adocao, troca, liberar, bloquear, o ESP32 multi das Enfestadeiras
e as rotas /dispositivos. Pasta temporaria (preparacao do test_backend).

    python -m unittest discover -s testes -v
"""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import TMP, novo_banco, servidor  # noqa: E402

import dispositivos  # noqa: E402
import nuvem  # noqa: E402
import setores  # noqa: E402
from dispositivos import ErroDispositivo  # noqa: E402

A, B, C = "esp-24A1B2C3D4E5", "esp-24A1B2C3D4E6", "esp-24A1B2C3D4E7"


def banco_com_setor():
    b = novo_banco()
    setores.criar(b, {"nome": "Costura", "tipoColeta": "unitario"})
    return b


class TesteRegistro(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(dispositivos.normalizar_id("ESP-24a1b2c3d4e5"), A)
        self.assertEqual(dispositivos.normalizar_id("403fa83cfc3f-01fcb9d1"), "403FA83CFC3F-01FCB9D1")
        for ruim in ("", "esp-123", "esp-24A1B2C3D4EZ", "AA-S1", "../x", None):
            with self.subTest(ruim=ruim):
                self.assertIsNone(dispositivos.normalizar_id(ruim))

    def test_primeiro_contato_cria_novo_e_atualiza_saude(self):
        b = banco_com_setor()
        d = dispositivos.registrar_contato(b, A.lower(), "unitario", "4.0.0", "10.20.0.41",
                                           {"rssi": -63, "bssid": "A8:42:A1:00:00:02", "heap": 142000, "lixo": [1]})
        self.assertEqual((d["dispositivo"], d["situacao"], d["rssi"], d["firmware"]), (A, "novo", -63, "4.0.0"))
        self.assertEqual(d["saude"], {"rssi": -63, "bssid": "A8:42:A1:00:00:02", "heap": 142000})  # so valores simples
        self.assertFalse(dispositivos.sem_sinal(d))
        self.assertIsNone(dispositivos.registrar_contato(b, "invalido", "unitario"))
        self.assertIsNone(dispositivos.registrar_contato(b, B, "outro-perfil"))

    def test_limite_de_aparelhos_novos(self):
        b = banco_com_setor()
        antes = dispositivos.MAX_NOVOS
        dispositivos.MAX_NOVOS = 2
        try:
            self.assertIsNotNone(dispositivos.registrar_contato(b, A, "unitario"))
            self.assertIsNotNone(dispositivos.registrar_contato(b, B, "unitario"))
            self.assertIsNone(dispositivos.registrar_contato(b, C, "unitario"))
            self.assertIsNotNone(dispositivos.registrar_contato(b, A, "unitario"))  # ja conhecido: sempre atualiza
        finally:
            dispositivos.MAX_NOVOS = antes

    def test_esp32_multi_entra_ativo_e_nao_duplica_pela_serie(self):
        b = novo_banco()
        d = dispositivos.registrar_multi(b, "403FA83CFC3F-01FCB9D1", "enfestadeiras", firmware="3.2")
        self.assertEqual((d["situacao"], d["setor"], d["perfil"]), ("ativo", "enfestadeiras", "multi"))
        # mesmo controlador com a parte do MAC diferente (ja aconteceu): mesmo registro
        dispositivos.registrar_multi(b, "403F07000000-01FCB9D1", "enfestadeiras", firmware="3.2")
        self.assertEqual([x["dispositivo"] for x in b.listar_dispositivos()], ["403FA83CFC3F-01FCB9D1"])
        # nunca levanta excecao (caminho da leitura de producao)
        self.assertIsNone(dispositivos.registrar_multi(object(), "403FA83CFC3F-01FCB9D1", "enfestadeiras"))

    def test_leitura_sem_ciclo_novo_tambem_conta_como_contato(self):
        """2.0.0-alfa.3: o cadastro acusava "sem sinal" no ESP32 multi no ar,
        porque o contato so era registrado quando chegava ciclo novo. ESP32
        FALSO em 127.0.0.1 (nunca o de producao)."""
        import http.server
        import monitor_wifi

        class EspFalso(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith("/info"):
                    corpo = json.dumps({"dispositivo": "AAAAAAAAAAAA-0BADF00D", "firmware": "3.2", "primeiro_id": 1,
                                        "ultimo_id": 0, "apagado_ate": 0, "hora_valida": True, "epoch": 0,
                                        "hora": "?", "maquinas": [], "rssi": -61, "bssid": "18:A6:F7:AE:7E:FE",
                                        "quedas_wifi": 2}).encode()
                    self.send_response(200)
                else:
                    corpo = b""
                    self.send_response(404)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_POST(self):
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()

        esp = http.server.ThreadingHTTPServer(("127.0.0.1", 0), EspFalso)
        threading.Thread(target=esp.serve_forever, daemon=True).start()
        padrao_antigo = monitor_wifi.enderecos_padrao
        monitor_wifi.enderecos_padrao = lambda: ()  # nunca procura o ESP32 real
        b = novo_banco()
        parar = threading.Event()
        t = threading.Thread(target=monitor_wifi.monitorar,
                             kwargs={"enderecos": [f"127.0.0.1:{esp.server_address[1]}"], "banco": b,
                                     "parar_evento": parar, "log": lambda *_: None}, daemon=True)
        try:
            t.start()
            for _ in range(50):
                if b.obter_dispositivo("AAAAAAAAAAAA-0BADF00D"):
                    break
                threading.Event().wait(0.1)
        finally:
            parar.set()
            t.join(timeout=10)
            monitor_wifi.enderecos_padrao = padrao_antigo
            esp.shutdown()
        d = b.obter_dispositivo("AAAAAAAAAAAA-0BADF00D")
        self.assertIsNotNone(d, "o contato devia ser registrado mesmo sem ciclo novo")
        self.assertEqual((d["situacao"], d["ip"], d["rssi"], d["bssid"]), ("ativo", "127.0.0.1", -61, "18:A6:F7:AE:7E:FE"))
        self.assertFalse(dispositivos.sem_sinal(d))
        self.assertEqual(monitor_wifi.saude_do_info({"rssi": 5, "heap_livre": 1000, "hora_valida": False}),
                         {"heap": 1000, "hora_valida": False})  # rssi positivo = invalido

    def test_vps_registra_o_esp32_que_envia_direto(self):
        b = novo_banco()
        pasta = tempfile.mkdtemp(dir=TMP)
        nuvem.receber_do_esp(b, pasta, "enfestadeiras", {"dispositivo": "403FA83CFC3F-01FCB9D1", "firmware": "3.2",
                                                         "ciclos": "1,1,1,?,?,5.0,", "maquinas": []}, ip="1.2.3.4")
        d = b.obter_dispositivo("403FA83CFC3F-01FCB9D1")
        self.assertEqual((d["situacao"], d["setor"], d["firmware"]), ("ativo", "enfestadeiras", "3.2"))


class TesteAdocao(unittest.TestCase):
    def setUp(self):
        self.b = banco_com_setor()
        for d in (A, B, C):
            dispositivos.registrar_contato(self.b, d, "unitario")

    def test_remover_da_lista_e_voltar(self):
        """2.0.0-alfa.14: "Remover da lista" so sem sinal; some do painel e volta como novo ao dar sinal."""
        b = self.b
        with self.assertRaises(ErroDispositivo):  # acabou de dar sinal: nao some
            dispositivos.arquivar(b, A)
        d = b.obter_dispositivo(A)
        d["ultimo_contato"] = "2026-01-01T00:00:00"
        b.salvar_dispositivo(d)
        self.assertEqual(dispositivos.executar(b, "arquivar", {"dispositivo": A})["situacao"], "arquivado")
        self.assertNotIn(A, [x["dispositivo"] for x in dispositivos.lista_para_painel(b)])
        self.assertIsNotNone(b.obter_dispositivo(A))  # nada apagado
        dispositivos.registrar_contato(b, A, "unitario")  # deu sinal de novo
        self.assertEqual(b.obter_dispositivo(A)["situacao"], "novo")
        self.assertIn(A, [x["dispositivo"] for x in dispositivos.lista_para_painel(b)])
        dispositivos.adotar(b, A, "costura", 3)
        with self.assertRaises(ErroDispositivo):  # adotado: libere antes
            dispositivos.arquivar(b, A)

    def test_adotar_trocar_liberar(self):
        b = self.b
        d = dispositivos.adotar(b, A, "costura", 7, "notebook")
        self.assertEqual((d["situacao"], d["setor"], d["maquina"]), ("ativo", "costura", 7))
        self.assertEqual(b.dispositivo_da_maquina("costura", 7)["dispositivo"], A)
        with self.assertRaises(ErroDispositivo):  # maquina ocupada
            dispositivos.adotar(b, B, "costura", 7)
        with self.assertRaises(ErroDispositivo):  # ja adotado
            dispositivos.adotar(b, A, "costura", 8)
        # aparelho queimado: B assume a maquina 7, A vira reserva
        d = dispositivos.trocar(b, A, B, "notebook")
        self.assertEqual((d["dispositivo"], d["maquina"]), (B, 7))
        self.assertEqual(b.obter_dispositivo(A)["situacao"], "reserva")
        hist = b.atribuicoes(setor="costura", maquina=7)
        self.assertEqual([h["dispositivo"] for h in hist], [A, B])
        self.assertIsNotNone(hist[0]["ate"])
        self.assertIsNone(hist[1]["ate"])
        # reserva pode ser adotado em outra maquina
        self.assertEqual(dispositivos.adotar(b, A, "costura", 9)["maquina"], 9)
        d = dispositivos.liberar(b, B)
        self.assertEqual((d["situacao"], d["maquina"]), ("reserva", None))
        self.assertIsNone(b.dispositivo_da_maquina("costura", 7))

    def test_pedidos_invalidos(self):
        b = self.b
        for args in ((A, "nao-existe", 1), (A, "costura", 0), (A, "costura", 65), (A, "costura", "x"),
                     ("esp-000000000000", "costura", 1)):
            with self.subTest(args=args), self.assertRaises(ErroDispositivo):
                dispositivos.adotar(b, *args)
        dispositivos.registrar_multi(b, "403FA83CFC3F-01FCB9D1", "enfestadeiras")
        with self.assertRaises(ErroDispositivo):  # multi nao e adotado por maquina
            dispositivos.adotar(b, "403FA83CFC3F-01FCB9D1", "costura", 1)
        with self.assertRaises(ErroDispositivo):
            dispositivos.executar(b, "voar", {})

    def test_bloquear_libera_a_maquina(self):
        b = self.b
        dispositivos.adotar(b, A, "costura", 3)
        d = dispositivos.bloquear(b, A)
        self.assertEqual((d["situacao"], d["maquina"]), ("bloqueado", None))
        self.assertIsNone(b.dispositivo_da_maquina("costura", 3))
        with self.assertRaises(ErroDispositivo):
            dispositivos.adotar(b, A, "costura", 3)
        self.assertEqual(dispositivos.desbloquear(b, A)["situacao"], "novo")
        self.assertEqual(dispositivos.renomear(b, A, "  Reta   3  ")["apelido"], "Reta 3")

    def test_setor_com_aparelho_nao_pode_ser_apagado(self):
        b = self.b
        dispositivos.adotar(b, A, "costura", 1)
        dispositivos.liberar(b, A)  # mesmo liberado, o historico de atribuicoes fica
        with self.assertRaises(setores.ErroSetor):
            setores.apagar(b, "costura")


class TesteAlertas(unittest.TestCase):
    def setUp(self):
        dispositivos.esquecer_rssi()

    def test_alertas_de_comunicacao(self):
        from datetime import datetime, timedelta
        b = banco_com_setor()
        ap1, ap2 = "A8:42:A1:00:00:01", "A8:42:A1:00:00:02"
        aparelhos = [(A, ap1, -60, {}), (B, ap1, -62, {}), (C, ap2, -80, {"flash_uso_pct": 70, "hora_valida": False})]
        for n, (d, ap, rssi, extra) in enumerate(aparelhos, start=1):
            dispositivos.registrar_contato(b, d, "unitario", saude={"bssid": ap, "rssi": rssi, **extra})
            dispositivos.adotar(b, d, "costura", n)
        dispositivos.registrar_contato(b, "esp-0000000000AA", "unitario")  # novo, esperando adocao
        tipos = lambda lista: sorted(a["tipo"] for a in lista)  # noqa: E731
        agora = datetime.now()
        self.assertEqual(tipos(dispositivos.alertas(b, agora)), ["flash", "novo", "relogio", "sinal_fraco"])
        # 2 min depois sem contato de NINGUEM (2 APs): e a rede, um alerta so (2.0.0-alfa.12)
        depois = agora + timedelta(minutes=2)
        lista = dispositivos.alertas(b, depois)
        self.assertEqual(tipos(lista), ["flash", "novo", "rede", "relogio"])
        # 2.0.0-alfa.13: um coletor sem bssid (Coletivo no cabo) nao vira "sem sinal" a parte
        dispositivos.registrar_contato(b, "esp-0000000000BB", "multi")
        coletivo = b.obter_dispositivo("esp-0000000000BB")
        coletivo.update(situacao="ativo", setor="costura", ultimo_contato=agora.isoformat(timespec="seconds"))
        b.salvar_dispositivo(coletivo)
        self.assertEqual(tipos(dispositivos.alertas(b, depois)), ["flash", "novo", "rede", "relogio"])
        # ... e, se ele continua respondendo (no cabo), a rede dos APs fora ainda e "rede fora"
        coletivo["ultimo_contato"] = depois.isoformat(timespec="seconds")
        b.salvar_dispositivo(coletivo)
        self.assertIn("rede", tipos(dispositivos.alertas(b, depois)))
        coletivo["situacao"] = "bloqueado"  # fora do resto do teste
        b.salvar_dispositivo(coletivo)
        # C (do AP2) volta a falar: o AP1 (2 aparelhos) vira UM alerta de repetidor, com as maquinas
        d = b.obter_dispositivo(C)
        d["ultimo_contato"] = depois.isoformat(timespec="seconds")
        b.salvar_dispositivo(d)
        lista = dispositivos.alertas(b, depois)
        self.assertEqual(tipos(lista), ["flash", "novo", "relogio", "repetidor", "sinal_fraco"])
        rep = next(a for a in lista if a["tipo"] == "repetidor")
        self.assertIn(ap1, rep["texto"])
        self.assertEqual(rep["maquinas"], [["costura", 1], ["costura", 2]])
        d["ultimo_contato"] = agora.isoformat(timespec="seconds")  # C some de novo (sem sinal sozinho abaixo)
        b.salvar_dispositivo(d)
        # so B volta a falar: o AP1 nao esta mais todo fora -> A aparece sozinho como sem sinal
        d = b.obter_dispositivo(B)
        d["ultimo_contato"] = depois.isoformat(timespec="seconds")
        b.salvar_dispositivo(d)
        lista = dispositivos.alertas(b, depois)
        self.assertEqual(sorted(a["dispositivo"] for a in lista if a["tipo"] == "sem_sinal"), [A, C])
        self.assertNotIn("repetidor", tipos(lista))

    def test_media_do_sinal_em_10_min(self):
        dispositivos.anotar_rssi(A, -60, agora_s=1000)
        dispositivos.anotar_rssi(A, -80, agora_s=1300)
        dispositivos.anotar_rssi(A, -90, agora_s=1500)
        self.assertEqual(dispositivos.rssi_medio(A, agora_s=1500), (-77, 3))
        self.assertEqual(dispositivos.rssi_medio(A, agora_s=1700), (-85, 2))  # a de 1000 s saiu da janela
        dispositivos.anotar_rssi(A, 5, agora_s=1700)  # invalido: ignorado
        self.assertEqual(dispositivos.rssi_medio(A, agora_s=2500), (None, 0))

    def test_sinal_fraco_pela_media(self):
        b = banco_com_setor()
        # ultimo valor bom, mas a media de 10 min e ruim: avisa
        for rssi in (-85, -84, -86, -60):
            dispositivos.registrar_contato(b, A, "unitario", saude={"rssi": rssi})
        dispositivos.adotar(b, A, "costura", 1)
        fraco = [a for a in dispositivos.alertas(b) if a["tipo"] == "sinal_fraco"]
        self.assertEqual(len(fraco), 1)
        self.assertIn("média de 10 min", fraco[0]["texto"])
        self.assertEqual(dispositivos.lista_para_painel(b)[0]["rssiMedio"], -79)


class TesteRotasDispositivos(unittest.TestCase):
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
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_adotar_pelo_painel_cadastra_a_maquina(self):
        b = servidor.banco
        if not b.obter_setor("bordado"):
            setores.criar(b, {"nome": "Bordado", "tipoColeta": "unitario"})
        dispositivos.registrar_contato(b, "esp-AABBCCDDEE01", "unitario", "4.0.0")
        st, r = self.pedir("/dispositivos")
        self.assertEqual(st, 200)
        self.assertTrue(r["podeAlterar"])
        self.assertIn("esp-AABBCCDDEE01", [d["dispositivo"] for d in r["dispositivos"]])
        st, r = self.pedir("/dispositivos", {"acao": "renomear", "dispositivo": "esp-AABBCCDDEE01", "apelido": "Bordadeira 5"})
        self.assertEqual(st, 200)
        st, r = self.pedir("/dispositivos", {"acao": "adotar", "dispositivo": "esp-AABBCCDDEE01", "setor": "bordado", "maquina": 5})
        self.assertEqual((st, r["dispositivo"]["maquina"]), (200, 5))
        # a maquina 5 passou a existir no setor (com o apelido), pela configuracao (sincroniza com a VPS)
        self.assertEqual(b.obter_maquinas("bordado")["5"]["nome"], "Bordadeira 5")
        self.assertIn("bordado/maquina:5", {p["chave"] for p in b.pendentes()})
        st, r = self.pedir("/dispositivos", {"acao": "adotar", "dispositivo": "esp-AABBCCDDEE01", "setor": "bordado", "maquina": 6})
        self.assertEqual(st, 400)
        self.assertIn("adotado", r["erro"])



class TesteEtiquetaDoPainel(unittest.TestCase):
    """2.0.0-alfa.22: no painel o codigo tem 3 digitos; 6 se outro coletor terminar igual."""

    def test_tres_digitos(self):
        self.assertEqual(dispositivos.etiqueta("esp-20500DE6E680"), "CI-680")
        self.assertEqual(dispositivos.etiqueta("ABCDEF123456-00A1B2"), "CC-1B2")

    def test_repetida_mostra_seis(self):
        self.assertEqual(dispositivos.etiqueta("esp-20500DE6E680", ["esp-20500DE6E680", "esp-AAAAAAAAA680"]), "CI-E6E680")
        self.assertEqual(dispositivos.etiqueta("esp-20500DE6E680", ["esp-AAAAAAAAA681"]), "CI-680")



class TesteTrocaDeRede(unittest.TestCase):
    """2.0.0-alfa.24: trocar a rede Wi-Fi do coletor pelo painel (firmware 4.0.0-alfa.7)."""

    def setUp(self):
        import receptor_push
        self.rp = receptor_push
        self.b = banco_com_setor()
        dispositivos.registrar_contato(self.b, A, "unitario", "4.0.0-alfa.7")
        dispositivos.registrar_contato(self.b, B, "unitario", "4.0.0-alfa.6")
        dispositivos._trocas_rede.clear()
        dispositivos._comandos.clear()

    def decifrar_como_o_firmware(self, chave, campos):
        """O mesmo que receberRede() do firmware: confere a assinatura e decifra."""
        import hashlib
        import hmac as h
        ts, ssid_hex, cif = campos["rede_ts"], campos["rede_ssid"], campos["rede_senha"]
        self.assertEqual(self.rp.assinar(chave, ts, f"rede|{ssid_hex}|{cif}".encode()), campos["rede_assinatura"])
        cifrada = bytes.fromhex(cif)
        fluxo = b"".join(h.new(chave.encode(), ts.encode() + b"." + f"senha|{i}".encode(), hashlib.sha256).digest()
                         for i in range(len(cifrada) // 32 + 1))
        return bytes.fromhex(ssid_hex).decode(), bytes(a ^ b for a, b in zip(cifrada, fluxo)).decode()

    def test_cifra_e_assinatura(self):
        chave = "ab" * 32
        senha = "senha-com-ção-e-\"aspas\"-" + "x" * 30  # mais de 32 bytes: dois blocos
        campos = self.rp.montar_troca_rede(chave, "Repetidor Fábrica", senha, ts=1765400000)
        self.assertNotIn(senha.encode().hex(), campos["rede_senha"])  # a senha nao vai em claro
        self.assertEqual(self.decifrar_como_o_firmware(chave, campos), ("Repetidor Fábrica", senha))

    def test_pedido_validado(self):
        with self.assertRaises(dispositivos.ErroDispositivo):  # firmware antigo nao entende
            dispositivos.executar(self.b, "rede", {"dispositivo": B, "ssid": "R", "senha": "12345678"})
        with self.assertRaises(dispositivos.ErroDispositivo):  # senha curta
            dispositivos.executar(self.b, "rede", {"dispositivo": A, "ssid": "R", "senha": "123"})
        with self.assertRaises(dispositivos.ErroDispositivo):  # sem rede
            dispositivos.executar(self.b, "rede", {"dispositivo": A, "ssid": " ", "senha": "12345678"})
        d = dispositivos.executar(self.b, "rede", {"dispositivo": A, "ssid": "Repetidor", "senha": "12345678"})
        self.assertEqual(d["comandoPendente"], "rede")
        painel = {x["dispositivo"]: x for x in dispositivos.lista_para_painel(self.b)}
        self.assertEqual(painel[A]["trocaRede"]["estado"], "enviando")
        self.assertNotIn("12345678", json.dumps(painel))  # a senha nunca vai para o painel

    def test_entrega_e_resultado(self):
        dispositivos.executar(self.b, "rede", {"dispositivo": A, "ssid": "Repetidor", "senha": "12345678"})
        chave = "cd" * 32
        _, resp = self.rp.processar(self.b, {"saude": {"rede": "Antiga"}}, A, chave=chave)
        self.assertEqual(resp["comando"], "rede")
        self.assertEqual(self.decifrar_como_o_firmware(chave, resp), ("Repetidor", "12345678"))
        self.assertEqual(dispositivos.troca_rede(A)["estado"], "testando")
        # proximo envio ainda testando: sem comando de novo
        _, resp = self.rp.processar(self.b, {"saude": {"rede": "Antiga", "rede_troca": "testando"}}, A, chave=chave)
        self.assertIsNone(resp["comando"])
        # o aparelho confirmou pela rede nova
        self.rp.processar(self.b, {"saude": {"rede": "Repetidor", "rede_troca": "ok", "rede_troca_ssid": "Repetidor"}}, A, chave=chave)
        self.assertEqual(dispositivos.troca_rede(A)["estado"], "ok")

    def test_falhou_e_voltou(self):
        dispositivos.executar(self.b, "rede", {"dispositivo": A, "ssid": "Repetidor", "senha": "12345678"})
        self.rp.processar(self.b, {"saude": {"rede": "Antiga"}}, A, chave="ef" * 32)
        self.rp.processar(self.b, {"saude": {"rede": "Antiga", "rede_troca": "falhou:rede", "rede_troca_ssid": "Repetidor"}}, A,
                          chave="ef" * 32)
        t = dispositivos.troca_rede(A)
        self.assertEqual(t["estado"], "falhou")
        self.assertIn("senha errada", t["motivo"])

    def test_sem_chave_nao_manda(self):
        dispositivos.executar(self.b, "rede", {"dispositivo": A, "ssid": "Repetidor", "senha": "12345678"})
        _, resp = self.rp.processar(self.b, {"saude": {}}, A)  # sem saber a chave: nunca manda a senha
        self.assertIsNone(resp["comando"])
        self.assertNotIn("rede_senha", resp)



class TesteRedePropria(unittest.TestCase):
    """2.0.0-alfa.26: abrir/fechar a rede propria do coletor pelo painel."""

    def test_so_com_firmware_novo(self):
        b = novo_banco()
        dispositivos.registrar_contato(b, "esp-0000000000A1", "unitario", "4.0.0-alfa.7")
        with self.assertRaises(ErroDispositivo):
            dispositivos.executar(b, "ap_abrir", {"dispositivo": "esp-0000000000A1"})
        dispositivos.registrar_contato(b, "esp-0000000000A1", "unitario", "4.0.0-alfa.8")
        r = dispositivos.executar(b, "ap_abrir", {"dispositivo": "esp-0000000000A1"})
        self.assertEqual(r["comandoPendente"], "ap_abrir")
        self.assertEqual(dispositivos.retirar_comando("esp-0000000000A1"), "ap_abrir")
        dispositivos.executar(b, "ap_fechar", {"dispositivo": "esp-0000000000A1"})
        self.assertEqual(dispositivos.retirar_comando("esp-0000000000A1"), "ap_fechar")


if __name__ == "__main__":
    unittest.main()
