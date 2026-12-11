"""
Cadastro de dispositivos (coletores ESP32) - 2.0, fase 2.

Ciclo de vida de um aparelho:

    novo  --adotar(setor, maquina)-->  ativo  --liberar-->  reserva
      |                                  |                     |
      +--------- bloquear -------------> bloqueado <-----------+
                                         (desbloquear -> novo)

- Um aparelho NOVO aparece sozinho no primeiro contato (o servidor so o
  registra depois de conferir a assinatura - ver /api/v2/coletor, 2.3). Ele
  nao grava ciclos ate ser adotado: os ciclos ficam guardados no ESP32.
- ADOTAR liga o aparelho a uma maquina de um setor. Uma maquina tem no
  maximo um aparelho ativo.
- TROCAR (aparelho queimado): o reserva assume a maquina do antigo, que
  vira reserva. Tudo fica em dispositivo_atribuicoes.
- Setor e maquina sao gravados em cada ciclo NA CHEGADA: trocar ou mudar um
  aparelho de lugar nunca altera o historico.

Perfis: "multi" (o ESP32 das Enfestadeiras, firmware 3.x, 4 maquinas - o
setor vem do aparelho, nao de uma maquina) e "unitario" (firmware 4.0, uma
maquina por aparelho).
"""

import re
import threading
import time
from collections import deque
from datetime import datetime

PERFIS = ("multi", "unitario")
SITUACOES = ("novo", "ativo", "reserva", "bloqueado")
SEM_SINAL_S = 30  # sem contato ha mais que isso: "sem sinal" (nao "parada")
MAX_NOVOS = 200  # protecao: aparelhos novos (nao adotados) guardados de uma vez
# unitario: "esp-" + MAC (12 hex); multi (firmware 3.x): "<MAC>-<serie>"
_RE_UNITARIO = re.compile(r"^esp-[0-9A-F]{12}$")
_RE_MULTI = re.compile(r"^[0-9A-F]{12}-[0-9A-F]{8}$")


class ErroDispositivo(ValueError):
    """Pedido invalido - a mensagem vai para o painel como esta."""


# 2.0.0-alfa.8: uma mudanca de cadastro por vez (duas adocoes simultaneas na
# mesma maquina passavam as duas pela conferencia "maquina livre"). RLock:
# trocar() chama liberar() e adotar().
_trava_cadastro = threading.RLock()


def _em_fila(funcao):
    def envolvida(*args, **kwargs):
        with _trava_cadastro:
            return funcao(*args, **kwargs)
    envolvida.__name__, envolvida.__doc__ = funcao.__name__, funcao.__doc__
    return envolvida


def _agora():
    return datetime.now().isoformat(timespec="seconds")


def etiqueta(dispositivo, outros=()):
    """Codigo do coletor COMO O PAINEL MOSTRA (2.0.0-alfa.22): CI-XXX / CC-XXX (3
    ultimos digitos); 6 se outro coletor de outros terminar igual. Internamente
    (firmware, banco, registro, rede de socorro) a etiqueta continua com 6."""
    def partes(d):
        t = str(d or "")
        return ("CI-", t[4:].upper()) if _RE_UNITARIO.match(t) else ("CC-", t.split("-")[-1].upper())
    prefixo, cauda = partes(dispositivo)
    repetida = any(o != dispositivo and partes(o)[0] == prefixo and partes(o)[1][-3:] == cauda[-3:] for o in outros)
    return prefixo + (cauda[-6:] if repetida else cauda[-3:])


def normalizar_id(dispositivo):
    """Id em maiusculas (o prefixo "esp-" fica minusculo); None se invalido."""
    texto = str(dispositivo or "").strip()
    if texto[:4].lower() == "esp-":
        texto = "esp-" + texto[4:].upper()
        return texto if _RE_UNITARIO.match(texto) else None
    texto = texto.upper()
    return texto if _RE_MULTI.match(texto) else None


def _serie(dispositivo):
    return dispositivo.rsplit("-", 1)[-1] if _RE_MULTI.match(dispositivo or "") else None


def _exigir(banco, dispositivo):
    d = banco.obter_dispositivo(normalizar_id(dispositivo) or "")
    if d is None:
        raise ErroDispositivo("Aparelho não encontrado.")
    return d


def sem_sinal(d, agora=None):
    """True se o aparelho nao fala ha mais de SEM_SINAL_S (ou nunca falou)."""
    try:
        visto = datetime.fromisoformat(d.get("ultimo_contato") or "")
    except ValueError:
        return True
    return ((agora or datetime.now()) - visto).total_seconds() > SEM_SINAL_S


# -- 2.0.0-alfa.12: sinal Wi-Fi dos ultimos 10 min (so na memoria) ----------
JANELA_RSSI_S = 600
_rssi = {}  # dispositivo -> deque[(segundos, rssi)]
_trava_rssi = threading.Lock()


