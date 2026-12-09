"""
Atualizacao do firmware dos Coletores Individuais em campanha (2.0.0-alfa.10).

Com ~50 aparelhos, uma atualizacao ruim para a coleta inteira. Por isso:

  1. Canario: primeiro 2 aparelhos. So segue quando eles voltam na versao
     nova e enviam normalmente por ESPERA_OK_S (10 min).
  2. Ondas de TAMANHO_ONDA (10) aparelhos, com a mesma conferencia.
  3. Parada automatica: um aparelho que falha (o download/SHA-256 falhou,
     reiniciou e continuou na versao antiga - o firmware 4.0.0-alfa.5 volta
     sozinho se a imagem nova nao conseguir falar com o servidor -, voltou
     da versao nova para a antiga, ficou sem sinal ou nao atualizou no prazo)
     para a campanha inteira. O painel mostra o motivo; "Continuar" pula os
     que falharam e segue; "Encerrar" termina.
  4. Maquina ligada: o firmware adia (no maximo 1 h); o prazo aqui e maior.

O comando "ota" vai na resposta do envio do aparelho (como o "Atualizar" de
um aparelho so). 2.0.0-alfa.13: a referencia (boots, ota_voltou) e tirada
quando o "ota" e de fato entregue, e erros/reinicios so contam em envios
DEPOIS da entrega - um texto antigo na saude ("voltou para esta versao",
o erro de uma tentativa anterior) ou um reinicio comum antes do pedido nao
param a campanha. Parada, nada vence nem falha ate "Continuar". Estado guardado no banco (segredo CAMPANHA): sobrevive a
reiniciar o app. Em memoria entre os envios; grava so quando muda.
"""

import copy
import json
import threading
from datetime import datetime

CHAVE = "campanha_ota"
CANARIO = 2
TAMANHO_ONDA = 10
ESPERA_OK_S = 600             # na versao nova e enviando normalmente por 10 min = ok
PRAZO_INSTALAR_S = 15 * 60     # pedido -> versao nova (download + reinicio + 1o envio)
PRAZO_ADIADA_S = 75 * 60       # maquina ligada: o firmware espera ate 1 h
SEM_SINAL_FALHA_S = 15 * 60    # sem contato depois do pedido
# textos de erro do firmware (saude.ota); "voltou para esta versao" fica de
# fora: e tratado pelo ota_voltou (o firmware repete esse texto em todo boot)
ERROS_DO_FIRMWARE = ("falhou", "falha", "nao confere", "incompleto", "sem espaco", "invalido")
TEXTO_VOLTOU = "voltou para esta versao"
SITUACOES_ALVO = ("ativo", "reserva", "novo")

_trava = threading.Lock()
_cache = {"carregado": False, "valor": None}


class ErroCampanha(Exception):
    pass


def _agora(agora=None):
    return agora or datetime.now()


def _iso(t):
    return t.isoformat(timespec="seconds")


def _seg(desde, agora):
    try:
        return (agora - datetime.fromisoformat(desde)).total_seconds()
    except (TypeError, ValueError):
        return 0.0


def _carregar(banco):
    if not _cache["carregado"]:
        try:
            valor = json.loads(banco.obter_segredo(CHAVE) or "null")
        except ValueError:
            valor = None
        _cache.update(carregado=True, valor=valor if isinstance(valor, dict) else None)
    return _cache["valor"]


def _salvar(banco, c):
    _cache.update(carregado=True, valor=c)
    banco.salvar_segredo(CHAVE, json.dumps(c, ensure_ascii=False))


def esquecer_cache():
    """Testes: o proximo acesso le o banco de novo."""
    _cache.update(carregado=False, valor=None)


def _ondas(alvos):
    ondas = [alvos[:CANARIO]]
    resto = alvos[CANARIO:]
    while resto:
        ondas.append(resto[:TAMANHO_ONDA])
        resto = resto[TAMANHO_ONDA:]
    return [o for o in ondas if o]


def _abrir_onda(c, indice, agora):
    c["onda"] = indice
    for d in c["ondas"][indice]:
        a = c["aparelhos"][d]
        if a["etapa"] == "espera":
            a.update(etapa="pedido", desde=_iso(agora), pedido_em=_iso(agora))


