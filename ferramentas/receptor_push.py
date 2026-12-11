"""
Recebimento dos coletores por push - POST /api/v2/coletor (2.0, fase 2,
plano secao 8). So no servidor local (mini-PC); os coletores nao falam com
a VPS.

Autenticacao, por aparelho:
    chave do aparelho = HMAC-SHA256(COLETOR_CHAVE_MESTRA, id)  (em hex)
    X-Ts           = hora do aparelho (epoch, segundos)
    X-Assinatura   = HMAC-SHA256(chave do aparelho, X-Ts + "." + corpo)  (hex)
A chave do aparelho e gravada nele no provisionamento e nunca trafega; a
mestra fica so aqui (.env -> app/segredos_app.json). X-Ts com mais de
JANELA_TS_S de diferenca e recusado (anti-replay) - a recusa devolve a hora
do servidor, para um aparelho com o relogio errado conseguir se acertar.

Depois de autenticado:
- o aparelho entra/atualiza no cadastro (ferramentas/dispositivos.py);
- bloqueado -> 403;
- nao adotado -> {"adotado": false, "ack_ate": 0}: NADA e gravado, os
  ciclos ficam guardados no ESP32 ate a adocao;
- adotado -> grava cada ciclo com o setor e a maquina DO CADASTRO (gravados
  no ciclo, na chegada), atualiza o estado ao vivo e devolve "ack_ate": o
  ESP32 so apaga da flash ate ele. A resposta so sai depois do COMMIT de
  cada ciclo (gravar_ciclo_remoto grava numa transacao propria). Reenviar o
  mesmo lote nao duplica nada (dispositivo + origem_id).

Formato do corpo (v2):
    {"v": 2, "dispositivo": "esp-24A1B2C3D4E5", "firmware": "4.0.0",
     "perfil": "unitario", "seq": 18233, "hora": 1795700000, "hora_valida": true,
     "estado": [{"canal": 1, "ligado": true, "segundos": 312}],
     "ciclos": [[1501, 1, 88, "2026-12-01 07:02:10", "2026-12-01 07:09:44", 454.0, ""]],
     "saude": {"rssi": -63, "bssid": "...", "heap": 142000, ...}}
ciclo = [id no ESP32, canal, numero do ciclo, inicio, fim, duracao_s, obs].
"""

import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta

import dispositivos
from monitor_wifi import ARQUIVO_CHAVE_APP

VERSAO_PROTOCOLO = 2
JANELA_TS_S = 120
MAX_CORPO = 64 * 1024
MAX_CICLOS = 200
CONFIG_PADRAO = {"debounce_ms": 1000, "intervalo_s": 10}


class ErroColetor(Exception):
    def __init__(self, status, erro, **extra):
        super().__init__(erro)
        self.status, self.erro, self.extra = status, erro, extra

    def resposta(self):
        return {"ok": False, "erro": self.erro, **self.extra}


def chave_mestra():
    """COLETOR_CHAVE_MESTRA: variavel de ambiente (testes, VPS nunca) ou a
    gerada por gerar_segredos.py em app/segredos_app.json. Vazia = coletores
    desligados."""
    valor = os.environ.get("COLETOR_CHAVE_MESTRA", "").strip()
    if valor:
        return valor
    try:
        with open(ARQUIVO_CHAVE_APP, "r", encoding="utf-8") as arquivo:
            return str(json.load(arquivo).get("coletor_chave_mestra", "")).strip()
    except (OSError, ValueError, AttributeError):
        return ""


def chave_do_aparelho(mestra, dispositivo):
    """A chave gravada no aparelho no provisionamento (hex)."""
    return hmac.new(mestra.encode("utf-8"), dispositivo.encode("utf-8"), hashlib.sha256).hexdigest()


def assinar(chave, ts, corpo):
    """X-Assinatura de um pedido (o que o firmware calcula)."""
    return hmac.new(chave.encode("utf-8"), str(ts).encode("utf-8") + b"." + corpo, hashlib.sha256).hexdigest()


def assinatura_servidor(chave, ts, dispositivo):
    """2.0.0-alfa.27: "srv_assinatura" da resposta = HMAC(chave do aparelho,
    X-Ts."servidor|<id>"). O firmware 4.0.0-alfa.9 so aceita um endereco que
    ele mesmo achou (farol, mDNS) se a resposta trouxer isto - prova de que e o
    painel desta fabrica (so ele tem a chave)."""
    return assinar(chave, str(ts), f"servidor|{dispositivo}".encode("utf-8"))