def anotar_rssi(dispositivo, rssi, agora_s=None):
    if not isinstance(rssi, int) or isinstance(rssi, bool) or not -120 <= rssi < 0:
        return
    agora_s = time.time() if agora_s is None else agora_s
    with _trava_rssi:
        fila = _rssi.setdefault(dispositivo, deque(maxlen=400))
        fila.append((agora_s, rssi))


def esquecer_rssi():
    """Testes: comeca sem historico de sinal."""
    with _trava_rssi:
        _rssi.clear()


def rssi_medio(dispositivo, agora_s=None):
    """(media, amostras) do RSSI nos ultimos 10 min; (None, 0) sem amostras."""
    agora_s = time.time() if agora_s is None else agora_s
    with _trava_rssi:
        fila = _rssi.get(dispositivo)
        if not fila:
            return None, 0
        while fila and agora_s - fila[0][0] > JANELA_RSSI_S:
            fila.popleft()
        valores = [r for _, r in fila]
    return (round(sum(valores) / len(valores)), len(valores)) if valores else (None, 0)


def registrar_contato(banco, dispositivo, perfil, firmware=None, ip=None, saude=None):
    """Chamado a cada contato de um aparelho JA AUTENTICADO. Cria o registro
    "novo" se ele nao existir; atualiza ultimo contato e saude. Devolve o
    registro, ou None se o id for invalido ou o limite de novos estourar.

    multi (firmware 3.x): o mesmo controlador ja apareceu com a parte do MAC
    diferente (mesma serie) - o registro existente com a mesma serie e
    reaproveitado, nunca duplicado."""
    dispositivo = normalizar_id(dispositivo)
    if dispositivo is None or perfil not in PERFIS:
        return None
    d = banco.obter_dispositivo(dispositivo)
    if d is None and perfil == "multi":
        serie = _serie(dispositivo)
        d = next((x for x in banco.listar_dispositivos() if x["perfil"] == "multi" and _serie(x["dispositivo"]) == serie), None)
    if d is None:
        if sum(1 for x in banco.listar_dispositivos() if x["situacao"] == "novo") >= MAX_NOVOS:
            return None
        d = {"dispositivo": dispositivo, "perfil": perfil, "situacao": "novo", "apelido": "", "config_rev": 0}
    novo = "criado_em" not in d
    saude = saude if isinstance(saude, dict) else {}
    anotar_rssi(d["dispositivo"], saude.get("rssi"))
    d.update(perfil=perfil, ultimo_contato=_agora(),
             firmware=str(firmware)[:20] if firmware else d.get("firmware"),
             ip=str(ip)[:45] if ip else d.get("ip"),
             rssi=saude.get("rssi") if isinstance(saude.get("rssi"), int) else d.get("rssi"),
             bssid=str(saude["bssid"])[:17] if saude.get("bssid") else d.get("bssid"),
             saude={k: v for k, v in saude.items() if isinstance(v, (int, float, str, bool))} or d.get("saude") or {})
    if novo:
        banco.salvar_dispositivo(d)
    else:  # 2.0.0-alfa.8: so o contato - nunca desfaz uma adocao feita no mesmo instante
        banco.atualizar_contato(d["dispositivo"], d["perfil"], d["ultimo_contato"], d["firmware"], d["ip"],
                                d["rssi"], d["bssid"], d["saude"])
    if d.get("situacao") == ARQUIVADO:  # 2.0.0-alfa.14: tirado da lista, mas deu sinal: volta como "novo"
        with _trava_cadastro:
            atual = banco.obter_dispositivo(d["dispositivo"])
            if atual and atual["situacao"] == ARQUIVADO:
                atual["situacao"] = "novo"
                banco.salvar_dispositivo(atual)
    return banco.obter_dispositivo(d["dispositivo"])


def registrar_multi(banco, dispositivo, setor, firmware=None, ip=None, saude=None):
    """O ESP32 multi das Enfestadeiras (firmware 3.x): na primeira vez entra
    ja como ativo no setor dele (era assim antes da 2.0 - nao precisa de
    adocao). Nunca levanta excecao: e chamado no caminho da leitura de
    producao, que nao pode parar por causa do cadastro."""
    try:
        d = registrar_contato(banco, dispositivo, "multi", firmware=firmware, ip=ip, saude=saude)
        if d and d["situacao"] == "novo":
            with _trava_cadastro:
                d = banco.obter_dispositivo(d["dispositivo"]) or d
                # 2.1.0: com outro Coletivo ativo, o novo fica "novo" (instalar pelo painel)
                if d["situacao"] == "novo" and not coletivos_ativos(banco, exceto=d["dispositivo"]):
                    d.update(situacao="ativo", setor=setor, maquina=None, adotado_em=_agora())
                    banco.salvar_dispositivo(d)
        return d
    except Exception:  # noqa: BLE001 - cadastro nunca derruba a leitura
        return None


