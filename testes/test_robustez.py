"""
Testes da revisao de robustez (2.0.0-alfa.8): numeracao reiniciada no
Coletor Individual (NVS apagada) sem perder ciclos, ciclo guardado no
aparelho indo para a maquina em que ele estava na hora, contato do aparelho
que nunca desfaz uma adocao, e backup que confere a copia antes de valer.
Pasta temporaria (preparacao do test_backend).

    python -m unittest discover -s testes -v
"""

import os
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_backend import TMP, novo_banco  # noqa: E402
from test_coletor import ID, MESTRA, pedido  # noqa: E402

import backup_banco  # noqa: E402
import dispositivos  # noqa: E402
import receptor_push as rp  # noqa: E402
import setores  # noqa: E402


def ciclo(i, n, dur, fim="2026-12-01 07:09:44"):
    return [i, 1, n, "2026-12-01 07:00:00", fim, dur, ""]


class TesteNumeracaoReiniciada(unittest.TestCase):
    def setUp(self):
        self.b = novo_banco()
        setores.criar(self.b, {"nome": "Costura", "tipoColeta": "unitario"})

    def enviar(self, **kw):
        dados, disp = rp.autenticar(*pedido(**kw), MESTRA)
        return rp.processar(self.b, dados, disp, "10.0.0.5")

    def preparar(self):
        self.enviar()
        dispositivos.adotar(self.b, ID, "costura", 3)
        st, r = self.enviar(ciclos=[ciclo(i, i, 100.0 + i) for i in range(1, 6)], ultimo_id=5)
        self.assertEqual((r["gravados"], r["ack_ate"]), (5, 5))

    def test_reenvio_de_verdade_nao_duplica_nem_muda_a_base(self):
        self.preparar()
        st, r = self.enviar(ciclos=[ciclo(i, i, 100.0 + i) for i in range(1, 6)], ultimo_id=5)
        self.assertEqual((r["gravados"], r["ack_ate"], self.b.total_ciclos("costura")), (0, 5, 5))
        self.assertEqual(self.b.base_origem(ID), 0)

    def test_aparelho_diz_que_recomecou(self):
        """(a) ultimo_id do aparelho menor que o guardado: antes, o ciclo 1
        novo era tomado por repetido e o ack 5 mandava apaga-lo da flash."""
        self.preparar()
        st, r = self.enviar(ciclos=[ciclo(1, 1, 100.0 + 1)], ultimo_id=1)  # ate igual ao antigo id 1
        self.assertEqual((r["gravados"], r["ack_ate"]), (1, 1))
        self.assertEqual(self.b.total_ciclos("costura"), 6)
        self.assertEqual(self.b.base_origem(ID), 5)
        self.assertEqual(self.b.ultimo_id_origem(ID), 6)
        # segue normal depois, e o reenvio do mesmo lote nao duplica
        self.assertEqual(self.enviar(ciclos=[ciclo(1, 1, 101.0)], ultimo_id=1)[1]["gravados"], 0)
        st, r = self.enviar(ciclos=[ciclo(2, 2, 50.0)], ultimo_id=2)
        self.assertEqual((r["gravados"], r["ack_ate"], self.b.total_ciclos("costura")), (1, 2, 7))
        self.assertTrue(any("Numeracao reiniciada" in a["resumo"] for a in self.b.ultimas_alteracoes()))

    def test_recomecou_e_ja_passou_do_guardado(self):
        """(b) sem ultimo_id menor (o aparelho ficou offline e ja passou do
        id antigo): reconhecido pelo conteudo diferente no mesmo id."""
        self.preparar()
        lote = [ciclo(i, i, 30.0 + i) for i in range(1, 9)]
        st, r = self.enviar(ciclos=lote, ultimo_id=8)
        self.assertEqual((r["gravados"], r["ack_ate"]), (8, 8))
        self.assertEqual(self.b.total_ciclos("costura"), 13)

    def test_firmware_sem_ultimo_id_continua_funcionando(self):
        self.enviar()
        dispositivos.adotar(self.b, ID, "costura", 3)
        self.assertEqual(self.enviar(ciclos=[ciclo(7, 1, 10.0)])[1]["ack_ate"], 7)
        self.assertEqual(self.enviar()[1]["ack_ate"], 7)

    def test_base_sobrevive_a_adotar_e_renomear(self):
        self.preparar()
        self.enviar(ciclos=[ciclo(1, 1, 999.0)], ultimo_id=1)
        dispositivos.renomear(self.b, ID, "Overloque 3")
        dispositivos.liberar(self.b, ID)
        dispositivos.adotar(self.b, ID, "costura", 4)
        self.assertEqual(self.b.base_origem(ID), 5)