def chave_que_assinou(cabecalhos, corpo, mestra, dispositivo, chave_guardada=None):
    """2.0.0-alfa.24: a chave com que o aparelho assinou este pedido (a propria
    aprovada ou a derivada da mestra) - a troca de rede e cifrada com ela."""
    ts = str(cabecalhos.get("X-Ts") or "")
    recebida = str(cabecalhos.get("X-Assinatura") or "").strip().lower()
    candidatas = _chaves_guardadas(chave_guardada, dispositivo)
    if mestra:
        candidatas.append(chave_do_aparelho(mestra, dispositivo))
    for c in candidatas:
        if c and hmac.compare_digest(assinar(c, ts, corpo), recebida):
            return c
    return None


def _chaves_guardadas(chave_guardada, dispositivo):
    """chave_guardada(id) devolve uma chave, uma lista delas (VPS, 2.0.0-alfa.30) ou None."""
    if not chave_guardada:
        return []
    valor = chave_guardada(dispositivo)
    lista = valor if isinstance(valor, (list, tuple)) else [valor]
    return [c for c in lista if isinstance(c, str) and c]


def _cifrar_senha(chave, ts, senha, rotulo):
    senha_b = senha.encode("utf-8")
    fluxo = b""
    bloco = 0
    while len(fluxo) < len(senha_b):
        fluxo += hmac.new(chave.encode("utf-8"), ts.encode() + b"." + f"{rotulo}|{bloco}".encode(), hashlib.sha256).digest()
        bloco += 1
    return bytes(a ^ b for a, b in zip(senha_b, fluxo)).hex()


def montar_troca_rede(chave, ssid, senha, ts=None, reserva=None):
    """2.0.0-alfa.24: campos da troca de rede na resposta ao aparelho. A senha
    vai cifrada (XOR com HMAC-SHA256(chave, ts."senha|<bloco>")) e tudo
    assinado (HMAC(chave, ts."rede|<ssid hex>|<senha cifrada hex>")): a
    resposta vai em HTTP na rede local. O firmware 4.0.0-alfa.7 confere.
    2.2.0: reserva = (ssid2, senha2) manda tambem a rede reserva (("", "") a
    apaga; firmware 4.1.0): senha2 cifrada com "senha2|<bloco>" e a assinatura
    cobre "rede|<ssid>|<senha>|<ssid2>|<senha2>". None = a reserva nao muda."""
    ts = str(int(time.time()) if ts is None else ts)
    cifrada = _cifrar_senha(chave, ts, senha, "senha")
    ssid_hex = ssid.encode("utf-8").hex()
    assinado = f"rede|{ssid_hex}|{cifrada}"
    campos = {"rede_ts": ts, "rede_ssid": ssid_hex, "rede_senha": cifrada}
    if reserva is not None:
        ssid2_hex = (reserva[0] or "").encode("utf-8").hex()
        cif2 = _cifrar_senha(chave, ts, reserva[1] or "", "senha2") if reserva[0] else ""
        assinado += f"|{ssid2_hex}|{cif2}"
        campos.update(rede2_ssid=ssid2_hex, rede2_senha=cif2)
    campos["rede_assinatura"] = assinar(chave, ts, assinado.encode())
    return campos


def autenticar(cabecalhos, corpo, mestra, agora=None, chave_guardada=None):
    """(dados, id do aparelho) de um pedido valido; ErroColetor senao.
    cabecalhos: algo com .get(nome) (os cabecalhos HTTP). chave_guardada(id)
    (2.0.0-alfa.8): a chave aprovada de um aparelho cadastrado sem USB (que
    ele mesmo criou) - quando houver, vale no lugar da derivada da mestra."""
    agora = time.time() if agora is None else agora
    if not mestra and not chave_guardada:  # VPS (2.0.0-alfa.30): sem mestra, so as chaves mandadas pelo notebook
        raise ErroColetor(503, "coletores desligados (sem COLETOR_CHAVE_MESTRA)")
    if len(corpo) > MAX_CORPO:
        raise ErroColetor(413, "corpo grande demais")
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ErroColetor(400, "JSON invalido") from None
    if not isinstance(dados, dict) or dados.get("v") != VERSAO_PROTOCOLO:
        raise ErroColetor(400, "versao do protocolo")
    dispositivo = dispositivos.normalizar_id(dados.get("dispositivo"))
    if dispositivo is None:
        raise ErroColetor(400, "dispositivo invalido")
    try:
        ts = int(str(cabecalhos.get("X-Ts") or ""))
    except ValueError:
        raise ErroColetor(401, "assinatura") from None
    recebida = str(cabecalhos.get("X-Assinatura") or "").strip().lower()
    # vale a chave derivada da mestra (gravada pela USB ou pelo painel) e,
    # se houver, a aprovada que o aparelho criou. Aceitar as duas: um aparelho
    # regravado pela USB depois de ter chave propria (ou com uma chave
    # pendente forjada por alguem na rede e aprovada por engano) nunca fica
    # trancado para fora - a derivada e tao secreta quanto a mestra.
    candidatas = _chaves_guardadas(chave_guardada, dispositivo) + ([chave_do_aparelho(mestra, dispositivo)] if mestra else [])
    if not any(hmac.compare_digest(assinar(c, ts, corpo), recebida) for c in candidatas):
        raise ErroColetor(401, "assinatura")
    if abs(agora - ts) > JANELA_TS_S:  # assinado, mas velho/adiantado: devolve a hora certa
        erro = ErroColetor(401, "relogio", hora=int(agora))
        erro.dispositivo = dispositivo  # 2.0.0-alfa.27: a resposta vai assinada (srv_assinatura)
        raise erro
    return dados, dispositivo