# ---------------------------------------------------------------------------
# 2.1.0: Coletor Coletivo com o mesmo ciclo de vida do Individual
# (docs/plano-dois-firmwares.md). O setor do Coletivo vem do cadastro (antes:
# sempre as Enfestadeiras). O notebook ainda le UM Coletivo por vez (etapa 2
# do plano): instalar um Coletivo deixa os outros como reserva.
# ---------------------------------------------------------------------------
MAQUINA_COLETIVO = 0  # na atribuicao (coluna NOT NULL): o Coletivo inteiro, nao uma maquina


def coletivos_ativos(banco, exceto=None):
    return [d for d in banco.listar_dispositivos()
            if d["perfil"] == "multi" and d["situacao"] == "ativo" and d["dispositivo"] != exceto]


def setor_para_ler(banco, dispositivo, padrao):
    """Em que setor gravar o que este Coletivo mandou, ou None = nao ler esta
    placa (reserva, bloqueada, removida, ou nova com outro Coletivo ativo -
    uma placa antiga ainda ligada nunca "rouba" a leitura da nova)."""
    try:
        d = banco.obter_dispositivo(normalizar_id(dispositivo) or dispositivo)
    except Exception:  # noqa: BLE001 - cadastro nunca derruba a leitura
        return padrao
    if d and d.get("perfil") == "multi":
        if d["situacao"] == "ativo":
            return d.get("setor") or padrao
        if d["situacao"] != "novo":
            return None
    return None if coletivos_ativos(banco, exceto=dispositivo) else padrao


@_em_fila
def instalar_coletivo(banco, dispositivo, setor, autor=""):
    """Poe um Coletor Coletivo (multi) num setor de tipo "multi". Os outros
    Coletivos ativos viram reserva (o historico deles fica). Devolve
    (registro, [ids que viraram reserva])."""
    d = banco.obter_dispositivo(normalizar_id(dispositivo) or str(dispositivo or ""))
    if d is None:
        d = registrar_contato(banco, dispositivo, "multi")
    if d is None or d["perfil"] != "multi":
        raise ErroDispositivo("Esse aparelho não é um Coletor Coletivo.")
    if d["situacao"] == "bloqueado":
        raise ErroDispositivo("Coletor bloqueado: desbloqueie antes.")
    s = banco.obter_setor(str(setor or ""))
    if s is None:
        raise ErroDispositivo("Setor não encontrado.")
    if s.get("tipoColeta") != "multi":
        raise ErroDispositivo(f"O setor {s['nome']} é de Coletores Individuais: escolha um setor de Coletor Coletivo "
                              "ou mude o tipo de coleta dele em Setores e máquinas.")
    quando = _agora()
    antigos = []
    for o in coletivos_ativos(banco, exceto=d["dispositivo"]):
        banco.fechar_atribuicao(o["dispositivo"], quando)
        o.update(situacao="reserva", setor=None, maquina=None)
        banco.salvar_dispositivo(o)
        antigos.append(o["dispositivo"])
    if d["situacao"] == "ativo":
        if d.get("setor") == s["setor"]:
            return banco.obter_dispositivo(d["dispositivo"]), antigos
        banco.fechar_atribuicao(d["dispositivo"], quando)
    d.update(situacao="ativo", setor=s["setor"], maquina=None, adotado_em=quando)
    banco.salvar_dispositivo(d)
    banco.abrir_atribuicao(d["dispositivo"], s["setor"], MAQUINA_COLETIVO, quando, autor)
    return banco.obter_dispositivo(d["dispositivo"]), antigos


def aguardando_aprovacao(banco, dispositivo):
    """O aparelho se cadastrou sozinho (chave criada por ele) e ninguem aprovou."""
    try:
        c = banco.chaves_do_aparelho(dispositivo)
    except Exception:  # noqa: BLE001 - banco sem a tabela (nao deve acontecer)
        return False
    return bool(c and c.get("pendente"))


@_em_fila
def aprovar(banco, dispositivo, autor=""):
    """Aceita a chave que o aparelho criou (cadastro sem USB). Adotar ja
    aprova; isto serve para um aparelho em uso que pediu chave nova (NVS
    apagada, placa regravada)."""
    d = _exigir(banco, dispositivo)
    if not banco.aprovar_chave(d["dispositivo"], _agora()):
        raise ErroDispositivo("Esse aparelho não está aguardando aprovação.")
    return banco.obter_dispositivo(d["dispositivo"])


