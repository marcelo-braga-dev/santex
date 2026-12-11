"""2.0.0-alfa.29: pagina Coletores do painel (estrutura do HTML).

Tudo sobre os coletores fica numa pagina so (view-coletores): lista,
diagnostico do Coletor Coletivo, gravar/cadastrar, firmware e redes Wi-Fi.
Estes testes conferem que nada voltou a ficar espalhado e que os ids que
o JS usa continuam existindo.
"""
import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ler(*partes):
    with open(os.path.join(RAIZ, *partes), encoding="utf-8") as f:
        return f.read()


def bloco(html, inicio, fim):
    i = html.index(inicio)
    return html[i:html.index(fim, i)]


class TestePaginaColetores(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = ler("painel", "index.html")
        cls.js_disp = ler("painel", "js", "dispositivos.js")
        cls.view = bloco(cls.html, '<section class="view" id="view-coletores"', "VIEW: TURNOS")
        cls.cfg = bloco(cls.html, '<div class="cfg-grade" id="cfg-grade">', 'id="view-coletores"')

    def test_secoes_na_pagina(self):
        for col, ident in [("lista", "cfg-dispositivos"), ("gravar", "cfg-coletor-novo"), ("firmware", "cfg-firmware"),
                           ("redes", "cfg-redes-wifi"), ("coletivo", "col-coletivo")]:
            tag = re.search(rf'<section [^>]*\bid="{ident}"[^>]*>', self.view)
            self.assertIsNotNone(tag, ident)
            self.assertIn(f'data-col="{col}"', tag.group(0))
            self.assertIn(f'data-col-aba="{col}"', self.view)

    def test_nada_de_coletor_nas_configuracoes(self):
        for ident in ["cfg-dispositivos", "cfg-coletor-novo", "cfg-firmware", "cfg-redes-wifi", "cfg-sis-coletores"]:
            self.assertNotIn(f'id="{ident}"', self.cfg, ident)

    def test_tela_antiga_do_controlador_saiu(self):
        self.assertNotIn('id="view-esp"', self.html)
        self.assertIn('if (nome === "esp") { nome = "coletores"', self.html)  # link antigo e ultima tela gravada
        self.assertIn('"coletores"', bloco(self.html, "const VIEWS = [", "];"))

    def test_diagnostico_do_coletivo_dentro_da_pagina(self):
        for ident in ["esp-saude", "esp-grid", "esp-conexao-panel", "origem-select", "fw-arquivo", "fw-enviar"]:
            self.assertIn(f'id="{ident}"', self.view, ident)

    def test_menu_e_rodape(self):
        self.assertIn('data-abrir="coletores"', self.html)
        self.assertIn("ABRIR_POPUP.coletores", self.html)
        self.assertIn('id="coleta-setor"', self.html)
        self.assertIn("body.setor-individual .reading-control", self.html)

    def test_ids_usados_pelo_js_existem(self):
        # ids fixos que o dispositivos.js procura (os criados por ele mesmo ficam de fora)
        usados = set(re.findall(r'\$\("([a-z][\w-]*)"\)', self.js_disp))
        criados = set(re.findall(r'id="([a-z][\w-]*)"', self.js_disp))
        # campos dos formularios montados com prefixo: id="${pre}-setor" (dvu-, dvw-, dv-)
        sufixos = set(re.findall(r'id="\$\{pre\}-([\w-]+)"', self.js_disp))
        criados |= {f"{p}-{x}" for p in ("dv", "dvu", "dvw") for x in sufixos}
        criados |= set(re.findall(r'seletorReserva\("([\w-]+)"', self.js_disp))  # 2.2.0: campo da rede reserva
        faltando = sorted(i for i in usados - criados if f'id="{i}"' not in self.html)
        self.assertEqual(faltando, [])


if __name__ == "__main__":
    unittest.main()