def pedir_cadastro(banco, corpo, ip=""):
    """2.0.0-alfa.8: POST /api/v2/coletor/cadastro {"v": 2, "dispositivo",
    "firmware", "chave"} - o Coletor Individual configurado pelo celular (rede
    Wi-Fi, sem a chave da USB) cria a propria chave e pede cadastro. Fica
    "aguardando aprovacao" no painel; adotar (ou aprovar) aceita. Sem
    assinatura (ainda nao ha chave combinada): a protecao e a aprovacao
    humana, conferindo a etiqueta. Devolve (status, resposta)."""
    import re
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return 400, {"ok": False, "erro": "JSON invalido"}
    if not isinstance(dados, dict) or dados.get("v") != VERSAO_PROTOCOLO:
        return 400, {"ok": False, "erro": "versao do protocolo"}
    dispositivo = dispositivos.normalizar_id(dados.get("dispositivo"))
    chave = str(dados.get("chave") or "").strip().lower()
    if dispositivo is None or not dispositivo.startswith("esp-") or not re.fullmatch(r"[0-9a-f]{64}", chave):
        return 400, {"ok": False, "erro": "dispositivo ou chave invalidos"}
    d = dispositivos.registrar_contato(banco, dispositivo, "unitario", dados.get("firmware"), ip)
    if d is None:
        return 429, {"ok": False, "erro": "limite de aparelhos novos"}
    if d["situacao"] == "bloqueado":
        return 403, {"ok": False, "erro": "bloqueado"}
    atual = banco.chaves_do_aparelho(dispositivo) or {}
    if atual.get("chave") == chave:
        return 200, {"ok": True, "aprovado": True, "hora": int(time.time())}
    if atual.get("pendente") != chave:
        banco.pedir_chave(dispositivo, chave, datetime.now().isoformat(timespec="seconds"))
    return 200, {"ok": True, "aprovado": False, "hora": int(time.time())}


