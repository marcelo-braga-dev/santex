"""
Visao geral para muitas maquinas (2.0.0-alfa.11): linha / celula de cada
maquina (coluna nova, sincronizada) e o resumo da visao Fabrica (GET
/fabrica). Banco temporario; nada de ESP32 real.

    python -m unittest testes.test_visao_fabrica -v
"""

import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco, servidor  # noqa: E402

import nuvem  # noqa: E402
import setores  # noqa: E402


class TesteLinhaDaMaquina(unittest.TestCase):
    def setUp(self):
        self.b = novo_banco()
        setores.criar(self.b, {"nome": "Costura", "tipoColeta": "unitario"})

    def test_salva_mantem_e_limpa(self):
        nuvem.aplicar_config(self.b, {"setor": "costura", "maquinas": {"1": {"nome": "Reta 1", "metrosPorMin": 0, "grupo": "  Linha   1 "}}}, "costura")
        self.assertEqual(self.b.obter_maquinas("costura")["1"]["grupo"], "Linha 1")
        # painel antigo (sem "grupo"): mantem
        nuvem.aplicar_config(self.b, {"setor": "costura", "maquinas": {"1": {"nome": "Reta 1b", "metrosPorMin": 0}}}, "costura")
        self.assertEqual(self.b.obter_maquinas("costura")["1"], {"nome": "Reta 1b", "metrosPorMin": 0, "grupo": "Linha 1"})
        # vazio: tira do grupo
        nuvem.aplicar_config(self.b, {"setor": "costura", "maquinas": {"1": {"nome": "Reta 1b", "metrosPorMin": 0, "grupo": ""}}}, "costura")
        self.assertNotIn("grupo", self.b.obter_maquinas("costura")["1"])

    def test_vai_e_volta_na_sincronizacao(self):
        nuvem.aplicar_config(self.b, {"setor": "costura", "maquinas": {"2": {"nome": "Overlock", "metrosPorMin": 1, "grupo": "Célula A"}}}, "costura")
        item = nuvem.itens_atuais(self.b)["costura/maquina:2"]
        self.assertEqual(item["grupo"], "Célula A")
        outro = novo_banco()
        setores.criar(outro, {"nome": "Costura", "tipoColeta": "unitario"})
        nuvem.gravar_item(outro, None, "costura/maquina:2", item)
        self.assertEqual(outro.obter_maquinas("costura")["2"]["grupo"], "Célula A")
        # o item e a maquina inteira: sem "grupo" = saiu do grupo do outro lado
        nuvem.gravar_item(outro, None, "costura/maquina:2", {"nome": "Overlock", "metrosPorMin": 1})
        self.assertNotIn("grupo", outro.obter_maquinas("costura")["2"])
        self.assertIn("Célula A", nuvem.resumo_item("costura/maquina:2", item))


class TesteTurnoDecorrido(unittest.TestCase):
    T = [{"nome": "T1", "inicio": "06:00", "fim": "14:00"}, {"nome": "T2", "inicio": "14:00", "fim": "22:00"}]

    def test_meio_do_primeiro_turno(self):
        self.assertEqual(servidor._turno_decorrido_hoje_s(self.T, datetime(2026, 12, 3, 10, 0)), 4 * 3600)

    def test_antes_e_depois(self):
        self.assertEqual(servidor._turno_decorrido_hoje_s(self.T, datetime(2026, 12, 3, 5, 0)), 0)
        self.assertEqual(servidor._turno_decorrido_hoje_s(self.T, datetime(2026, 12, 3, 23, 0)), 16 * 3600)

    def test_turno_da_noite_conta_o_trecho_de_hoje(self):
        noite = [{"nome": "N", "inicio": "22:00", "fim": "06:00"}]
        self.assertEqual(servidor._turno_decorrido_hoje_s(noite, datetime(2026, 12, 3, 3, 0)), 3 * 3600)
        self.assertEqual(servidor._turno_decorrido_hoje_s(noite, datetime(2026, 12, 3, 23, 0)), 7 * 3600)

    def test_horario_diferente_no_dia(self):
        # 03/12/2026 e quinta (4): sai as 12:00
        t = [{"nome": "T1", "inicio": "06:00", "fim": "14:00", "dias": {"4": {"inicio": "06:00", "fim": "12:00"}}}]
        self.assertEqual(servidor._turno_decorrido_hoje_s(t, datetime(2026, 12, 3, 13, 0)), 6 * 3600)


class TesteResumoFabrica(unittest.TestCase):
    def test_um_cartao_por_setor_ativo(self):
        b = novo_banco()
        setores.criar(b, {"nome": "Costura", "tipoColeta": "unitario"})
        b.salvar_turnos("costura", [{"nome": "T1", "inicio": "06:00", "fim": "14:00"}])
        for n in (1, 2, 3):
            b.salvar_maquina("costura", n, f"Reta {n}", 0)
        b.gravar_ciclo("costura", 1, 1, "2026-12-03 07:00:00", "2026-12-03 08:00:00", 3600.0, "")
        b.atualizar_estado_ao_vivo("costura", 1, False, "2026-12-03T08:00:00")
        b.atualizar_estado_ao_vivo("costura", 2, True, "2026-12-03T09:00:00")
        with mock.patch.object(servidor, "banco", b), mock.patch.object(servidor, "esta_rodando", return_value=False):
            r = servidor._resumo_fabrica(datetime.now().replace(hour=10, minute=0, second=0, microsecond=0))
        costura = next(s for s in r["setores"] if s["setor"] == "costura")
        self.assertEqual((costura["maquinas"], costura["paradas"], costura["semSinal"]), (3, 1, 1))
        self.assertEqual(costura["turnoHojeS"], 4 * 3600)
        self.assertIsNotNone(costura["usoTurnosPct"])
        self.assertLessEqual(costura["usoTurnosPct"], 100)
        legado = next(s for s in r["setores"] if s["setor"] == servidor.SETOR_PADRAO)
        self.assertFalse(legado["aoVivo"])  # leitura do Coletor Central parada: nada de "sem sinal" falso
        # 2.2.1: a situacao de cada maquina (quadradinhos dos cartoes de setor)
        self.assertEqual(len(costura["estados"]), 3)
        self.assertEqual(sorted(m["e"] for m in costura["estados"]).count("parada"), 1)
        self.assertTrue(all(m["e"] is None for m in legado["estados"]))


if __name__ == "__main__":
    unittest.main()
