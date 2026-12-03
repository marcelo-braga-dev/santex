"""
Backup automatico do banco (painel.db) - uma copia por dia, sem ninguem
precisar lembrar.

  - Pasta: backup/ na raiz do projeto (fora do git e do .exe), como
    backup/painel-AAAA-MM-DD.db - copia consistente feita pela API de backup
    do SQLite, segura com o app gravando ao mesmo tempo. Quem escolhe a pasta
    e app/caminhos.py (dir_backup); sem a pasta do projeto no PC, vale
    dados/backups. Para outra pasta: "pasta" no dados/backup.json.
  - Rotacao: ficam os 14 backups diarios mais recentes e, alem deles, o
    primeiro backup de cada mes dos ultimos 12 meses.
  - Copia extra (recomendado - protege contra perda/defeito do notebook):
    crie dados/backup.json com a pasta de destino, por exemplo uma pasta do
    OneDrive ou da rede:
        {"pasta_extra": "C:\\\\Users\\\\voce\\\\OneDrive\\\\Backup Painel"}
    A mesma rotacao vale para essa pasta.

O app (app/servidor.py) chama iniciar() ao abrir: faz o backup do dia logo
na abertura (se ainda nao houver) e confere de hora em hora.
"""

import json
import os
import re
import shutil
import threading
from datetime import date, datetime

PASTA_BACKUPS = "backups"
ARQUIVO_CONFIG = "backup.json"
MANTER_DIARIOS = 14
MANTER_MENSAIS = 12
INTERVALO_VERIFICACAO_S = 3600
ATRASO_MAX_H = 26  # sem backup novo ha mais que isso (app aberto): aviso no painel
_NOME = re.compile(r"^painel-(\d{4})-(\d{2})-(\d{2})\.db$")

_estado = {"ultimo_backup": "", "arquivo": "", "erro": "", "pasta_extra": "", "erro_extra": "",
           "integridade": "", "integridade_em": "", "tentativa_em": "", "falhas_seguidas": 0}
_trava = threading.Lock()
_backup_em_andamento = threading.Lock()


def _horas_desde(iso):
    try:
        return (datetime.now() - datetime.fromisoformat(iso)).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def status():
    """Situacao do backup para o painel (GET /sincronizacao -> "backup").
    2.0.0-alfa.9: "nivel" (ok | aviso | erro) e "atrasado" para o aviso em
    destaque - erro = o backup falhou ou o banco nao passou na verificacao de
    integridade; aviso = backup atrasado ou a copia extra falhou."""
    with _trava:
        s = dict(_estado)
    horas = _horas_desde(s["ultimo_backup"])
    s["atrasado"] = bool(s["tentativa_em"]) and (horas is None or horas > ATRASO_MAX_H)
    s["integridade_falhou"] = bool(s["integridade"]) and s["integridade"] != "ok"
    s["nivel"] = ("erro" if s["erro"] or s["integridade_falhou"] else
                  "aviso" if s["atrasado"] or s["erro_extra"] else "ok")
    return s


def resumo_pasta(pasta):
    """{quantidade, bytes, maisNovo, maisAntigo} dos backups guardados (aba Sistema)."""
    lista = _backups_em(pasta)
    total = 0
    for _data, nome in lista:
        try:
            total += os.path.getsize(os.path.join(pasta, nome))
        except OSError:
            pass
    return {"quantidade": len(lista), "bytes": total,
            "maisNovo": lista[0][1] if lista else "", "maisAntigo": lista[-1][1] if lista else ""}


def _config(dir_dados, chave):
    try:
        with open(os.path.join(dir_dados, ARQUIVO_CONFIG), "r", encoding="utf-8") as arquivo:
            config = json.load(arquivo)
    except (OSError, ValueError):
        return ""
    valor = config.get(chave) if isinstance(config, dict) else ""
    return os.path.expandvars(str(valor).strip()) if valor else ""


def _pasta_extra(dir_dados):
    return _config(dir_dados, "pasta_extra")


def definir_pasta_extra(dir_dados, pasta):
    """Grava a pasta da copia extra no dados/backup.json (vazio = sem copia
    extra). Confere antes se a pasta existe (ou pode ser criada) e aceita
    gravacao. Devolve "" (ok) ou a mensagem de erro."""
    pasta = str(pasta or "").strip().strip('"')
    if pasta:
        if not os.path.isabs(os.path.expandvars(pasta)):
            return r"Informe o caminho completo da pasta (ex.: D:\Backup Painel ou \\servidor\pasta)."
        destino = os.path.expandvars(pasta)
        if os.path.normcase(os.path.abspath(destino)) == os.path.normcase(os.path.abspath(dir_dados)):
            return "A cópia extra precisa ficar em outra pasta (de preferência em outro disco, no OneDrive ou na rede)."
        try:
            os.makedirs(destino, exist_ok=True)
            teste = os.path.join(destino, ".teste-painel")
            with open(teste, "w", encoding="utf-8") as arquivo:
                arquivo.write("ok")
            os.remove(teste)
        except OSError as erro:
            return f"Não consegui gravar nessa pasta ({erro.strerror or erro})."
    caminho = os.path.join(dir_dados, ARQUIVO_CONFIG)
    try:
        with open(caminho, "r", encoding="utf-8") as arquivo:
            config = json.load(arquivo)
        if not isinstance(config, dict):
            config = {}
    except (OSError, ValueError):
        config = {}
    if pasta:
        config["pasta_extra"] = pasta
    else:
        config.pop("pasta_extra", None)
    try:
        os.makedirs(dir_dados, exist_ok=True)
        with open(caminho + ".tmp", "w", encoding="utf-8") as arquivo:
            json.dump(config, arquivo, ensure_ascii=False, indent=2)
        os.replace(caminho + ".tmp", caminho)
    except OSError as erro:
        return f"Não consegui gravar a configuração ({erro.strerror or erro})."
    with _trava:
        _estado.update({"pasta_extra": os.path.expandvars(pasta) if pasta else "", "erro_extra": ""})
    return ""