def _texto_hora(valor):
    """"2026-12-01 07:09:44" ou "2026-12-01T07:09:44" -> "2026-12-01 07:09:44"; senao None."""
    try:
        return datetime.strptime(str(valor).strip().replace("T", " ")[:19], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def processar(banco, dados, dispositivo, ip="", chave=None, nuvem=False):
    """Aplica um pedido ja autenticado. Devolve (status HTTP, resposta).
    chave (2.0.0-alfa.24): a que assinou o pedido - cifra a troca de rede.
    nuvem (2.0.0-alfa.30): pedido recebido na VPS - so coletores do cadastro
    mandado pelo notebook (coletores_nuvem), sem criar aparelho, sem comando
    nem troca de rede, e a base dos ids e a do notebook."""
    perfil = dados.get("perfil") if dados.get("perfil") in dispositivos.PERFIS else (
        "unitario" if dispositivo.startswith("esp-") else "multi")
    saude = dict(dados["saude"]) if isinstance(dados.get("saude"), dict) else {}
    if "hora_valida" in dados:  # alerta "relogio invalido" (bateria do RTC)
        saude["hora_valida"] = bool(dados["hora_valida"])
    if nuvem:
        return _processar_na_vps(banco, dados, dispositivo, ip, saude)
    d = dispositivos.registrar_contato(banco, dispositivo, perfil, dados.get("firmware"), ip, saude)
    if d is None:
        return 429, {"ok": False, "erro": "limite de aparelhos novos"}
    if d["situacao"] == "bloqueado":
        return 403, {"ok": False, "erro": "bloqueado"}
    # comando pedido pelo painel (identificar/reiniciar) - vale ate para aparelho
    # ainda nao adotado (identificar ajuda a acha-lo na maquina)
    dispositivos.atualizar_troca_rede(d["dispositivo"], saude)
    comando, extra = dispositivos.retirar_comando(d["dispositivo"], com_dados=True)
    resposta_base = {"ok": True, "hora": int(time.time()), "config": {"rev": d["config_rev"], **CONFIG_PADRAO},
                     "comando": comando}
    if comando == "rede":
        if chave and extra:
            resposta_base.update(montar_troca_rede(chave, extra["ssid"], extra["senha"], reserva=extra.get("reserva")))
        else:
            resposta_base["comando"] = None
    if d["situacao"] != "ativo" or not d["setor"] or (d["perfil"] == "unitario" and not d["maquina"]):
        return 200, {**resposta_base, "adotado": False, "ack_ate": 0}
    return _gravar_lote(banco, d, dados, resposta_base)


def _processar_na_vps(banco, dados, dispositivo, ip, saude):
    d = banco.obter_dispositivo(dispositivo)
    resposta_base = {"ok": True, "hora": int(time.time()), "config": {"rev": 0, **CONFIG_PADRAO}, "comando": None, "nuvem": True}
    if d is None or d["perfil"] != "unitario" or d["situacao"] == dispositivos.ARQUIVADO:
        # nao veio no cadastro do notebook: o coletor nao segura a memoria por causa da VPS
        return 200, {**resposta_base, "adotado": False, "ack_ate": 0, "desconhecido": True}
    if d["situacao"] == "bloqueado":
        return 403, {"ok": False, "erro": "bloqueado"}
    dispositivos.anotar_rssi(dispositivo, saude.get("rssi"))
    banco.atualizar_contato(dispositivo, "unitario", dispositivos._agora(),
                            str(dados["firmware"])[:20] if dados.get("firmware") else d.get("firmware"),
                            str(ip)[:45] if ip else d.get("ip"),
                            saude.get("rssi") if isinstance(saude.get("rssi"), int) else d.get("rssi"),
                            str(saude["bssid"])[:17] if saude.get("bssid") else d.get("bssid"),
                            {k: v for k, v in saude.items() if isinstance(v, (int, float, str, bool))} or d.get("saude") or {})
    if d["situacao"] != "ativo" or not d["setor"] or not d["maquina"]:
        return 200, {**resposta_base, "adotado": False, "ack_ate": 0}
    return _gravar_lote(banco, d, dados, resposta_base, banco.base_origem(dispositivo))


def _gravar_lote(banco, d, dados, resposta_base, base=None):
    """Grava os ciclos e o estado ao vivo de um aparelho adotado; devolve
    (status, resposta) com o ack. base: deslocamento dos ids do Coletor
    Individual - None = o notebook calcula (reinicio da numeracao); a VPS
    passa a que veio do notebook."""
    unitario = d["perfil"] == "unitario"
    dispositivo = d["dispositivo"]

    def maquina_de(canal):
        if unitario:
            return d["maquina"]  # quem diz qual maquina e qual e o servidor
        return canal if isinstance(canal, int) and 1 <= canal <= 64 else None

    ciclos = dados.get("ciclos") or []
    if not isinstance(ciclos, list) or len(ciclos) > MAX_CICLOS:
        return 400, {"ok": False, "erro": f"ciclos: lista de no maximo {MAX_CICLOS}"}
    validos, maior = [], 0  # maior: no espaco de ids do APARELHO
    for c in ciclos:
        try:
            origem_id, canal, ciclo, inicio, fim, duracao, obs = c
            origem_id, ciclo, duracao = int(origem_id), int(ciclo), float(duracao)
            maquina = maquina_de(int(canal))
            if origem_id <= 0 or maquina is None or not 0 <= duracao <= 31 * 86400:
                raise ValueError
        except (TypeError, ValueError):
            # nunca vai ficar valido: confirma assim mesmo (senao trava a flash do ESP32)
            try:
                maior = max(maior, int(c[0]))
            except (TypeError, ValueError, IndexError, KeyError):
                pass
            continue
        validos.append((origem_id, maquina, ciclo, inicio, fim, duracao, obs))
        maior = max(maior, origem_id)
    ignorados = len(ciclos) - len(validos)

    if not unitario:
        base = 0
    elif base is None:
        base = _base_dos_ids(banco, d, dados, validos)  # reinicio da numeracao: so o notebook decide
    atribuicoes = None
    gravados = 0
    for origem_id, maquina, ciclo, inicio, fim, duracao, obs in validos:
        obs = str(obs or "")[:40].replace(",", ";")
        gravado_em = None if "SEM_HORA" in obs else _texto_hora(fim)
        setor = d["setor"]
        if unitario and gravado_em and d.get("adotado_em") and gravado_em < str(d["adotado_em"]).replace("T", " "):
            # 2.0.0-alfa.8: ciclo feito ANTES da adocao atual (guardado no
            # aparelho enquanto ele estava em outra maquina): vai para a
            # maquina em que o aparelho estava naquela hora
            if atribuicoes is None:
                atribuicoes = banco.atribuicoes(dispositivo=d["dispositivo"])
            setor, maquina = _lugar_na_hora(atribuicoes, gravado_em, setor, maquina)
        if banco.gravar_ciclo_remoto(setor, d["dispositivo"], origem_id + base, maquina, ciclo,
                                     str(inicio)[:25], str(fim)[:25], duracao, obs, gravado_em):
            gravados += 1

    agora = datetime.now()
    for e in dados.get("estado") or []:
        try:
            maquina = maquina_de(int(e["canal"]))
            if maquina is not None:
                desde = agora - timedelta(seconds=max(0, int(e["segundos"])))
                banco.atualizar_estado_ao_vivo(d["setor"], maquina, bool(e["ligado"]), desde.isoformat(timespec="seconds"))
        except (KeyError, TypeError, ValueError):
            continue
    # ack: o maior id deste lote ou o maior ja guardado (batimento sem ciclos
    # tambem libera a flash do que ja estava no banco)
    # (ids no banco = ids do aparelho + base; o ack volta no espaco do aparelho)
    ack = max(maior, banco.ultimo_id_origem(d["dispositivo"]) - base, 0)
    return 200, {**resposta_base, "adotado": True, "ack_ate": ack, "gravados": gravados, "ignorados": ignorados}


def _base_dos_ids(banco, d, dados, validos):
    """2.0.0-alfa.8: deslocamento dos ids do Coletor Individual. O id de cada
    ciclo vem de um contador na NVS do aparelho; o id do aparelho e o MAC
    (nao muda). Se a NVS for apagada (placa regravada com "apagar a flash"),
    o contador recomeca do 1 e, sem isto, os ciclos novos eram tomados por
    repetidos (mesmo aparelho + mesmo id) e o ack mandava apaga-los da flash
    - perda silenciosa. Reinicio reconhecido quando:
      (a) o aparelho diz que o ultimo id dele e menor que o que ja temos; ou
      (b) um id que ja temos chega com outro ciclo (numero ou duracao
          diferentes - um reenvio de verdade e identico nesses dois campos).
    Entao os ids dele passam a ser somados ao maior ja guardado."""
    dispositivo = d["dispositivo"]
    base = banco.base_origem(dispositivo)
    ja_tem = banco.ultimo_id_origem(dispositivo)
    if ja_tem <= base:
        return base  # nada guardado desde a ultima base
    reinicio = ""
    ultimo = dados.get("ultimo_id")
    if isinstance(ultimo, int) and not isinstance(ultimo, bool) and 0 <= ultimo and ultimo + base < ja_tem:
        reinicio = f"o aparelho esta no id {ultimo} e o servidor ja tinha {ja_tem - base}"
    else:
        for origem_id, _maquina, ciclo, _ini, _fim, duracao, _obs in validos:
            if origem_id + base > ja_tem:
                break
            antigo = banco.ciclo_da_origem(dispositivo, origem_id + base)
            if antigo and (antigo["ciclo"] != ciclo or abs(float(antigo["duracao_s"]) - duracao) >= 0.15):
                reinicio = f"o id {origem_id} chegou com outro ciclo"
                break
    if not reinicio:
        return base
    banco.definir_base_origem(dispositivo, ja_tem)
    try:
        banco.registrar_alteracao(datetime.now().isoformat(timespec="seconds"), "coletor", dispositivo,
                                  f"dispositivo:{dispositivo}",
                                  f"Numeracao reiniciada no aparelho (memoria apagada?): {reinicio}. "
                                  f"Ids passam a contar a partir de {ja_tem + 1}.")
    except Exception:  # noqa: BLE001 - a auditoria nunca impede a gravacao
        pass
    return ja_tem


def _lugar_na_hora(atribuicoes, quando, setor, maquina):
    """(setor, maquina) da atribuicao do aparelho que cobria `quando`
    ("AAAA-MM-DD HH:MM:SS"); sem nenhuma, os de agora."""
    for a in reversed(atribuicoes):
        de = str(a["de"] or "").replace("T", " ")
        ate = str(a["ate"] or "").replace("T", " ")
        if de <= quando and (not ate or quando < ate):
            return a["setor"], a["maquina"]
    return setor, maquina
