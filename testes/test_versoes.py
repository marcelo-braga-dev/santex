"""
Coerencia das versoes (docs/versionamento.md): o numero no codigo, a entrada
do topo do CHANGELOG e a tabela de componentes precisam bater - um lancamento
com um deles esquecido falha aqui.
"""
import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ler(*partes):
    with open(os.path.join(RAIZ, *partes), encoding="utf-8") as f:
        return f.read()


def versao(arquivo, padrao):
    achou = re.search(padrao, ler(*arquivo.split("/")), re.M)
    assert achou, f"versao nao encontrada em {arquivo}"
    return achou.group(1)


APP = versao("app/servidor.py", r'^APP_VERSAO = "([^"]+)"')
INDIVIDUAL = versao("firmware/coletor_individual/coletor_individual.ino", r'FIRMWARE_VERSAO = "([^"]+)"')
COLETIVO = versao("firmware/coletor_coletivo/coletor_coletivo.ino", r'FIRMWARE_VERSAO = "([^"]+)"')
SEMVER = re.compile(r"^\d+\.\d+\.\d+(-(alfa|beta|rc)\.\d+)?$")


class TesteVersoes(unittest.TestCase):
    def test_formato_semver(self):
        for v in (APP, INDIVIDUAL, COLETIVO):
            self.assertRegex(v, SEMVER)

    def test_changelog_comeca_pela_versao_do_app(self):
        topo = re.search(r"^## (\S+)", ler("CHANGELOG.md"), re.M).group(1)
        self.assertEqual(topo, APP)

    def test_versao_final_coerente_com_a_tabela_de_versionamento(self):
        if "-" in APP:  # pre-versao: a tabela so muda no lancamento
            self.skipTest("pre-versao")
        doc = ler("docs", "versionamento.md")
        self.assertIn(f"| **{APP}** |", doc)
        self.assertIn(f"| **{INDIVIDUAL}** |", doc)
        self.assertIn(f"| **{COLETIVO}** |", doc)
        self.assertIn(f"| {APP} | {INDIVIDUAL} | {COLETIVO} |", doc)
        self.assertTrue(os.path.exists(os.path.join(RAIZ, "docs", f"lancamento-{APP}.md"))
                        or not APP.endswith(".0"), "versao MAIOR/MENOR sem notas de lancamento")
        self.assertIn(f"produção {APP}", ler("CLAUDE.md"))


if __name__ == "__main__":
    unittest.main()