class TesteMaquinaNaHoraDoCiclo(unittest.TestCase):
    def test_ciclo_guardado_vai_para_a_maquina_de_antes(self):
        b = novo_banco()
        setores.criar(b, {"nome": "Costura", "tipoColeta": "unitario"})
        dados, disp = rp.autenticar(*pedido(), MESTRA)
        rp.processar(b, dados, disp)
        dispositivos.adotar(b, ID, "costura", 1)
        with b._lock, b._conn:  # adocao na maquina 1 em 01/12 06:00, liberado as 08:00
            b._conn.execute("UPDATE dispositivo_atribuicoes SET de = '2026-12-01T06:00:00'")
        dispositivos.liberar(b, ID)
        with b._lock, b._conn:
            b._conn.execute("UPDATE dispositivo_atribuicoes SET ate = '2026-12-01T08:00:00'")
        dispositivos.adotar(b, ID, "costura", 2)  # adotado agora na maquina 2
        dados, disp = rp.autenticar(*pedido(ciclos=[
            ciclo(1, 1, 60.0, "2026-12-01 07:30:00"),  # feito na maquina 1 (guardado sem rede)
            ciclo(2, 2, 60.0, time.strftime("%Y-%m-%d %H:%M:%S")),  # feito agora, na 2
        ]), MESTRA)
        st, r = rp.processar(b, dados, disp)
        self.assertEqual(r["gravados"], 2)
        maquinas = [l.split(",")[0] for l in b.csv_do_setor("costura").splitlines()[1:]]
        self.assertEqual(maquinas, ["1", "2"])


class TesteContatoNaoDesfazAdocao(unittest.TestCase):
    def test_batimento_com_registro_velho(self):
        b = novo_banco()
        setores.criar(b, {"nome": "Costura", "tipoColeta": "unitario"})
        dispositivos.registrar_contato(b, ID, "unitario")
        velho = b.obter_dispositivo
        lido = velho(ID)  # o batimento leu o registro ANTES da adocao...
        dispositivos.adotar(b, ID, "costura", 5)
        b.obter_dispositivo = lambda d, _l=[lido]: (_l.pop() if _l else velho(d))
        try:
            dispositivos.registrar_contato(b, ID, "unitario", "4.0.1", "10.0.0.9", {"rssi": -50})
        finally:
            b.obter_dispositivo = velho
        d = b.obter_dispositivo(ID)  # ...e gravou depois: a adocao continua
        self.assertEqual((d["situacao"], d["maquina"], d["firmware"], d["rssi"]), ("ativo", 5, "4.0.1", -50))


class TesteBackupConferido(unittest.TestCase):
    def test_backup_integro_e_copia_nao_trava(self):
        b = novo_banco()
        b.gravar_ciclo("enfestadeiras", 1, 1, "?", "?", 10.0, "")
        destino = os.path.join(tempfile.mkdtemp(dir=TMP), "copia.db")
        with b._lock:  # gravacao em andamento segurando a trava do app: o backup nao depende dela
            b.fazer_backup(destino)
        conn = sqlite3.connect(destino)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM ciclos").fetchone()[0], 1)
        conn.close()

    def test_copia_com_defeito_nao_vira_backup_nem_apaga_os_antigos(self):
        b = novo_banco()
        pasta = tempfile.mkdtemp(dir=TMP)
        antigos = [f"painel-2026-11-{d:02d}.db" for d in range(1, 21)]
        for nome in antigos:
            open(os.path.join(pasta, nome), "wb").close()
        dir_dados = tempfile.mkdtemp(dir=TMP)
        import banco_dados
        original = banco_dados.verificar_integridade
        banco_dados.verificar_integridade = lambda conn: "*** in database main *** Page 7: btreeInitPage() returns error"
        try:
            backup_banco.fazer_backup_do_dia(b, dir_dados, pasta=pasta)
        finally:
            banco_dados.verificar_integridade = original
        self.assertIn("integridade", backup_banco.status()["erro"])
        self.assertEqual(sorted(os.listdir(pasta)), sorted(antigos))  # nada apagado, nada novo


