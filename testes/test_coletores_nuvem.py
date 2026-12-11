"""
2.0.0-alfa.30: caminho duplo dos Coletores Individuais (o coletor envia ao
notebook E a VPS) - docs/plano-comunicacao-redundante.md.

  - o notebook monta o cadastro (chaves so dos ativos, nunca a mestra);
  - a VPS aplica o cadastro (situacao, maquina, atribuicoes, base dos ids,
    contato mais recente) e arquiva quem saiu;
  - a VPS so aceita coletores do cadastro, sem a mestra, sem comandos, com a
    base dos ids do notebook (o mesmo ciclo tem a mesma chave nos dois lados:
    o historico que o notebook repassa nao duplica);
  - o enviador do notebook manda quando muda e aguenta VPS antiga.

Bancos temporarios (preparacao do test_backend).
"""

import json
import os
import sys
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco  # noqa: E402
from test_coletor import MESTRA, Cab  # noqa: E402

import coletores_nuvem as cn  # noqa: E402
import dispositivos  # noqa: E402
import nuvem  # noqa: E402
import receptor_push as rp  # noqa: E402
import setores  # noqa: E402

A, B, C = "esp-24A1B2C3D4E1", "esp-24A1B2C3D4E2", "esp-24A1B2C3D4E3"


def pedido(dispositivo, chave, ciclos=None, ts=None):
    corpo = json.dumps({"v": 2, "dispositivo": dispositivo, "firmware": "4.0.0-alfa.10", "perfil": "unitario", "seq": 1,
                        "ciclos": ciclos or [], "estado": [{"canal": 1, "ligado": True, "segundos": 30}],
                        "saude": {"rssi": -61}}).encode()
    ts = int(time.time()) if ts is None else ts
    return Cab({"X-Ts": str(ts), "X-Assinatura": rp.assinar(chave, ts, corpo)}), corpo


def ciclo(i, n=None):
    return [i, 1, n or i, f"2026-12-11 07:{i % 60:02d}:00", f"2026-12-11 07:{i % 60:02d}:30", 30.0, ""]


class Base(unittest.TestCase):
    def setUp(self):
        self.note, self.vps = novo_banco(), novo_banco()
        for b in (self.note, self.vps):
            setores.criar(b, {"nome": "Jacquard", "tipoColeta": "unitario"})
        for ident, maq in ((A, 1), (B, 2)):
            dispositivos.registrar_contato(self.note, ident, "unitario", "4.0.0-alfa.9", "192.168.15.10", {"rssi": -60})
            dispositivos.adotar(self.note, ident, "jacquard", maq)
        dispositivos.registrar_contato(self.note, C, "unitario", "4.0.0-alfa.9", "192.168.15.12", {})
        dispositivos.adotar(self.note, C, "jacquard", 3)
        dispositivos.liberar(self.note, C)  # reserva
        self.chave_a = rp.chave_do_aparelho(MESTRA, A)

    def sincronizar(self):
        corpo = json.loads(json.dumps(cn.cadastro_para_vps(self.note, MESTRA), default=str))  # como vai pela rede
        return cn.receber_cadastro(self.vps, corpo)

    def na_vps(self, cab, corpo):
        dados, ident = rp.autenticar(cab, corpo, "", chave_guardada=lambda i: cn.chaves_vps(self.vps, i))
        return rp.processar(self.vps, dados, ident, "203.0.113.5", nuvem=True)


