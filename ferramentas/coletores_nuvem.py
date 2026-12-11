"""
Caminho duplo dos Coletores Individuais (2.0.0-alfa.30) - ver
docs/plano-comunicacao-redundante.md.

Antes, o Coletor Individual so falava com o notebook: com o notebook
desligado, a VPS (e quem acessa de fora) ficava sem os dados dele. Agora o
coletor tambem envia direto a VPS (firmware 4.0.0-alfa.10) - como o Coletor
Coletivo ja fazia - e so apaga da memoria o que OS DOIS confirmaram.

Para a VPS aceitar o coletor sem nunca ter a chave mestra:
  - o notebook manda a ela o CADASTRO dos Coletores Individuais
    (POST /api/nuvem/coletores, com a NUVEM_CHAVE): situacao, setor, maquina,
    nome, atribuicoes, base dos ids e - so dos ativos - as chaves DO APARELHO
    (derivadas, uma por coletor). A chave de um aparelho nao serve para
    nenhum outro e nao abre nada no notebook;
  - a VPS so aceita coletores que vieram nesse cadastro; ali nao ha adocao,
    comando nem troca de rede - so o recebimento dos ciclos;
  - a base dos ids vem do notebook: o mesmo ciclo tem a mesma chave
    (aparelho + id) nos dois servidores, e o historico que o notebook repassa
    nao duplica o que a VPS recebeu direto.

Tambem leva o ultimo contato que o notebook teve com cada coletor ("ha N
segundos" - os relogios dos dois computadores podem estar em fusos
diferentes): a lista de coletores da VPS fica certa mesmo para os coletores
que ainda so falam com o notebook.
"""

import hashlib
import json
from datetime import datetime, timedelta

import dispositivos
import setores as cadastro_setores
from receptor_push import chave_do_aparelho

VERSAO = 1
SEGREDO_CHAVES = "chaves_coletores_vps"  # SO na VPS: {"<id>": ["<chave>", ...]}
SITUACOES_ENVIADAS = ("ativo", "reserva", "bloqueado")
MAX_COLETORES = 500
INTERVALO_S = 60          # notebook: reenvia a cada 60 s se mudou (e a cada 10 min mesmo sem mudar)
REENVIAR_S = 600
VPS_ANTIGA_ESPERA_S = 1800  # VPS sem a rota (404): tenta de novo depois de 30 min


def _segundos_desde(iso, agora=None):
    try:
        return max(0, int(((agora or datetime.now()) - datetime.fromisoformat(str(iso))).total_seconds()))
    except (TypeError, ValueError):
        return None


# -- notebook ---------------------------------------------------------------

def cadastro_para_vps(banco, mestra, agora=None):
    """Corpo do POST /api/nuvem/coletores. Chaves so dos coletores ativos."""
    lista = []
    for d in banco.listar_dispositivos():
        if d["perfil"] != "unitario" or d["situacao"] not in SITUACOES_ENVIADAS:
            continue
        ident = d["dispositivo"]
        item = {
            "dispositivo": ident, "situacao": d["situacao"], "setor": d.get("setor"), "maquina": d.get("maquina"),
            "apelido": d.get("apelido") or "", "adotado_em": d.get("adotado_em"),
            "base_origem": banco.base_origem(ident),
            "atribuicoes": [{k: a[k] for k in ("setor", "maquina", "de", "ate")} for a in banco.atribuicoes(dispositivo=ident)],
            "contato_ha_s": _segundos_desde(d.get("ultimo_contato"), agora),
            "firmware": d.get("firmware"), "ip": d.get("ip"), "rssi": d.get("rssi"), "bssid": d.get("bssid"),
            "saude": d.get("saude") or {},
        }
        if d["situacao"] == "ativo":
            propria = (banco.chaves_do_aparelho(ident) or {}).get("chave")
            item["chaves"] = [c for c in (propria, chave_do_aparelho(mestra, ident) if mestra else None) if c]
        lista.append(item)
    # 2.1.0: os Coletores Coletivos (setor e situacao; sem chave - eles usam
    # a chave da VPS de sempre). Lista separada: a VPS 2.0.0 ignora a chave nova.
    coletivos = [{"dispositivo": d["dispositivo"], "situacao": d["situacao"], "setor": d.get("setor"),
                  "apelido": d.get("apelido") or ""}
                 for d in banco.listar_dispositivos() if d["perfil"] == "multi" and d["situacao"] in SITUACOES_ENVIADAS]
    return {"versao": VERSAO, "coletores": lista, "coletivos": coletivos}


def resumo_cadastro(corpo):
    """Hash do que importa (sem o "ha N segundos", que muda sempre)."""
    estavel = [{k: v for k, v in c.items() if k not in ("contato_ha_s", "saude", "rssi", "ip")} for c in corpo["coletores"]]
    estavel.append(corpo.get("coletivos") or [])
    return hashlib.sha256(json.dumps(estavel, sort_keys=True, default=str).encode("utf-8")).hexdigest()


# -- VPS --------------------------------------------------------------------

def _ler_chaves(banco):
    try:
        dados = json.loads(banco.obter_segredo(SEGREDO_CHAVES) or "{}")
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


def chaves_vps(banco, dispositivo):
    """As chaves aceitas para este coletor na VPS (lista; vazia = desconhecido)."""
    chaves = _ler_chaves(banco).get(dispositivo) or []
    return [c for c in chaves if isinstance(c, str) and c]