@_em_fila
def adotar(banco, dispositivo, setor, maquina, autor=""):
    """Liga um aparelho unitario (novo ou reserva) a uma maquina do setor. Se
    ele se cadastrou sozinho (pelo celular), adotar tambem aprova a chave dele."""
    d = _exigir(banco, dispositivo)
    if d["perfil"] != "unitario":
        raise ErroDispositivo("Só aparelhos de uma máquina (unitário) são adotados por máquina.")
    if d["situacao"] == "bloqueado":
        raise ErroDispositivo("Aparelho bloqueado: desbloqueie antes.")
    if d["situacao"] == "ativo":
        raise ErroDispositivo("Aparelho já adotado: use trocar ou liberar.")
    s = banco.obter_setor(str(setor or ""))
    if s is None:
        raise ErroDispositivo("Setor não encontrado.")
    try:
        maquina = int(maquina)
    except (TypeError, ValueError):
        raise ErroDispositivo("Máquina inválida.") from None
    if not 1 <= maquina <= 64:
        raise ErroDispositivo("Máquina de 1 a 64.")
    ocupante = banco.dispositivo_da_maquina(s["setor"], maquina)
    if ocupante is not None:
        raise ErroDispositivo(f"A máquina {maquina} já tem o aparelho {ocupante['dispositivo']}: use trocar.")
    quando = _agora()
    d.update(situacao="ativo", setor=s["setor"], maquina=maquina, adotado_em=quando)
    banco.salvar_dispositivo(d)
    banco.abrir_atribuicao(d["dispositivo"], s["setor"], maquina, quando, autor)
    banco.aprovar_chave(d["dispositivo"], _agora())  # cadastrado pelo celular: adotar = aprovar
    return banco.obter_dispositivo(d["dispositivo"])


@_em_fila
def liberar(banco, dispositivo, autor=""):
    """Tira o aparelho da maquina (vira reserva). O historico fica."""
    d = _exigir(banco, dispositivo)
    if d["situacao"] != "ativo":  # 2.1.0: Coletivo tambem (sai do setor)
        raise ErroDispositivo("Só um coletor em uso pode ser liberado.")
    banco.fechar_atribuicao(d["dispositivo"], _agora())
    d.update(situacao="reserva", setor=None, maquina=None)
    banco.salvar_dispositivo(d)
    return banco.obter_dispositivo(d["dispositivo"])


ARQUIVADO = "arquivado"


@_em_fila
def arquivar(banco, dispositivo, autor=""):
    """2.0.0-alfa.14: "Remover da lista" - placa de bancada ou que saiu da
    fabrica: some do painel. Nada e apagado (o registro e a numeracao dos
    ciclos ficam); se ela der sinal de novo, volta sozinha como "novo".
    So novo ou reserva, e sem sinal (quem esta enviando nao some)."""
    d = _exigir(banco, dispositivo)
    if d["situacao"] not in ("novo", "reserva"):  # 2.1.0: Coletivo tambem
        raise ErroDispositivo("Só um coletor novo ou reserva sai da lista (em uso: libere antes).")
    if not sem_sinal(d, datetime.now()):
        raise ErroDispositivo("Esse coletor está enviando agora: desligue-o antes de tirar da lista.")
    d.update(situacao=ARQUIVADO, setor=None, maquina=None)
    banco.salvar_dispositivo(d)
    return banco.obter_dispositivo(d["dispositivo"])


@_em_fila
def trocar(banco, antigo, novo, autor=""):
    """O aparelho "novo" (novo ou reserva) assume a maquina do "antigo"."""
    a = _exigir(banco, antigo)
    if a["situacao"] != "ativo" or a["perfil"] != "unitario":
        raise ErroDispositivo("O aparelho a substituir precisa estar adotado numa máquina.")
    n = _exigir(banco, novo)
    if n["dispositivo"] == a["dispositivo"]:
        raise ErroDispositivo("Escolha outro aparelho.")
    if n["perfil"] != "unitario" or n["situacao"] not in ("novo", "reserva"):
        raise ErroDispositivo("O aparelho que assume precisa ser novo ou reserva.")
    setor, maquina = a["setor"], a["maquina"]
    liberar(banco, a["dispositivo"], autor)
    return adotar(banco, n["dispositivo"], setor, maquina, autor)


@_em_fila
def bloquear(banco, dispositivo, autor=""):
    """Bloqueado: o servidor recusa tudo dele (aparelho perdido ou roubado).
    Se estava numa maquina, ela fica livre."""
    d = _exigir(banco, dispositivo)
    if d["situacao"] == "ativo" and d["perfil"] == "unitario":
        banco.fechar_atribuicao(d["dispositivo"], _agora())
    d.update(situacao="bloqueado", setor=None if d["perfil"] == "unitario" else d["setor"],
             maquina=None)
    banco.salvar_dispositivo(d)
    return banco.obter_dispositivo(d["dispositivo"])


@_em_fila
def desbloquear(banco, dispositivo, autor=""):
    d = _exigir(banco, dispositivo)
    if d["situacao"] != "bloqueado":
        raise ErroDispositivo("O aparelho não está bloqueado.")
    d.update(situacao="ativo" if d["perfil"] == "multi" and d["setor"] else "novo")
    banco.salvar_dispositivo(d)
    return banco.obter_dispositivo(d["dispositivo"])


@_em_fila
def renomear(banco, dispositivo, apelido, autor=""):
    d = _exigir(banco, dispositivo)
    d["apelido"] = " ".join(str(apelido or "").split())[:40]
    banco.salvar_dispositivo(d)
    return banco.obter_dispositivo(d["dispositivo"])