class TesteCadastro(Base):
    def test_notebook_manda_so_individuais_e_chaves_so_dos_ativos(self):
        corpo = cn.cadastro_para_vps(self.note, MESTRA)
        por_id = {c["dispositivo"]: c for c in corpo["coletores"]}
        self.assertEqual(set(por_id), {A, B, C})
        self.assertEqual(por_id[A]["chaves"], [self.chave_a])
        self.assertNotIn("chaves", por_id[C])  # reserva: sem chave na VPS
        self.assertNotIn(MESTRA, json.dumps(corpo))  # a mestra nunca sai do notebook
        self.assertEqual((por_id[A]["setor"], por_id[A]["maquina"]), ("jacquard", 1))
        self.assertTrue(por_id[A]["atribuicoes"])

    def test_vps_aplica_e_arquiva_quem_saiu(self):
        r = self.sincronizar()
        self.assertEqual((r["coletores"], r["comChave"]), (3, 2))
        d = self.vps.obter_dispositivo(A)
        self.assertEqual((d["situacao"], d["setor"], d["maquina"]), ("ativo", "jacquard", 1))
        self.assertEqual(self.vps.obter_dispositivo(C)["situacao"], "reserva")
        self.assertEqual(cn.chaves_vps(self.vps, A), [self.chave_a])
        self.assertEqual(cn.chaves_vps(self.vps, C), [])
        self.assertEqual(len(self.vps.atribuicoes(dispositivo=A)), 1)
        # B arquivado no notebook (liberado e tirado da lista): sai da VPS e perde a chave
        dispositivos.liberar(self.note, B)
        d = self.note.obter_dispositivo(B)
        self.note.atualizar_contato(B, "unitario", "2026-01-01T00:00:00", d["firmware"], d["ip"], d["rssi"], d["bssid"], d["saude"])
        dispositivos.arquivar(self.note, B)
        self.sincronizar()
        self.assertEqual(self.vps.obter_dispositivo(B)["situacao"], dispositivos.ARQUIVADO)
        self.assertEqual(cn.chaves_vps(self.vps, B), [])

    def test_contato_mais_recente_e_base_do_notebook(self):
        self.note.definir_base_origem(A, 700)
        self.sincronizar()
        self.assertEqual(self.vps.base_origem(A), 700)
        visto = datetime.fromisoformat(self.vps.obter_dispositivo(A)["ultimo_contato"])
        self.assertLess(abs((datetime.now() - visto).total_seconds()), 10)
        # contato direto na VPS mais novo que o do notebook: fica o da VPS
        futuro = (datetime.now() + timedelta(minutes=5)).isoformat(timespec="seconds")
        d = self.vps.obter_dispositivo(A)
        self.vps.atualizar_contato(A, "unitario", futuro, d["firmware"], d["ip"], d["rssi"], d["bssid"], d["saude"])
        self.sincronizar()
        self.assertEqual(self.vps.obter_dispositivo(A)["ultimo_contato"], futuro)

    def test_cadastro_invalido_nao_grava_nada(self):
        for corpo in ({"coletores": "x"}, {"coletores": [{"dispositivo": "AA"}]},
                      {"coletores": [{"dispositivo": A, "situacao": "ativo", "setor": "jacquard", "maquina": 99}]},
                      {"coletores": [{"dispositivo": "704BCA02D640-01FCB9D1", "situacao": "ativo"}]}):
            with self.subTest(corpo), self.assertRaises(ValueError):
                cn.receber_cadastro(self.vps, corpo)
        self.assertIsNone(self.vps.obter_dispositivo(A))


class TesteRecebimentoNaVps(Base):
    def test_desconhecido_nao_e_aceito_e_nao_segura_a_memoria(self):
        cab, corpo = pedido(A, self.chave_a, [ciclo(1)])
        with self.assertRaises(rp.ErroColetor) as e:  # sem cadastro: nenhuma chave confere
            self.na_vps(cab, corpo)
        self.assertEqual(e.exception.status, 401)
        self.sincronizar()
        self.vps.salvar_segredo(cn.SEGREDO_CHAVES, json.dumps({A: [self.chave_a]}))
        self.vps.obter_dispositivo(A)
        d = self.vps.obter_dispositivo(A)
        d["situacao"] = dispositivos.ARQUIVADO
        self.vps.salvar_dispositivo(d)
        status, r = self.na_vps(cab, corpo)
        self.assertEqual((status, r["ack_ate"], r.get("desconhecido")), (200, 0, True))

    def test_grava_com_a_base_do_notebook_sem_comando_e_sem_duplicar(self):
        self.note.definir_base_origem(A, 100)
        self.sincronizar()
        dispositivos.pedir_comando(self.note, A, "identificar")
        cab, corpo = pedido(A, self.chave_a, [ciclo(1), ciclo(2)])
        status, r = self.na_vps(cab, corpo)
        self.assertEqual((status, r["adotado"], r["ack_ate"], r["gravados"], r["comando"]), (200, True, 2, 2, None))
        self.assertTrue(r["nuvem"])
        # mesmos ciclos pelo notebook (envio ao notebook + historico repassado): nada duplica na VPS
        dados, ident = rp.autenticar(*pedido(A, self.chave_a, [ciclo(1), ciclo(2)]), MESTRA)
        status_n, r_n = rp.processar(self.note, dados, ident, "192.168.15.10")
        self.assertEqual(r_n["gravados"], 2)
        linhas = [[c["id"], c["maquina"], c["ciclo"], c["inicio_ms"], c["fim_ms"], c["duracao_s"], c["obs"], c["gravado_em"],
                   c["dispositivo"], c["origem_id"]] for c in self.note.ciclos_para_nuvem("jacquard", 0, 500)]  # como o EnviadorConfig
        self.assertEqual({l[9] for l in linhas}, {101, 102})
        r_h = nuvem.receber_historico(self.vps, self.vps_dir(), {"setor": "jacquard", "ciclos": linhas}, "enfestadeiras")
        self.assertEqual(r_h["gravados"], 0)
        self.assertEqual(self.vps.total_ciclos("jacquard"), 2)
        # estado ao vivo tambem chega pela VPS
        vivo = self.vps.obter_estado_ao_vivo("jacquard")
        self.assertTrue((vivo.get(1) or vivo.get("1"))["ligado"])

    def test_reserva_na_vps_nao_grava(self):
        self.sincronizar()
        chave_c = rp.chave_do_aparelho(MESTRA, C)
        self.vps.salvar_segredo(cn.SEGREDO_CHAVES, json.dumps({C: [chave_c]}))
        status, r = self.na_vps(*pedido(C, chave_c, [ciclo(1)]))
        self.assertEqual((status, r["adotado"], r["ack_ate"]), (200, False, 0))

    def test_sem_mestra_e_sem_chaves_fica_desligado(self):
        cab, corpo = pedido(A, self.chave_a)
        with self.assertRaises(rp.ErroColetor) as e:
            rp.autenticar(cab, corpo, "")
        self.assertEqual(e.exception.status, 503)

    # -- auxiliares
    def _ciclos(self, banco, ident):
        with banco._lock:
            return [dict(l) for l in banco._conn.execute("SELECT * FROM ciclos WHERE dispositivo = ? ORDER BY origem_id", (ident,))]

    def vps_dir(self):
        import tempfile
        return tempfile.mkdtemp()


