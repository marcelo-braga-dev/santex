"""
Cadastro das redes Wi-Fi dos coletores (2.0.0-alfa.25).

O painel do notebook cadastra as redes (nome e senha) uma vez e depois so
escolhe numa lista: ao gravar um coletor pela USB, ao cadastrar pelo Wi-Fi e
ao trocar a rede de um coletor.

Seguranca:
- fica so neste computador, na tabela "segredos" do banco (a mesma da rede
  guardada antes - "rede_coletores", que e migrada para ca); nunca vai para a
  VPS nem para o painel: a lista publica traz so o nome e se tem senha;
- a senha so sai do servidor para o coletor (pela USB, pela rede de socorro
  ou cifrada na troca de rede).
"""

import json
import secrets
import threading
import time

CHAVE = "redes_wifi"
LEGADO = "rede_coletores"  # ate a 2.0.0-alfa.24: uma rede so ("lembrar a rede")
MAX_REDES = 50

_trava = threading.Lock()


class ErroRede(Exception):
    """Mensagem para o painel."""


def _validar(ssid, senha):
    ssid = str(ssid or "").strip()
    senha = str(senha or "")
    if not ssid or len(ssid.encode("utf-8")) > 32:
        raise ErroRede("Nome da rede (SSID): de 1 a 32 caracteres.")
    if senha and not 8 <= len(senha.encode("utf-8")) <= 63:
        raise ErroRede("Senha do Wi-Fi: de 8 a 63 caracteres (ou vazia, para rede aberta).")
    return ssid, senha


def _ler(banco):
    try:
        dados = json.loads(banco.obter_segredo(CHAVE) or "[]")
    except ValueError:
        dados = []
    redes = [r for r in dados if isinstance(r, dict) and r.get("id") and r.get("ssid")] if isinstance(dados, list) else []
    if not redes:  # migra a rede guardada pelas versoes anteriores
        try:
            antiga = json.loads(banco.obter_segredo(LEGADO) or "{}")
        except ValueError:
            antiga = {}
        if isinstance(antiga, dict) and antiga.get("ssid"):
            redes = [{"id": secrets.token_hex(4), "ssid": antiga["ssid"], "senha": antiga.get("senha", ""),
                      "criadaEm": int(time.time())}]
            banco.salvar_segredo(CHAVE, json.dumps(redes))
    return redes


def _gravar(banco, redes):
    banco.salvar_segredo(CHAVE, json.dumps(redes))


def publica(banco, dispositivos=None):
    """Lista para o painel: sem a senha. dispositivos (opcional): conta os
    coletores que estao usando cada rede (a "rede" que eles informam)."""
    with _trava:
        redes = _ler(banco)
    uso = {}
    for d in dispositivos or []:
        nome = (d.get("saude") or {}).get("rede")
        if nome and d.get("situacao") != "arquivado":
            uso[nome] = uso.get(nome, 0) + 1
    return [{"id": r["id"], "ssid": r["ssid"], "temSenha": bool(r.get("senha")), "emUso": uso.get(r["ssid"], 0)}
            for r in sorted(redes, key=lambda x: x["ssid"].lower())]


def senha_de(banco, ssid):
    """A senha guardada da rede (pelo nome), ou None se nao estiver cadastrada."""
    with _trava:
        for r in _ler(banco):
            if r["ssid"] == ssid:
                return r.get("senha", "")
    return None


def salvar(banco, ssid, senha="", rede_id=None):
    """Cadastra (rede_id vazio) ou altera uma rede. Ao alterar, senha vazia
    mantem a senha que ja estava guardada."""
    ssid, senha = _validar(ssid, senha)
    with _trava:
        redes = _ler(banco)
        if any(r["ssid"] == ssid and r["id"] != rede_id for r in redes):
            raise ErroRede(f"A rede “{ssid}” já está cadastrada.")
        if rede_id:
            r = next((x for x in redes if x["id"] == rede_id), None)
            if r is None:
                raise ErroRede("Rede não encontrada (foi removida?).")
            r["ssid"] = ssid
            if senha:
                r["senha"] = senha
        else:
            if len(redes) >= MAX_REDES:
                raise ErroRede(f"No máximo {MAX_REDES} redes.")
            r = {"id": secrets.token_hex(4), "ssid": ssid, "senha": senha, "criadaEm": int(time.time())}
            redes.append(r)
        _gravar(banco, redes)
    return r["id"]


def lembrar(banco, ssid, senha):
    """Guarda (ou atualiza a senha de) uma rede usada ao gravar um coletor."""
    ssid, senha = _validar(ssid, senha)
    with _trava:
        redes = _ler(banco)
        r = next((x for x in redes if x["ssid"] == ssid), None)
        if r is None:
            if len(redes) >= MAX_REDES:
                return
            redes.append({"id": secrets.token_hex(4), "ssid": ssid, "senha": senha, "criadaEm": int(time.time())})
        elif senha:
            r["senha"] = senha
        _gravar(banco, redes)


def remover(banco, rede_id):
    with _trava:
        redes = _ler(banco)
        novas = [r for r in redes if r["id"] != rede_id]
        if len(novas) == len(redes):
            raise ErroRede("Rede não encontrada (já foi removida?).")
        _gravar(banco, novas)
        if not novas:  # nao deixa a migracao trazer a rede antiga de volta
            banco.salvar_segredo(LEGADO, "{}")