def _texto(valor, tamanho):
    return str(valor)[:tamanho] if valor not in (None, "") else None


def receber_cadastro(banco, corpo, agora=None):
    """VPS: aplica o cadastro mandado pelo notebook. Levanta ValueError se o
    corpo nao fizer sentido (nada e gravado)."""
    agora = agora or datetime.now()
    itens = corpo.get("coletores")
    if not isinstance(itens, list) or len(itens) > MAX_COLETORES:
        raise ValueError("coletores: lista invalida")
    validos = []
    for c in itens:
        if not isinstance(c, dict):
            raise ValueError("coletor invalido")
        ident = dispositivos.normalizar_id(c.get("dispositivo"))
        if ident is None or not ident.startswith("esp-"):
            raise ValueError("dispositivo invalido")
        situacao = c.get("situacao")
        if situacao not in SITUACOES_ENVIADAS:
            raise ValueError("situacao invalida")
        setor, maquina = c.get("setor"), c.get("maquina")
        if situacao == "ativo":
            if not cadastro_setores.slug_valido(str(setor or "")) or not isinstance(maquina, int) or not 1 <= maquina <= 64:
                raise ValueError("setor/maquina invalidos")
        validos.append((ident, c))
    coletivos = []  # 2.1.0
    for c in corpo.get("coletivos") or []:
        if not isinstance(c, dict):
            raise ValueError("coletivo invalido")
        ident = dispositivos.normalizar_id(c.get("dispositivo"))
        if ident is None or ident.startswith("esp-") or c.get("situacao") not in SITUACOES_ENVIADAS:
            raise ValueError("coletivo invalido")
        if c["situacao"] == "ativo" and not cadastro_setores.slug_valido(str(c.get("setor") or "")):
            raise ValueError("setor invalido")
        coletivos.append((ident, c))
    if len(coletivos) > MAX_COLETORES:
        raise ValueError("coletivos: lista invalida")
    chaves = {}
    recebidos = set()
    with dispositivos._trava_cadastro:
        for ident, c in validos:
            recebidos.add(ident)
            d = banco.obter_dispositivo(ident) or {"dispositivo": ident, "perfil": "unitario", "config_rev": 0, "saude": {}}
            d.update(perfil="unitario", situacao=c["situacao"],
                     setor=c.get("setor") if c["situacao"] == "ativo" else None,
                     maquina=c.get("maquina") if c["situacao"] == "ativo" else None,
                     apelido=str(c.get("apelido") or "")[:40], adotado_em=_texto(c.get("adotado_em"), 25))
            # contato: fica o mais recente (o que a VPS recebeu direto ou o do notebook)
            ha = c.get("contato_ha_s")
            if isinstance(ha, int) and ha >= 0:
                visto = (agora - timedelta(seconds=ha)).isoformat(timespec="seconds")
                if visto > str(d.get("ultimo_contato") or ""):
                    d.update(ultimo_contato=visto, firmware=_texto(c.get("firmware"), 20) or d.get("firmware"),
                             ip=_texto(c.get("ip"), 45) or d.get("ip"),
                             rssi=c.get("rssi") if isinstance(c.get("rssi"), int) else d.get("rssi"),
                             bssid=_texto(c.get("bssid"), 17) or d.get("bssid"),
                             saude={k: v for k, v in (c.get("saude") or {}).items() if isinstance(v, (int, float, str, bool))}
                             if isinstance(c.get("saude"), dict) else d.get("saude"))
            banco.salvar_dispositivo(d)
            base = c.get("base_origem")
            if isinstance(base, int) and base >= 0 and base != banco.base_origem(ident):
                banco.definir_base_origem(ident, base)
            atrib = [a for a in (c.get("atribuicoes") or []) if isinstance(a, dict)]
            banco.substituir_atribuicoes(ident, [
                (str(a.get("setor"))[:40], int(a.get("maquina")), str(a.get("de"))[:25], _texto(a.get("ate"), 25))
                for a in atrib if a.get("setor") and isinstance(a.get("maquina"), int) and a.get("de")])
            if c["situacao"] == "ativo":
                lista = [k for k in (c.get("chaves") or []) if isinstance(k, str) and 16 <= len(k) <= 128]
                if lista:
                    chaves[ident] = lista[:2]
        # 2.1.0: Coletivos - so situacao, setor e nome (nunca arquivados por
        # aqui: o envio direto do Coletivo nao pode parar por um cadastro atrasado)
        for ident, c in coletivos:
            d = banco.obter_dispositivo(ident) or {"dispositivo": ident, "perfil": "multi", "config_rev": 0, "saude": {}}
            d.update(perfil="multi", situacao=c["situacao"], setor=c.get("setor") if c["situacao"] == "ativo" else None,
                     maquina=None, apelido=str(c.get("apelido") or "")[:40])
            banco.salvar_dispositivo(d)
        # coletores individuais que sairam do cadastro do notebook: saem da lista aqui tambem
        for d in banco.listar_dispositivos():
            if d["perfil"] == "unitario" and d["dispositivo"] not in recebidos and d["situacao"] != dispositivos.ARQUIVADO:
                d.update(situacao=dispositivos.ARQUIVADO, setor=None, maquina=None)
                banco.salvar_dispositivo(d)
    banco.salvar_segredo(SEGREDO_CHAVES, json.dumps(chaves))
    return {"ok": True, "coletores": len(validos), "coletivos": len(coletivos), "comChave": len(chaves)}