# -- comandos para o Coletor Individual (firmware 4.0) ------------------------
# Ficam so na memoria: vao na resposta do proximo envio do aparelho (a cada
# ~10 s) e expiram se ele nao aparecer. Nao vale para o Coletor Coletivo (3.x
# nao entende comandos).
COMANDOS = ("identificar", "reiniciar", "ota", "ap_abrir", "ap_fechar")  # "ota" = atualizar o firmware pelo Wi-Fi
FIRMWARE_REDE_PROPRIA = "4.0.0-alfa.8"  # 2.0.0-alfa.26: abrir/fechar a rede propria do coletor pelo painel
VALIDADE_COMANDO_S = 120
_comandos = {}
_trava_comandos = threading.Lock()


def pedir_comando(banco, dispositivo, comando, dados=None):
    d = _exigir(banco, dispositivo)
    if comando not in COMANDOS and comando != "rede":
        raise ErroDispositivo("Comando inválido.")
    if d["perfil"] != "unitario":
        raise ErroDispositivo("Só o Coletor Individual (firmware 4.0) aceita comandos.")
    if d["situacao"] == "bloqueado":
        raise ErroDispositivo("Aparelho bloqueado.")
    with _trava_comandos:
        _comandos[d["dispositivo"]] = (comando, time.monotonic() + VALIDADE_COMANDO_S, dados)
    return {**d, "comandoPendente": comando}


def retirar_comando(dispositivo, com_dados=False):
    """O comando pendente do aparelho (e tira da fila), ou None. com_dados:
    (comando, dados) - a troca de rede leva rede e senha (so na memoria)."""
    with _trava_comandos:
        item = _comandos.pop(dispositivo, None)
    if item and item[1] >= time.monotonic():
        if dispositivo in _trocas_rede and item[0] == "rede":
            _trocas_rede[dispositivo].update(estado="testando", entregueEm=time.time())
        return (item[0], item[2]) if com_dados else item[0]
    return (None, None) if com_dados else None


# -- 2.0.0-alfa.24: troca da rede Wi-Fi pelo painel (firmware 4.0.0-alfa.7) ----
# O painel manda rede e senha; a senha fica SO na memoria ate ir (cifrada e
# assinada com a chave do aparelho) na resposta do proximo envio. O aparelho
# testa a rede nova por ~3 min e so a grava se conseguir falar com o servidor
# por ela; senao volta para a antiga. O resultado vem na "saude" dele.
FIRMWARE_TROCA_REDE = "4.0.0-alfa.7"
FIRMWARE_RESERVA = "4.1.0"       # 2.2.0: rede reserva (so em falha real da principal)
TESTE_REDE_S = 180               # o firmware testa por 3 min
VALIDADE_TROCA_S = 30 * 60       # o resultado fica na tela por 30 min
_trocas_rede = {}                # dispositivo -> {ssid, estado, pedidoEm, motivo}


def pedir_troca_rede(banco, dispositivo, ssid, senha, autor="", reserva=None):
    """reserva: None = nao muda; ("", "") = apaga; (ssid2, senha2) = grava
    (firmware 4.1.0; so vale depois de a principal ser confirmada)."""
    from firmware_coletor import chave_versao  # noqa: PLC0415 - evita import circular no carregamento
    d = _exigir(banco, dispositivo)
    ssid = str(ssid or "").strip()
    senha = str(senha or "")
    if not ssid or len(ssid.encode("utf-8")) > 32:
        raise ErroDispositivo("Informe o nome da rede Wi-Fi (até 32 caracteres).")
    if senha and not 8 <= len(senha.encode("utf-8")) <= 63:
        raise ErroDispositivo("A senha do Wi-Fi tem de 8 a 63 caracteres (ou vazia, para rede aberta).")
    if d["perfil"] != "unitario":
        raise ErroDispositivo("Só o Coletor Individual troca de rede pelo painel.")
    if chave_versao(d.get("firmware")) < chave_versao(FIRMWARE_TROCA_REDE):
        raise ErroDispositivo(f"Este coletor está com o firmware {d.get('firmware') or '?'}: atualize para "
                              f"{FIRMWARE_TROCA_REDE} ou mais nova antes de trocar a rede pelo painel.")
    if reserva is not None:
        ssid2, senha2 = str(reserva[0] or "").strip(), str(reserva[1] or "")
        if chave_versao(d.get("firmware")) < chave_versao(FIRMWARE_RESERVA):
            raise ErroDispositivo(f"A rede reserva precisa do firmware {FIRMWARE_RESERVA} ou mais nova "
                                  f"(este coletor está com o {d.get('firmware') or '?'}): atualize antes.")
        if len(ssid2.encode("utf-8")) > 32 or (ssid2 and ssid2 == ssid):
            raise ErroDispositivo("A rede reserva precisa ser diferente da principal (até 32 caracteres).")
        if ssid2 and senha2 and not 8 <= len(senha2.encode("utf-8")) <= 63:
            raise ErroDispositivo("A senha da rede reserva tem de 8 a 63 caracteres (ou vazia, para rede aberta).")
        reserva = (ssid2, senha2 if ssid2 else "")
    atual = _trocas_rede.get(d["dispositivo"])
    if atual and atual["estado"] == "testando" and time.time() - atual.get("entregueEm", 0) < TESTE_REDE_S + 60:
        raise ErroDispositivo("Este coletor ainda está testando uma rede nova: espere o resultado (até 3 min).")
    r = pedir_comando(banco, d["dispositivo"], "rede", {"ssid": ssid, "senha": senha, "reserva": reserva})
    _trocas_rede[d["dispositivo"]] = {"ssid": ssid, "estado": "enviando", "pedidoEm": time.time(), "autor": autor,
                                      "reserva": None if reserva is None else reserva[0]}
    return r