def _backups_em(pasta):
    """[(data, nome)] dos backups da pasta, do mais novo para o mais antigo."""
    try:
        nomes = os.listdir(pasta)
    except OSError:
        return []
    saida = []
    for nome in nomes:
        m = _NOME.match(nome)
        if m:
            try:
                saida.append((date(int(m.group(1)), int(m.group(2)), int(m.group(3))), nome))
            except ValueError:
                continue
    return sorted(saida, reverse=True)


def _rotacionar(pasta):
    backups = _backups_em(pasta)
    manter = {nome for _, nome in backups[:MANTER_DIARIOS]}
    primeiro_do_mes = {}
    for dia, nome in backups:  # do mais novo ao mais antigo: o ultimo visto e o primeiro do mes
        primeiro_do_mes[(dia.year, dia.month)] = nome
    for mes in sorted(primeiro_do_mes, reverse=True)[:MANTER_MENSAIS]:
        manter.add(primeiro_do_mes[mes])
    for _, nome in backups:
        if nome not in manter:
            try:
                os.remove(os.path.join(pasta, nome))
            except OSError:
                pass


def fazer_backup_do_dia(banco, dir_dados, forcar=False, pasta=None):
    """Faz o backup de hoje se ainda nao existir (ou sempre, com forcar).
    pasta: onde gravar (padrao dados/backups; "pasta" no backup.json tem
    prioridade). Nunca levanta excecao - o erro fica em status()."""
    with _backup_em_andamento:  # thread do dia e o botao "Fazer backup agora" nunca juntos
        _fazer_backup_do_dia(banco, dir_dados, forcar, pasta)


def _fazer_backup_do_dia(banco, dir_dados, forcar, pasta):
    hoje = date.today()
    nome = f"painel-{hoje.isoformat()}.db"
    pasta = _config(dir_dados, "pasta") or pasta or os.path.join(dir_dados, PASTA_BACKUPS)
    destino = os.path.join(pasta, nome)
    agora = datetime.now().isoformat(timespec="seconds")
    with _trava:
        _estado["tentativa_em"] = agora
    try:
        fez_copia = forcar or not os.path.isfile(destino)
        if fez_copia:
            banco.fazer_backup(destino)  # so vira o arquivo do dia se passar no quick_check
        _rotacionar(pasta)
        with _trava:
            _estado.update({"ultimo_backup": datetime.fromtimestamp(os.path.getmtime(destino)).isoformat(timespec="seconds"),
                            "arquivo": destino, "erro": "", "falhas_seguidas": 0, "integridade": "ok"})
            if fez_copia or not _estado["integridade_em"]:
                _estado["integridade_em"] = agora if fez_copia else _estado["ultimo_backup"]
    except Exception as erro:  # noqa: BLE001 - disco cheio, sem permissao...
        texto = f"{type(erro).__name__}: {erro}"
        with _trava:
            _estado["erro"] = texto
            _estado["falhas_seguidas"] += 1
            if "integridade" in texto:  # o banco em uso nao passou no quick_check
                _estado.update({"integridade": texto, "integridade_em": agora})
        return

    extra = _pasta_extra(dir_dados)
    with _trava:
        _estado["pasta_extra"] = extra
    if not extra:
        return
    try:
        os.makedirs(extra, exist_ok=True)
        alvo = os.path.join(extra, nome)
        if forcar or not os.path.isfile(alvo):
            shutil.copy2(destino, alvo + ".tmp")
            os.replace(alvo + ".tmp", alvo)
        _rotacionar(extra)
        with _trava:
            _estado["erro_extra"] = ""
    except Exception as erro:  # noqa: BLE001 - pasta de rede fora do ar, etc.
        with _trava:
            _estado["erro_extra"] = f"{type(erro).__name__}: {erro}"


def iniciar(banco, dir_dados, pasta=None, parar_evento=None):
    """Thread que faz o backup do dia na abertura e confere de hora em hora."""
    parar_evento = parar_evento or threading.Event()

    def laco():
        while not parar_evento.is_set():
            fazer_backup_do_dia(banco, dir_dados, pasta=pasta)
            parar_evento.wait(INTERVALO_VERIFICACAO_S)

    thread = threading.Thread(target=laco, name="backup-banco", daemon=True)
    thread.start()
    return parar_evento
