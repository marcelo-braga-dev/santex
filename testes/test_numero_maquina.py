"""
2.2.1: numero da maquina na linha de producao (ex.: a maquina 1 do cadastro
e a 38 da linha). So visual: o id da maquina (coluna "maquina") nunca muda,
e e ele que os ciclos, os coletores e os relatorios usam.

Banco temporario.
"""

import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import novo_banco  # noqa: E402

import nuvem  # noqa: E402
import setores  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TesteNumero(unittest.TestCase):
    def setUp(self):
        self.b = novo_banco()
        setores.criar(self.b, {"nome": "Jacquard", "tipoColeta": "unitario"})

    def test_gravar_manter_e_apagar(self):
        self.b.salvar_maquina("jacquard", 1, "Tear", 0, numero="38")
        self.assertEqual(self.b.obter_maquinas("jacquard")["1"]["numero"], "38")
        self.b.salvar_maquina("jacquard", 1, "Tear novo", 0)  # numero=None: mantem
        self.assertEqual(self.b.obter_maquinas("jacquard")["1"], {"nome": "Tear novo", "metrosPorMin": 0, "numero": "38"})
        self.b.salvar_maquina("jacquard", 1, "Tear novo", 0, numero="")  # "" apaga: volta a mostrar o id
        self.assertNotIn("numero", self.b.obter_maquinas("jacquard")["1"])

    def test_painel_salva_e_o_id_nao_muda(self):
        nuvem.aplicar_config(self.b, {"setor": "jacquard", "maquinas": {"1": {"nome": "Tear A", "metrosPorMin": 0, "numero": "  38  A "}}}, "jacquard")
        maq = self.b.obter_maquinas("jacquard")
        self.assertEqual(list(maq), ["1"])  # o cadastro continua sendo a maquina 1
        self.assertEqual(maq["1"]["numero"], "38 A")
        nuvem.aplicar_config(self.b, {"setor": "jacquard", "maquinas": {"1": {"nome": "Tear B", "metrosPorMin": 0}}}, "jacquard")
        self.assertEqual(self.b.obter_maquinas("jacquard")["1"]["numero"], "38 A")  # painel antigo (sem o campo): mantem

    def test_sincroniza_com_a_vps(self):
        self.b.salvar_maquina("jacquard", 2, "Tear", 0, numero="41")
        itens = nuvem.itens_atuais(self.b)
        chave = next(k for k in itens if k.endswith("maquina:2"))
        self.assertEqual(itens[chave]["numero"], "41")
        vps = novo_banco()
        setores.criar(vps, {"nome": "Jacquard", "tipoColeta": "unitario"})
        nuvem.gravar_item(vps, "jacquard", chave, itens[chave])
        self.assertEqual(vps.obter_maquinas("jacquard")["2"]["numero"], "41")
        self.assertIn("nº 41", nuvem.resumo_item(chave, itens[chave]))

    def test_quadradinhos_da_fabrica_levam_o_numero(self):
        import servidor
        self.b.salvar_maquina("jacquard", 1, "Tear", 0, numero="38")
        with mock.patch.object(servidor, "banco", self.b), mock.patch.object(servidor, "esta_rodando", return_value=False):
            r = servidor._resumo_fabrica(datetime.now().replace(hour=10, minute=0, second=0, microsecond=0))
        jac = next(s for s in r["setores"] if s["setor"] == "jacquard")
        self.assertEqual((jac["estados"][0]["n"], jac["estados"][0]["numero"]), (1, "38"))

    def test_painel_mostra_o_numero(self):
        with open(os.path.join(RAIZ, "painel", "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn('data-campo="numero">${escaparHtml(numeroMaquina(id))}', html)
        self.assertNotIn("MACHINE_IDS.indexOf(id) + 1", html)  # nada mais de numero sequencial
        with open(os.path.join(RAIZ, "painel", "js", "setores.js"), encoding="utf-8") as f:
            self.assertIn('id="stm-numero-${n}"', f.read())


if __name__ == "__main__":
    unittest.main()