def atualizar_troca_rede(dispositivo, saude):
    """Chamado a cada envio do aparelho: le o resultado da troca na saude dele."""
    t = _trocas_rede.get(dispositivo)
    if not t or not isinstance(saude, dict):
        return
    resultado = str(saude.get("rede_troca") or "")
    principal = saude.get("rede_principal") or saude.get("rede")  # 2.2.0: na reserva, "rede" e a reserva
    if t["estado"] == "testando" and resultado.startswith("ok") and principal == t["ssid"]:
        t.update(estado="ok", motivo="")
    elif t["estado"] == "testando" and resultado.startswith("falhou") and saude.get("rede_troca_ssid") == t["ssid"]:
        motivo = resultado.split(":", 1)[1] if ":" in resultado else ""
        t.update(estado="falhou", motivo={"rede": "não conectou na rede (senha errada ou fora de alcance)",
                                          "servidor": "conectou na rede, mas não alcançou este computador",
                                          "assinatura": "o coletor recusou o pedido (chave diferente)",
                                          "dados": "rede ou senha inválida"}.get(motivo, motivo or "não conseguiu"))
    elif t["estado"] == "testando" and time.time() - t.get("entregueEm", 0) > TESTE_REDE_S + 120 and principal != t["ssid"]:
        t.update(estado="falhou", motivo="o coletor voltou para a rede antiga (reiniciou durante o teste?)")


def troca_rede(dispositivo):
    """Situacao da troca para o painel (sem a senha), ou None."""
    t = _trocas_rede.get(dispositivo)
    if not t:
        return None
    if time.time() - t["pedidoEm"] > VALIDADE_TROCA_S:
        _trocas_rede.pop(dispositivo, None)
        return None
    if t["estado"] == "enviando" and comando_pendente(dispositivo) != "rede":
        t.update(estado="falhou", motivo="o coletor não deu sinal em 2 min: o pedido expirou")
    return {k: t.get(k) for k in ("ssid", "reserva", "estado", "motivo", "pedidoEm")}


def comando_pendente(dispositivo):
    with _trava_comandos:
        item = _comandos.get(dispositivo)
    return item[0] if item and item[1] >= time.monotonic() else None


ACOES = {"adotar", "liberar", "trocar", "bloquear", "desbloquear", "renomear", "identificar", "reiniciar", "atualizar", "aprovar",
         "arquivar", "rede", "ap_abrir", "ap_fechar"}


def executar(banco, acao, dados, autor=""):
    """POST /dispositivos {"acao": ..., ...} -> registro do aparelho."""
    if acao in ("identificar", "reiniciar"):
        return pedir_comando(banco, dados.get("dispositivo"), acao)
    if acao in ("ap_abrir", "ap_fechar"):  # 2.0.0-alfa.26: rede propria do coletor (diagnostico)
        d = _exigir(banco, dados.get("dispositivo"))
        import firmware_coletor  # noqa: PLC0415 (so aqui; evita import circular)
        if firmware_coletor.chave_versao(d.get("firmware") or "") < firmware_coletor.chave_versao(FIRMWARE_REDE_PROPRIA):
            raise ErroDispositivo(f"Abrir a rede do coletor precisa do firmware {FIRMWARE_REDE_PROPRIA} ou mais nova: atualize o coletor antes.")
        return pedir_comando(banco, d["dispositivo"], acao)
    if acao == "aprovar":
        return aprovar(banco, dados.get("dispositivo"), autor)
    if acao == "atualizar":  # firmware pelo Wi-Fi (o servidor confere antes se ha um .bin enviado)
        return pedir_comando(banco, dados.get("dispositivo"), "ota")
    if acao == "adotar":
        d = banco.obter_dispositivo(normalizar_id(dados.get("dispositivo")) or str(dados.get("dispositivo") or ""))
        if d and d["perfil"] == "multi":  # 2.1.0: Coletivo = setor inteiro
            return instalar_coletivo(banco, d["dispositivo"], dados.get("setor"), autor)[0]
        return adotar(banco, dados.get("dispositivo"), dados.get("setor"), dados.get("maquina"), autor)
    if acao == "trocar":
        return trocar(banco, dados.get("antigo"), dados.get("novo"), autor)
    if acao in ("liberar", "bloquear", "desbloquear"):
        return {"liberar": liberar, "bloquear": bloquear, "desbloquear": desbloquear}[acao](banco, dados.get("dispositivo"), autor)
    if acao == "renomear":
        return renomear(banco, dados.get("dispositivo"), dados.get("apelido"), autor)
    if acao == "arquivar":
        return arquivar(banco, dados.get("dispositivo"), autor)
    if acao == "rede":  # 2.0.0-alfa.24: trocar a rede Wi-Fi do coletor
        return pedir_troca_rede(banco, dados.get("dispositivo"), dados.get("ssid"), dados.get("senha"), autor,
                                reserva=dados.get("reserva"))
    raise ErroDispositivo("Ação inválida.")


