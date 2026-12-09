"""
Atualizacao dos Coletores Individuais em ondas (2.0.0-alfa.10):
canario de 2, ondas de 10, parada automatica e prazos. Banco temporario;
os aparelhos sao registros simulados (sem ESP32 real).

    python -m unittest testes.test_campanha_ota -v
"""

import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco  # noqa: E402

import campanha_ota as co  # noqa: E402

T0 = datetime(2026, 12, 3, 9, 0, 0)
META = {"versao": "4.0.0-alfa.5", "sha256": "ab" * 32}


def aparelho(n, firmware="4.0.0-alfa.4", situacao="ativo", contato=T0, boots=7, **saude):
    return {"dispositivo": f"esp-{n:012X}", "perfil": "unitario", "situacao": situacao, "setor": "costura",
            "maquina": n, "firmware": firmware, "ultimo_contato": contato.isoformat(timespec="seconds"),
            "saude": {"boots": boots, **saude}}


class Base(unittest.TestCase):
    def setUp(self):
        co.esquecer_cache()
        self.b = novo_banco()

    def tearDown(self):
        co.esquecer_cache()

    def envio(self, reg, t):
        reg = {**reg, "ultimo_contato": t.isoformat(timespec="seconds")}
        return co.no_envio(self.b, reg, t)

    def instalar(self, reg, t):
        """O aparelho voltou na versao nova (reiniciou: boots + 1)."""
        novo = {**reg, "firmware": META["versao"], "saude": {"boots": reg["saude"]["boots"] + 1, "ota_pendente": True}}
        self.envio(novo, t)
        return novo


class TesteOndas(Base):
    def test_canario_depois_ondas_ate_concluir(self):
        aps = [aparelho(i) for i in range(1, 6)]
        c = co.iniciar(self.b, META, aps, agora=T0)
        self.assertEqual([len(o) for o in c["ondas"]], [2, 3])
        t = T0 + timedelta(seconds=10)
        # so os 2 do teste recebem o pedido
        self.assertTrue(self.envio(aps[0], t))
        self.assertTrue(self.envio(aps[1], t))
        self.assertFalse(self.envio(aps[2], t))
        novos = [self.instalar(a, t + timedelta(minutes=2)) for a in aps[:2]]
        # confirmado, mas ainda nos 10 min de conferencia: a onda 2 nao abre
        confirmados = [{**n, "saude": {"boots": n["saude"]["boots"]}} for n in novos]
        for n in confirmados:
            self.envio(n, t + timedelta(minutes=5))
        self.assertFalse(self.envio(aps[2], t + timedelta(minutes=5)))
        for n in confirmados:
            self.envio(n, t + timedelta(minutes=13))
        s = co.situacao(self.b, agora=t + timedelta(minutes=13))
        self.assertEqual((s["onda"], s["contagem"]["ok"]), (1, 2))
        self.assertTrue(self.envio(aps[2], t + timedelta(minutes=13)))  # agora a onda 2
        t2 = t + timedelta(minutes=14)
        for a in aps[2:]:
            self.envio(a, t2)
            n = self.instalar(a, t2 + timedelta(minutes=1))
            self.envio({**n, "saude": {"boots": n["saude"]["boots"]}}, t2 + timedelta(minutes=12))
        s = co.situacao(self.b, agora=t2 + timedelta(minutes=12))
        self.assertEqual((s["estado"], s["contagem"]["ok"]), ("concluida", 5))

    def test_sem_sinal_e_bloqueado_ficam_de_fora(self):
        aps = [aparelho(1), aparelho(2, contato=T0 - timedelta(hours=2)), aparelho(3, situacao="bloqueado"),
               aparelho(4, firmware=META["versao"])]
        c = co.iniciar(self.b, META, aps, agora=T0)
        self.assertEqual(list(c["aparelhos"]), [aps[0]["dispositivo"]])
        self.assertEqual(c["fora"], [aps[1]["dispositivo"]])

    def test_nao_comeca_duas_nem_sem_firmware(self):
        with self.assertRaises(co.ErroCampanha):
            co.iniciar(self.b, None, [aparelho(1)], agora=T0)
        co.iniciar(self.b, META, [aparelho(1)], agora=T0)
        with self.assertRaises(co.ErroCampanha):
            co.iniciar(self.b, META, [aparelho(1)], agora=T0)

    def test_estado_sobrevive_a_reiniciar_o_app(self):
        co.iniciar(self.b, META, [aparelho(1), aparelho(2)], agora=T0)
        co.esquecer_cache()
        self.assertTrue(co.em_andamento(self.b))