def iniciar(banco, meta, dispositivos, autor="", agora=None):
    """Comeca uma campanha com o firmware enviado ao painel (meta = {versao,
    sha256, ...}). Alvos: Coletores Individuais adotados, de reserva ou novos
    (2.0.0-alfa.13), nao bloqueados, com sinal e em versao diferente - o mesmo
    criterio de alvos_do_painel. Os sem sinal ficam de fora ("fora")."""
    from dispositivos import sem_sinal
    agora = _agora(agora)
    if not meta or not meta.get("sha256") or not meta.get("versao"):
        raise ErroCampanha("Envie antes o arquivo do firmware (.bin) em Máquinas → Coletores.")
    with _trava:
        c = _carregar(banco)
        if c and c.get("estado") in ("andando", "parada"):
            raise ErroCampanha("Já existe uma atualização em andamento — encerre-a antes.")
        alvos, fora = [], []
        for d in dispositivos:
            if d.get("perfil") != "unitario" or d.get("situacao") not in SITUACOES_ALVO:
                continue
            if d.get("firmware") == meta["versao"]:
                continue
            (fora if sem_sinal(d, agora) else alvos).append(d)
        if not alvos:
            raise ErroCampanha("Nenhum coletor com sinal para atualizar (todos já estão nesta versão ou sem sinal).")
        # canario: os de reserva e os novos primeiro (nao param maquina nenhuma)
        alvos.sort(key=lambda d: (d.get("situacao") == "ativo", d.get("setor") or "", d.get("maquina") or 0))
        ids = [d["dispositivo"] for d in alvos]
        c = {"versao": meta["versao"], "sha256": meta["sha256"], "estado": "andando", "motivo": "",
             "iniciada_em": _iso(agora), "autor": str(autor)[:80], "atualizada_em": _iso(agora),
             "ondas": _ondas(ids), "onda": 0,
             # entregue_contato/boots/voltou_antes: referencia tirada quando o "ota" e entregue
             "aparelhos": {d["dispositivo"]: {"etapa": "espera", "desde": _iso(agora), "erro": "",
                                              "entregue_contato": None, "boots": None, "voltou_antes": None}
                           for d in alvos},
             "fora": [d["dispositivo"] for d in fora]}
        _abrir_onda(c, 0, agora)
        _salvar(banco, c)
        return copy.deepcopy(c)


def _falhar(c, d, motivo, agora):
    a = c["aparelhos"][d]
    a.update(etapa="falhou", desde=_iso(agora), erro=motivo)
    if c["estado"] == "andando":
        c.update(estado="parada", motivo=f"{d}: {motivo}")


def _avancar(c, agora):
    """Onda atual toda ok (ou pulada): abre a proxima; acabou: concluida."""
    if c["estado"] != "andando":
        return
    onda = c["ondas"][c["onda"]]
    if all(c["aparelhos"][d]["etapa"] in ("ok", "pulado") for d in onda):
        if c["onda"] + 1 < len(c["ondas"]):
            _abrir_onda(c, c["onda"] + 1, agora)
        else:
            c.update(estado="concluida", motivo="", concluida_em=_iso(agora))


def _erro_informado(ota):
    return TEXTO_VOLTOU not in ota and any(p in ota for p in ERROS_DO_FIRMWARE)


def _conferir(c, d, registro, agora):
    """Atualiza a etapa do aparelho d pelo registro dele (firmware, saude,
    ultimo contato). Devolve True se mudou algo."""
    a = c["aparelhos"].get(d)
    if not a or a["etapa"] not in ("pedido", "adiada", "confirmando"):
        return False
    antes = dict(a)
    registro = registro or {}
    saude = registro.get("saude") or {}
    firmware = registro.get("firmware")
    ota = str(saude.get("ota") or "").lower()
    boots = saude.get("boots") if isinstance(saude.get("boots"), int) else None
    sem_contato = _seg(registro.get("ultimo_contato"), agora) if registro else SEM_SINAL_FALHA_S + 1
    parada = c["estado"] != "andando"
    if a["etapa"] in ("pedido", "adiada"):
        # envio feito depois de o "ota" ser entregue: so ele conta para erro/reinicio
        novo = bool(a.get("entregue_contato")) and str(registro.get("ultimo_contato") or "") > a["entregue_contato"]
        reiniciou = novo and isinstance(a.get("boots"), int) and boots is not None and boots > a["boots"]
        if firmware == c["versao"]:
            a.update(etapa="confirmando", desde=_iso(agora))
        elif parada:
            pass  # campanha parada: nada vence nem falha ate "Continuar" (que recomeca o prazo)
        elif sem_contato > SEM_SINAL_FALHA_S:
            _falhar(c, d, f"sem sinal há {int(sem_contato // 60)} min depois do pedido de atualização", agora)
        elif novo and _erro_informado(ota):
            _falhar(c, d, f"o aparelho informou: {saude.get('ota')}", agora)
        elif novo and saude.get("ota_voltou") and not a.get("voltou_antes"):
            _falhar(c, d, "a versão nova falhou e o aparelho voltou para a anterior", agora)
        elif reiniciou and a["etapa"] != "adiada":
            _falhar(c, d, "reiniciou e continuou na versão anterior (a nova não foi confirmada)", agora)
        else:
            if reiniciou:  # esperando a maquina parar: reinicio comum (energia), segue pedindo
                a["boots"] = boots
            if novo and "adiada" in ota and a["etapa"] != "adiada":
                a["etapa"] = "adiada"
            prazo = PRAZO_ADIADA_S if a["etapa"] == "adiada" else PRAZO_INSTALAR_S
            if _seg(a.get("pedido_em"), agora) > prazo:
                _falhar(c, d, f"não atualizou em {prazo // 60} min", agora)
    elif a["etapa"] == "confirmando":
        if firmware != c["versao"]:
            _falhar(c, d, f"voltou para a versão {firmware or '?'} depois de instalar a nova", agora)
        elif not saude.get("ota_pendente") and _seg(a["desde"], agora) >= ESPERA_OK_S:
            a.update(etapa="ok", desde=_iso(agora))
    return a != antes