class TesteEnviador(Base):
    def test_manda_quando_muda_e_aguenta_vps_antiga(self):
        import tempfile
        env = nuvem.EnviadorConfig(self.note, tempfile.mkdtemp(), "enfestadeiras")
        enviados = []

        class Resp:
            def __init__(self, corpo): self.corpo = corpo
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(self.corpo).encode()

        def abrir(req, timeout=0):
            enviados.append(json.loads(req.data.decode()))
            return Resp(cn.receber_cadastro(self.vps, enviados[-1]))

        cfg = {"url": "https://vps.exemplo", "chave": "k"}
        with mock.patch.object(nuvem, "config_nuvem_app", return_value=cfg), \
             mock.patch.object(nuvem.urllib.request, "urlopen", side_effect=abrir), \
             mock.patch("receptor_push.chave_mestra", return_value=MESTRA):
            self.assertTrue(env.enviar_coletores())
            self.assertFalse(env.enviar_coletores())  # nada mudou (e nao passou o intervalo)
            env._coletores_proximo = 0
            self.assertFalse(env.enviar_coletores())  # passou o intervalo, mas nada mudou
            dispositivos.renomear(self.note, A, "COLETOR 1")
            env._coletores_proximo = 0
            self.assertTrue(env.enviar_coletores())
            self.assertEqual(self.vps.obter_dispositivo(A)["apelido"], "COLETOR 1")
            self.assertEqual(env.status()["coletores"]["comChave"], 2)

            erro404 = nuvem.HTTPError("https://vps.exemplo/api/nuvem/coletores", 404, "nao", {}, None)
            with mock.patch.object(nuvem.urllib.request, "urlopen", side_effect=erro404):
                self.assertTrue(env.enviar_coletores(forcar=True) is False)
            self.assertIn("versão antiga", env.status()["coletores"]["erro"])
            self.assertGreater(env._coletores_proximo - time.monotonic(), 1000)


if __name__ == "__main__":
    unittest.main()


class TesteFirmwareCaminhoDuplo(unittest.TestCase):
    """4.0.0-alfa.10: o Coletor Individual envia tambem direto a VPS."""
    RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def ler(self, *partes):
        with open(os.path.join(self.RAIZ, *partes), encoding="utf-8") as f:
            return f.read()

    def test_mesmo_certificado_raiz_do_coletor_coletivo(self):
        self.assertEqual(self.ler("firmware", "coletor_individual", "certificados.h"),
                         self.ler("firmware", "coletor_coletivo", "certificados.h"))

    def test_envio_a_vps_seguro(self):
        ino = self.ler("firmware", "coletor_individual", "coletor_individual.ino")
        corpo = ino[ino.index("int enviarLoteNuvem("):ino.index("void tarefaNuvem(")]
        self.assertIn("setCACert(NUVEM_CA)", ino)          # HTTPS conferido pelo certificado raiz
        self.assertNotIn("setInsecure", ino)                # nunca modo inseguro
        self.assertIn("servidorAssinou(resposta, ts)", corpo)  # ack da VPS so com a resposta assinada
        self.assertIn('p.putUInt("nuvem"', corpo)          # cursor proprio da VPS
        self.assertNotIn('putUInt("apagado"', corpo)        # a VPS nunca mexe no cursor do servidor local
        self.assertIn("montarCorpo(corpo, aguardandoHora, true)", corpo)