def lista_para_painel(banco):
    """GET /dispositivos: cada aparelho com "semSinal" calculado agora."""
    agora = datetime.now()
    saida = []
    for d in banco.listar_dispositivos():
        if d["situacao"] == ARQUIVADO:
            continue  # 2.0.0-alfa.14: tirado da lista; volta como "novo" se der sinal
        media, amostras = rssi_medio(d["dispositivo"])
        saida.append({**d, "semSinal": sem_sinal(d, agora), "comandoPendente": comando_pendente(d["dispositivo"]),
                      "aguardandoAprovacao": aguardando_aprovacao(banco, d["dispositivo"]),
                      "rssiMedio": media, "rssiAmostras": amostras, "trocaRede": troca_rede(d["dispositivo"])})
    return saida


# -- alertas de comunicacao (plano secao 9.4) ---------------------------------
RSSI_FRACO = -75  # dBm
FLASH_ALTA_PCT = 50  # a flash enchendo = o servidor nao esta recebendo
NIVEL = {"rede": "critico", "repetidor": "critico", "sem_sinal": "atencao", "flash": "atencao", "relogio": "atencao",
         "sinal_fraco": "info", "reinicios": "atencao", "novo": "info", "reserva": "atencao"}
RESERVA_AVISO_S = 10 * 60  # 2.2.0: na rede reserva ha mais de 10 min -> aviso (a principal caiu?)
MOTIVO_RESERVA = {"sem_rede": "a principal não conecta", "sem_rota": "a principal conecta, mas sem acesso",
                  "volta": "a principal ainda falha"}