class TesteAbaSistema(unittest.TestCase):
    """GET /sistema (aba Sistema): numeros do banco pelo resumo_dia e resumo
    da pasta de backups - so leitura."""

    def test_estatisticas_do_banco(self):
        b = novo_banco()
        setores.criar(b, {"nome": "Costura", "tipoColeta": "unitario"})
        for k in range(1, 6):
            b.gravar_ciclo("costura", 1 + k % 2, k, "2026-12-01 07:00:00", "2026-12-01 07:01:00", 60.0, "")
        est = b.estatisticas_sistema()
        costura = next(x for x in est["porSetor"] if x["setor"] == "costura")
        self.assertEqual((costura["ciclos"], costura["maquinas"]), (5, 2))
        self.assertGreater(est["tamanhoBytes"], 0)
        self.assertTrue(est["ultimoCicloEm"])

    def test_detalhes_so_para_este_computador(self):
        from test_backend import servidor
        de_fora = servidor._informacoes_sistema(False)
        self.assertNotIn("computador", de_fora)  # nome do PC e pastas: nunca para outro aparelho
        self.assertNotIn("arquivo", de_fora["backup"])
        self.assertEqual(de_fora["app"]["versao"], servidor.APP_VERSAO)
        for chave in ("banco", "backup", "setores", "coletores", "sincronizacao"):
            self.assertIn(chave, de_fora)
        daqui = servidor._informacoes_sistema(True)
        self.assertIn("pastaDados", daqui["computador"])

    def test_resumo_da_pasta_de_backups(self):
        pasta = tempfile.mkdtemp(dir=TMP)
        for d in (1, 2, 3):
            with open(os.path.join(pasta, f"painel-2026-11-{d:02d}.db"), "wb") as f:
                f.write(b"x" * 100)
        open(os.path.join(pasta, "outro.txt"), "w").close()
        r = backup_banco.resumo_pasta(pasta)
        self.assertEqual((r["quantidade"], r["bytes"]), (3, 300))
        self.assertEqual((r["maisNovo"], r["maisAntigo"]), ("painel-2026-11-03.db", "painel-2026-11-01.db"))


class TesteAvisoDoBackup(unittest.TestCase):
    """Backup em destaque: nivel erro (falhou / integridade), aviso
    (atrasado / copia extra), e a pasta da copia extra pelo painel."""

    def setUp(self):
        self.estado = dict(backup_banco._estado)

    def tearDown(self):
        backup_banco._estado.clear()
        backup_banco._estado.update(self.estado)

    def test_integridade_que_falha_vira_erro_em_destaque(self):
        import banco_dados
        b = novo_banco()
        b.gravar_ciclo("enfestadeiras", 1, 1, "?", "?", 10.0, "")
        original = banco_dados.verificar_integridade
        banco_dados.verificar_integridade = lambda conn: "*** Page 7: btreeInitPage() returns error"
        try:
            backup_banco.fazer_backup_do_dia(b, tempfile.mkdtemp(dir=TMP), pasta=tempfile.mkdtemp(dir=TMP))
        finally:
            banco_dados.verificar_integridade = original
        s = backup_banco.status()
        self.assertEqual((s["nivel"], s["integridade_falhou"], s["falhas_seguidas"]), ("erro", True, 1))
        # o proximo backup bom limpa o erro
        backup_banco.fazer_backup_do_dia(b, tempfile.mkdtemp(dir=TMP), pasta=tempfile.mkdtemp(dir=TMP))
        s = backup_banco.status()
        self.assertEqual((s["nivel"], s["integridade"], s["falhas_seguidas"]), ("ok", "ok", 0))
        self.assertTrue(s["integridade_em"])

    def test_atrasado_vira_aviso(self):
        backup_banco._estado.update({"ultimo_backup": "2026-11-01T03:00:00", "tentativa_em": "2026-12-03T08:00:00",
                                     "erro": "", "erro_extra": "", "integridade": "ok"})
        s = backup_banco.status()
        self.assertEqual((s["atrasado"], s["nivel"]), (True, "aviso"))

    def test_pasta_extra_pelo_painel(self):
        dados = tempfile.mkdtemp(dir=TMP)
        self.assertIn("caminho completo", backup_banco.definir_pasta_extra(dados, "pasta relativa"))
        self.assertIn("outra pasta", backup_banco.definir_pasta_extra(dados, dados))
        extra = os.path.join(tempfile.mkdtemp(dir=TMP), "Backup Painel")
        self.assertEqual(backup_banco.definir_pasta_extra(dados, extra), "")
        self.assertEqual(backup_banco._pasta_extra(dados), extra)
        self.assertTrue(os.path.isdir(extra))
        b = novo_banco()
        backup_banco.fazer_backup_do_dia(b, dados, pasta=tempfile.mkdtemp(dir=TMP))
        self.assertEqual(len(os.listdir(extra)), 1)  # a copia extra foi feita la
        self.assertEqual(backup_banco.definir_pasta_extra(dados, ""), "")  # desligar
        self.assertEqual(backup_banco._pasta_extra(dados), "")