class TesteParadaAutomatica(Base):
    def test_reiniciou_na_versao_antiga_para_tudo(self):
        aps = [aparelho(i) for i in range(1, 6)]
        co.iniciar(self.b, META, aps, agora=T0)
        t = T0 + timedelta(seconds=10)
        self.envio(aps[0], t)  # referencia (boots 7) e recebe o "ota"
        voltou = {**aps[0], "saude": {"boots": 9, "ota_voltou": True}}  # a nova falhou: voltou sozinho
        self.assertFalse(self.envio(voltou, t + timedelta(minutes=3)))
        s = co.situacao(self.b, agora=t + timedelta(minutes=3))
        self.assertEqual(s["estado"], "parada")
        self.assertIn("voltou", s["aparelhos"][aps[0]["dispositivo"]]["erro"])
        self.assertFalse(self.envio(aps[1], t + timedelta(minutes=3)))  # parada: ninguem mais recebe
        co.continuar(self.b, agora=t + timedelta(minutes=4))
        s = co.situacao(self.b, agora=t + timedelta(minutes=4))
        self.assertEqual((s["estado"], s["aparelhos"][aps[0]["dispositivo"]]["etapa"]), ("andando", "pulado"))
        self.assertTrue(self.envio(aps[1], t + timedelta(minutes=4)))

    def test_erro_informado_pelo_firmware(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a, aparelho(2)], agora=T0)
        self.envio(a, T0)
        self.envio({**a, "saude": {"boots": 7, "ota": "SHA-256 nao confere - atualizacao descartada"}}, T0 + timedelta(minutes=1))
        self.assertEqual(co.situacao(self.b)["estado"], "parada")

    def test_voltou_de_antes_da_campanha_nao_conta(self):
        a = aparelho(1, ota_voltou=True)  # falhou numa atualizacao antiga
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        self.envio(a, T0 + timedelta(minutes=1))
        self.assertEqual(co.situacao(self.b, agora=T0 + timedelta(minutes=1))["estado"], "andando")

    def test_maquina_ligada_espera_mais(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        adiada = {**a, "saude": {"boots": 7, "ota": "adiada: maquina ligada"}}
        self.assertTrue(self.envio(adiada, T0 + timedelta(minutes=20)))  # segue pedindo
        self.assertEqual(co.situacao(self.b, agora=T0 + timedelta(minutes=20))["estado"], "andando")
        self.envio(adiada, T0 + timedelta(minutes=76))
        self.assertEqual(co.situacao(self.b, agora=T0 + timedelta(minutes=76))["estado"], "parada")

    def test_sem_atualizar_no_prazo(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        self.envio(a, T0 + timedelta(minutes=16))
        self.assertIn("não atualizou", co.situacao(self.b, agora=T0 + timedelta(minutes=16))["motivo"])

    def test_sumiu_depois_do_pedido(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        s = co.situacao(self.b, [a], agora=T0 + timedelta(minutes=16))  # sem envio desde T0
        self.assertEqual(s["estado"], "parada")
        self.assertIn("sem sinal", s["motivo"])

    def test_voltou_depois_de_instalar(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        self.instalar(a, T0 + timedelta(minutes=2))
        self.envio({**a, "saude": {"boots": 9}}, T0 + timedelta(minutes=4))  # de volta na antiga
        self.assertIn("voltou para a versão", co.situacao(self.b, agora=T0 + timedelta(minutes=4))["motivo"])

    def test_encerrar(self):
        co.iniciar(self.b, META, [aparelho(1)], agora=T0)
        co.encerrar(self.b)
        self.assertFalse(co.em_andamento(self.b))


class TesteRevisaoAlfa13(Base):
    """Casos da revisao da alfa.12 (corrigidos na 2.0.0-alfa.13)."""

    def test_texto_antigo_de_voltou_nao_para(self):
        # o firmware repete "voltou para esta versao (a nova falhou)" em todo boot
        a = aparelho(1, ota_voltou=True, ota="voltou para esta versao (a nova falhou)")
        outro = aparelho(2)
        co.iniciar(self.b, META, [a, outro], agora=T0)
        regs = [a, outro]  # registros do banco (contato em T0), lidos pelo painel a cada 10 s
        co.situacao(self.b, regs, agora=T0 + timedelta(seconds=5))
        co.situacao(self.b, regs, agora=T0 + timedelta(seconds=15))
        self.assertTrue(self.envio(a, T0 + timedelta(seconds=20)))  # recebe o "ota"
        self.envio(a, T0 + timedelta(seconds=30))  # mesmo texto antigo depois da entrega
        self.assertEqual(co.situacao(self.b, agora=T0 + timedelta(seconds=30))["estado"], "andando")

    def test_erro_de_tentativa_anterior_so_conta_depois_da_entrega(self):
        a = aparelho(1, ota="download falhou (HTTP 404)")  # de um "Atualizar" individual antigo
        co.iniciar(self.b, META, [a], agora=T0)
        reg = {**a, "ultimo_contato": T0.isoformat(timespec="seconds")}
        co.situacao(self.b, [reg], agora=T0 + timedelta(seconds=10))
        co.situacao(self.b, [reg], agora=T0 + timedelta(seconds=20))
        self.assertEqual(co.situacao(self.b, agora=T0 + timedelta(seconds=20))["estado"], "andando")
        self.assertTrue(self.envio(a, T0 + timedelta(seconds=30)))
        self.envio(a, T0 + timedelta(seconds=40))  # a nova tentativa falhou do mesmo jeito
        self.assertIn("download falhou", co.situacao(self.b, agora=T0 + timedelta(seconds=40))["motivo"])

    def test_falha_ao_ativar_e_erro(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        self.envio({**a, "saude": {"boots": 7, "ota": "falha ao ativar o firmware (erro 9)"}}, T0 + timedelta(seconds=20))
        self.assertIn("falha ao ativar", co.situacao(self.b, agora=T0 + timedelta(seconds=20))["motivo"])

    def test_parada_nao_vence_prazo_e_continuar_nao_pula(self):
        x, y = aparelho(1), aparelho(2)
        co.iniciar(self.b, META, [x, y], agora=T0)
        self.envio(x, T0)
        self.envio(y, T0)
        co.parar(self.b, agora=T0 + timedelta(minutes=1))
        self.assertFalse(self.envio(y, T0 + timedelta(minutes=20)))  # parada: sem "ota" e sem prazo
        co.continuar(self.b, agora=T0 + timedelta(minutes=21))
        s = co.situacao(self.b, agora=T0 + timedelta(minutes=21))
        etapas = {d: a["etapa"] for d, a in s["aparelhos"].items()}
        self.assertEqual(etapas, {x["dispositivo"]: "pedido", y["dispositivo"]: "pedido"})
        self.assertTrue(self.envio(y, T0 + timedelta(minutes=22)))

    def test_instalou_durante_a_parada_conta(self):
        a, b = aparelho(1), aparelho(2)
        co.iniciar(self.b, META, [a, b], agora=T0)
        self.envio(a, T0)
        co.parar(self.b, agora=T0 + timedelta(minutes=1))
        self.instalar(a, T0 + timedelta(minutes=2))
        s = co.situacao(self.b, agora=T0 + timedelta(minutes=2))
        self.assertEqual(s["aparelhos"][a["dispositivo"]]["etapa"], "confirmando")

    def test_reinicio_antes_da_entrega_nao_para(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        reg = {**a, "ultimo_contato": T0.isoformat(timespec="seconds")}
        co.situacao(self.b, [reg], agora=T0)  # registro do banco, antes de qualquer entrega
        reiniciado = {**a, "saude": {"boots": 8}}  # queda de energia da maquina
        self.assertTrue(self.envio(reiniciado, T0 + timedelta(seconds=30)))
        self.envio(reiniciado, T0 + timedelta(seconds=40))
        self.assertEqual(co.situacao(self.b, agora=T0 + timedelta(seconds=40))["estado"], "andando")

    def test_reinicio_esperando_a_maquina_parar_nao_para(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        self.envio({**a, "saude": {"boots": 7, "ota": "adiada: maquina ligada"}}, T0 + timedelta(minutes=1))
        self.assertTrue(self.envio({**a, "saude": {"boots": 8}}, T0 + timedelta(minutes=5)))  # energia
        s = co.situacao(self.b, agora=T0 + timedelta(minutes=5))
        self.assertEqual((s["estado"], s["aparelhos"][a["dispositivo"]]["etapa"]), ("andando", "adiada"))

    def test_reinicio_depois_da_entrega_para(self):
        a = aparelho(1)
        co.iniciar(self.b, META, [a], agora=T0)
        self.envio(a, T0)
        self.envio({**a, "saude": {"boots": 8}}, T0 + timedelta(minutes=2))
        self.assertIn("reiniciou", co.situacao(self.b, agora=T0 + timedelta(minutes=2))["motivo"])

    def test_situacao_devolve_copia(self):
        co.iniciar(self.b, META, [aparelho(1)], agora=T0)
        s = co.situacao(self.b, agora=T0)
        next(iter(s["aparelhos"].values()))["etapa"] = "mexido"
        self.assertNotIn("mexido", [a["etapa"] for a in co.situacao(self.b, agora=T0)["aparelhos"].values()])


if __name__ == "__main__":
    unittest.main()