def alertas(banco, agora=None):
    """[{tipo, nivel, dispositivo?, setor?, maquina?, texto}] do estado atual
    dos aparelhos. So os ativos contam para comunicacao (novo/reserva/
    bloqueado nao tem maquina para mostrar como "sem sinal").

    - rede (2.0.0-alfa.12): 3 ou mais ativos, de 2 ou mais APs, TODOS sem
      sinal -> o problema e a rede da fabrica (ou este computador), nao um
      repetidor; um alerta so;
    - repetidor: todos os aparelhos ativos de um mesmo AP (bssid, 2 ou mais)
      sem sinal ao mesmo tempo (e outros respondendo) -> um alerta so, no
      lugar dos "sem sinal", com as maquinas atingidas;
    - sem_sinal: sem contato ha mais de SEM_SINAL_S;
    - sinal_fraco: media do RSSI nos ultimos 10 min (2.0.0-alfa.12; com
      menos de 3 amostras, o ultimo RSSI) pior que RSSI_FRACO;
    - flash: uso da flash acima de FLASH_ALTA_PCT;
    - relogio: o aparelho disse hora_valida = false (bateria do RTC);
    - reinicios: o firmware informa "resets_1h" > 3 (campo da saude);
    - novo: aparelho esperando adocao."""
    agora = agora or datetime.now()
    lista = banco.listar_dispositivos()
    ativos = [d for d in lista if d["situacao"] == "ativo"]
    ids = [d["dispositivo"] for d in lista]
    saida = []

    nomes = {}

    def nome_setor(slug):
        if slug not in nomes:
            try:
                s = banco.obter_setor(slug)
            except Exception:  # noqa: BLE001 - so o texto do alerta
                s = None
            nomes[slug] = (s or {}).get("nome") or slug
        return nomes[slug]

    def lugar(d):
        if not d["setor"]:
            return "sem setor"
        if d["perfil"] == "unitario" and d["maquina"]:
            return f"{nome_setor(d['setor'])} · máquina {d['maquina']}"
        return nome_setor(d["setor"])

    def onde(d):
        """2.0.0-alfa.21: o coletor e chamado pelo Nome; a etiqueta (CI-xxxxxx) so sem nome."""
        return f"{d.get('apelido') or etiqueta(d['dispositivo'], ids)} ({lugar(d)})"

    por_ap = {}
    for d in ativos:
        if d.get("bssid"):
            por_ap.setdefault(d["bssid"], []).append(d)
    aps_fora = {ap for ap, ds in por_ap.items() if len(ds) >= 2 and all(sem_sinal(d, agora) for d in ds)}
    # 2.0.0-alfa.13: "rede fora" decide so com os que usam os APs (tem bssid); um
    # coletor sem bssid (ex.: o Coletor Coletivo no cabo) nao impede o alerta
    pela_rede = [d for ds in por_ap.values() for d in ds]
    rede_fora = len(pela_rede) >= 3 and len(por_ap) >= 2 and all(sem_sinal(d, agora) for d in pela_rede)
    if rede_fora:
        fora = [d for d in ativos if sem_sinal(d, agora)]
        saida.append({"tipo": "rede", "nivel": NIVEL["rede"], "quantos": len(fora),
                      "setores": sorted({d["setor"] for d in fora if d["setor"]}),
                      "texto": f"Nenhum coletor responde ({len(fora)} sem sinal): a rede Wi-Fi da fábrica, o roteador "
                               "ou a conexão deste computador pode estar fora"})
        aps_fora = set(por_ap)  # um alerta so: nada de repetidor nem "sem sinal" um por um
    else:
        for ap in sorted(aps_fora):
            ds = sorted(por_ap[ap], key=lambda x: (x["setor"] or "", x["maquina"] or 0))
            lugares = ", ".join(onde(d) for d in ds[:6]) + (f" e mais {len(ds) - 6}" if len(ds) > 6 else "")
            saida.append({"tipo": "repetidor", "nivel": NIVEL["repetidor"], "bssid": ap, "quantos": len(ds),
                          "setores": sorted({d["setor"] for d in ds if d["setor"]}),
                          "maquinas": [[d["setor"], d["maquina"]] for d in ds if d["setor"] and d["maquina"]],
                          "texto": f"Repetidor fora? {len(ds)} coletores do mesmo ponto de acesso ({ap}) pararam de "
                                   f"responder juntos: {lugares}"})
    for d in ativos:
        base = {"dispositivo": d["dispositivo"], "setor": d["setor"], "maquina": d["maquina"]}
        s = d.get("saude") or {}
        if sem_sinal(d, agora) and not rede_fora and d.get("bssid") not in aps_fora:
            saida.append({"tipo": "sem_sinal", "nivel": NIVEL["sem_sinal"], **base,
                          "texto": f"Sem sinal: {onde(d)}"})
        media, amostras = rssi_medio(d["dispositivo"])
        rssi_ref, texto_ref = (media, "média de 10 min") if amostras >= 3 else (d.get("rssi"), "último")
        if not sem_sinal(d, agora) and isinstance(rssi_ref, int) and rssi_ref < RSSI_FRACO:
            saida.append({"tipo": "sinal_fraco", "nivel": NIVEL["sinal_fraco"], **base, "rssi": rssi_ref,
                          "texto": f"Sinal fraco ({rssi_ref} dBm, {texto_ref}): {onde(d)}"})
        if isinstance(s.get("flash_uso_pct"), (int, float)) and s["flash_uso_pct"] > FLASH_ALTA_PCT:
            saida.append({"tipo": "flash", "nivel": NIVEL["flash"], **base,
                          "texto": f"Memória do coletor {s['flash_uso_pct']:g}% cheia (o servidor não está recebendo?): {onde(d)}"})
        if s.get("hora_valida") is False:
            saida.append({"tipo": "relogio", "nivel": NIVEL["relogio"], **base,
                          "texto": f"Relógio inválido (trocar a bateria do RTC): {onde(d)}"})
        if isinstance(s.get("resets_1h"), int) and s["resets_1h"] > 3:
            saida.append({"tipo": "reinicios", "nivel": NIVEL["reinicios"], **base,
                          "texto": f"{s['resets_1h']} reinícios na última hora (alimentação ou ruído?): {onde(d)}"})
        if s.get("na_reserva") is True and isinstance(s.get("reserva_s"), int) and s["reserva_s"] >= RESERVA_AVISO_S:
            motivo = MOTIVO_RESERVA.get(str(s.get("reserva_motivo") or ""), "")
            saida.append({"tipo": "reserva", "nivel": NIVEL["reserva"], **base,
                          "texto": f"Na rede reserva {s.get('rede') or ''} há {s['reserva_s'] // 60} min"
                                   f"{f' ({motivo})' if motivo else ''}; a principal {s.get('rede_principal') or ''} "
                                   f"está fora? Volta sozinho quando ela voltar: {onde(d)}"})
    novos = [d for d in lista if d["situacao"] == "novo"]
    if novos:
        saida.append({"tipo": "novo", "nivel": NIVEL["novo"], "quantos": len(novos),
                      "texto": f"{len(novos)} aparelho(s) novo(s) esperando adoção"})
    return saida