def no_envio(banco, registro, agora=None):
    """Chamado a cada envio de um Coletor Individual (registro ja atualizado
    com firmware e saude). Devolve True se a resposta deve levar "ota"."""
    agora = _agora(agora)
    d = (registro or {}).get("dispositivo")
    with _trava:
        c = _carregar(banco)
        if not c or c.get("estado") not in ("andando", "parada") or d not in c.get("aparelhos", {}):
            return False
        mudou = _conferir(c, d, registro, agora)
        if mudou:
            _avancar(c, agora)
        a = c["aparelhos"][d]
        entregar = c["estado"] == "andando" and a["etapa"] in ("pedido", "adiada") and registro.get("firmware") != c["versao"]
        if entregar and not a.get("entregue_contato"):
            # 1a entrega do "ota": referencia para conferir os envios seguintes
            saude = registro.get("saude") or {}
            a.update(entregue_contato=str(registro.get("ultimo_contato") or _iso(agora)),
                     boots=saude.get("boots") if isinstance(saude.get("boots"), int) else None,
                     voltou_antes=bool(saude.get("ota_voltou")))
            mudou = True
        if mudou:
            c["atualizada_em"] = _iso(agora)
            _salvar(banco, c)
        return entregar


def situacao(banco, dispositivos=None, agora=None):
    """Para o painel: a campanha (ou None) com contagens; confere tambem os
    aparelhos que pararam de falar (sem envio, no_envio nao roda)."""
    agora = _agora(agora)
    with _trava:
        c = _carregar(banco)
        if not c:
            return None
        if c.get("estado") == "andando" and dispositivos is not None:
            por_id = {d["dispositivo"]: d for d in dispositivos}
            mudou = False
            for d in c["ondas"][c["onda"]]:
                mudou |= _conferir(c, d, por_id.get(d), agora)
            if mudou:
                _avancar(c, agora)
                c["atualizada_em"] = _iso(agora)
                _salvar(banco, c)
        contagem = {}
        for a in c["aparelhos"].values():
            contagem[a["etapa"]] = contagem.get(a["etapa"], 0) + 1
        # copia profunda: o painel serializa fora da trava enquanto outro envio muda o estado
        return {**copy.deepcopy(c), "contagem": contagem, "total": len(c["aparelhos"]), "totalOndas": len(c["ondas"])}


def parar(banco, motivo="parada pelo painel", agora=None):
    with _trava:
        c = _carregar(banco)
        if not c or c.get("estado") != "andando":
            raise ErroCampanha("Nenhuma atualização andando.")
        c.update(estado="parada", motivo=motivo, atualizada_em=_iso(_agora(agora)))
        _salvar(banco, c)
        return copy.deepcopy(c)


def continuar(banco, agora=None):
    """Retoma uma campanha parada: os que falharam sao pulados (continuam na
    versao antiga, podem ser atualizados um a um depois)."""
    agora = _agora(agora)
    with _trava:
        c = _carregar(banco)
        if not c or c.get("estado") != "parada":
            raise ErroCampanha("Nenhuma atualização parada.")
        for a in c["aparelhos"].values():
            if a["etapa"] == "falhou":
                a["etapa"] = "pulado"
            elif a["etapa"] in ("pedido", "adiada"):  # prazo e referencia recomecam
                a.update(desde=_iso(agora), pedido_em=_iso(agora), entregue_contato=None)
        c.update(estado="andando", motivo="", atualizada_em=_iso(agora))
        _avancar(c, agora)
        _salvar(banco, c)
        return copy.deepcopy(c)


def encerrar(banco, agora=None):
    with _trava:
        c = _carregar(banco)
        if not c:
            raise ErroCampanha("Nenhuma atualização para encerrar.")
        if c.get("estado") in ("andando", "parada"):
            c.update(estado="encerrada", motivo="encerrada pelo painel")
        elif c.get("estado") == "concluida":
            c["estado"] = "arquivada"  # o painel para de mostrar o resumo
        c["atualizada_em"] = _iso(_agora(agora))
        _salvar(banco, c)
        return copy.deepcopy(c)


def em_andamento(banco):
    with _trava:
        c = _carregar(banco)
        return bool(c and c.get("estado") in ("andando", "parada"))