class TesteOrigemUsbNaNuvem(unittest.TestCase):
    """Ciclos da USB com identificacao propria de cada banco na VPS: banco
    novo nao colide com o antigo; banco restaurado de backup troca a
    identificacao dos ids novos; banco que ja existia continua como sempre."""

    def usb(self, b, n):
        for _ in range(n):
            b.gravar_ciclo("enfestadeiras", 1, 1, "2026-12-01 07:00:00", "2026-12-01 07:01:00", 60.0, "")

    def test_banco_novo_tem_identificacao_propria(self):
        b = novo_banco()
        self.usb(b, 1)
        dispositivo, origem = b.origem_usb(1)
        self.assertTrue(dispositivo.startswith("NOTEBOOK-SERIAL-U"))
        self.assertEqual(origem, 1)
        self.assertNotEqual(novo_banco().origem_usb(1)[0], dispositivo)  # reinstalacao: outra

    def test_banco_que_ja_existia_fica_como_sempre(self):
        b = novo_banco()
        self.usb(b, 3)
        with b._lock, b._conn:  # como um banco de antes desta versao
            b._conn.execute("DELETE FROM segredos WHERE chave = 'origem_usb'")
        from banco_dados import BancoDados
        b2 = BancoDados(b.caminho)
        self.assertEqual(b2.origem_usb(2), (None, None))  # a VPS usa NOTEBOOK-SERIAL + id, como antes

    def test_banco_restaurado_troca_a_identificacao_dos_ids_novos(self):
        from banco_dados import BancoDados
        b = novo_banco()
        self.usb(b, 3)
        copia = os.path.join(tempfile.mkdtemp(dir=TMP), "backup.db")
        b.fazer_backup(copia)  # backup com os ids 1..3
        self.usb(b, 2)
        b.registrar_usb_enviados([1, 2, 3, 4, 5])  # a VPS recebeu ate o 5
        antigo4 = b.origem_usb(4)
        enviados = b._arquivo_usb_enviados()
        b._conn.close()
        restaurado = os.path.join(os.path.dirname(enviados), "painel.db")
        for sufixo in ("", "-wal", "-shm"):
            if os.path.exists(restaurado + sufixo):
                os.remove(restaurado + sufixo)
        import shutil
        shutil.copy(copia, restaurado)  # restaurado do backup (mesma pasta de dados)
        r = BancoDados(restaurado)
        self.assertEqual(r.origem_usb(2), b.origem_usb(2))  # os que ja estavam la: iguais
        self.usb(r, 1)  # novo id 4
        self.assertNotEqual(r.origem_usb(4), antigo4)
        self.assertTrue(any("voltou no tempo" in a["resumo"] for a in r.ultimas_alteracoes()))
        # na VPS os dois "id 4" ficam guardados
        vps = novo_banco()
        for dispositivo, origem in (antigo4, r.origem_usb(4)):
            self.assertTrue(vps.gravar_ciclo_remoto("enfestadeiras", dispositivo, origem, 1, 1, "?", "?", 60.0, ""))


class TesteRedeDoEnv(unittest.TestCase):
    """Nomes e IP de rede vem do .env (gerar_segredos.py -> segredos_app.json
    "rede"); o padrao so vale sem o arquivo."""

    def test_le_do_arquivo_e_cai_no_padrao(self):
        import json
        import monitor_wifi
        original = monitor_wifi.ARQUIVO_CHAVE_APP
        arq = os.path.join(tempfile.mkdtemp(dir=TMP), "segredos_app.json")
        try:
            monitor_wifi.ARQUIVO_CHAVE_APP = arq
            with open(arq, "w", encoding="utf-8") as f:
                json.dump({"rede": {"painel_nome_rede": "producao", "esp32_nome_rede": "coletivo",
                                    "esp32_ap_ip": "10.9.8.1"}}, f)
            self.assertEqual(monitor_wifi.enderecos_padrao(), ("10.9.8.1", "coletivo.local"))
            self.assertEqual(monitor_wifi.prefixo_rede_propria(), "10.9.8.")
            self.assertEqual(monitor_wifi.rede_app()["painel_nome_rede"], "producao")
            os.remove(arq)  # sem o arquivo (VPS, testes): o padrao
            self.assertEqual(monitor_wifi.rede_app(), monitor_wifi.REDE_PADRAO)
        finally:
            monitor_wifi.ARQUIVO_CHAVE_APP = original


if __name__ == "__main__":
    unittest.main()
