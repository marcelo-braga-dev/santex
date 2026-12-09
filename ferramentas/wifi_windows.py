"""
Wi-Fi do Windows para cadastrar Coletores Individuais sem USB (2.0.0-alfa.8).

Um Coletor Individual sem configuracao liga a rede de socorro COLETOR-xxxxxx
(xxxxxx = 6 ultimos do MAC; senha "coletor-xxxxxx" enquanto nao provisionado,
ou a AP_SENHA do .env depois). O computador da fabrica:
  1. procura essas redes (netsh wlan show networks);
  2. entra numa delas por alguns segundos (perfil temporario), fala com a
     placa em http://192.168.4.1 (le o id, grava rede/servidor/chave/hora);
  3. VOLTA para a rede em que estava - sempre, mesmo se algo falhar (finally).
Enquanto isso o computador fica fora da rede da fabrica (~20-30 s): a leitura
do Coletor Coletivo e o envio a VPS so atrasam (nada se perde).

So Windows (netsh). Usado por app/servidor.py (/coletores/wifi).
"""

import html
import os
import re
import subprocess
import tempfile
import time
import urllib.request

IP_COLETOR = "192.168.4.1"
PREFIXO = "COLETOR-"


class ErroWifi(Exception):
    pass


def _netsh(*args, timeout=20):
    """Saida do netsh como texto (o netsh escreve na pagina de codigo OEM)."""
    try:
        r = subprocess.run(["netsh", "wlan", *args], capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as erro:
        raise ErroWifi(f"netsh indisponível ({erro})") from None
    for codificacao in ("oem", "cp850", "utf-8"):
        try:
            return r.stdout.decode(codificacao), r.returncode
        except (LookupError, UnicodeDecodeError):
            continue
    return r.stdout.decode("latin-1", errors="replace"), r.returncode


def _campo(linha):
    """'    Estado    : conectado' -> ('estado', 'conectado')."""
    if ":" not in linha:
        return None, None
    chave, valor = linha.split(":", 1)
    return chave.strip().lower(), valor.strip()


def interpretar_interfaces(texto):
    """Saida de "netsh wlan show interfaces" (pt-BR ou en) ->
    [{"interface", "estado", "conectado", "ssid", "perfil"}]."""
    saida, atual = [], None
    for linha in texto.splitlines():
        chave, valor = _campo(linha)
        if chave in ("nome", "name"):
            atual = {"interface": valor, "estado": "", "conectado": False, "ssid": "", "perfil": ""}
            saida.append(atual)
        elif atual is None or chave is None:
            continue
        elif chave in ("estado", "state"):
            atual["estado"] = valor
            atual["conectado"] = valor.lower() in ("conectado", "connected")
        elif chave == "ssid":
            atual["ssid"] = valor
        elif chave in ("perfil", "profile"):
            atual["perfil"] = valor
    return saida


def interpretar_redes(texto):
    """Saida de "netsh wlan show networks mode=bssid" -> [{"ssid", "sinal"}]
    (sinal em %, o maior entre os BSSIDs da mesma rede)."""
    redes, atual = {}, None
    for linha in texto.splitlines():
        achou = re.match(r"^\s*SSID\s+\d+\s*:\s*(.*)$", linha)
        if achou:
            atual = achou.group(1).strip()
            redes.setdefault(atual, 0)
            continue
        chave, valor = _campo(linha)
        if atual is not None and chave in ("sinal", "signal"):
            numero = re.search(r"(\d+)", valor or "")
            if numero:
                redes[atual] = max(redes[atual], int(numero.group(1)))
    return [{"ssid": s, "sinal": v} for s, v in redes.items() if s]


def conexao_atual():
    texto, _ = _netsh("show", "interfaces")
    interfaces = interpretar_interfaces(texto)
    return next((i for i in interfaces if i["conectado"]), interfaces[0] if interfaces else None)


def listar_coletores():
    """[{"ssid", "sinal", "etiqueta"}] das redes de socorro por perto."""
    _netsh("show", "networks", "mode=bssid")  # a 1a leitura as vezes vem da busca anterior
    texto, _ = _netsh("show", "networks", "mode=bssid")
    saida = []
    for rede in interpretar_redes(texto):
        if rede["ssid"].upper().startswith(PREFIXO) and re.fullmatch(r"[0-9A-F]{6}", rede["ssid"][len(PREFIXO):].upper()):
            saida.append({**rede, "etiqueta": "CI-" + rede["ssid"][len(PREFIXO):].upper()})
    return sorted(saida, key=lambda r: -r["sinal"])


def senha_padrao(ssid):
    """A senha da rede de socorro de uma placa ainda nao provisionada."""
    return "coletor-" + ssid[len(PREFIXO):].upper()


def _perfil_xml(ssid, senha):
    e = html.escape
    return (f'<?xml version="1.0"?>\n<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">'
            f"<name>{e(ssid)}</name><SSIDConfig><SSID><name>{e(ssid)}</name></SSID></SSIDConfig>"
            f"<connectionType>ESS</connectionType><connectionMode>manual</connectionMode><MSM><security>"
            f"<authEncryption><authentication>WPA2PSK</authentication><encryption>AES</encryption><useOneX>false</useOneX>"
            f"</authEncryption><sharedKey><keyType>passPhrase</keyType><protected>false</protected>"
            f"<keyMaterial>{e(senha)}</keyMaterial></sharedKey></security></MSM></WLANProfile>")


def _esperar(condicao, segundos):
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        try:
            if condicao():
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1)
    return False


def _conectado_em(ssid):
    atual = conexao_atual()
    return bool(atual and atual["conectado"] and atual["ssid"] == ssid)


def _placa_responde():
    with urllib.request.urlopen(f"http://{IP_COLETOR}/info", timeout=3) as r:
        return r.status == 200


def com_coletor(ssid, senhas, funcao, log=lambda *_: None):
    """Entra na rede de socorro `ssid` (tentando as `senhas`), chama
    funcao(f"http://192.168.4.1") e devolve o resultado. SEMPRE volta para a
    rede de antes e apaga o perfil temporario."""
    atual = conexao_atual()
    if not atual:
        raise ErroWifi("este computador não tem adaptador Wi-Fi")
    interface = atual["interface"]
    volta = atual["perfil"] if atual["conectado"] else ""
    ultimo = "não consegui entrar na rede da placa"
    try:
        for senha in [s for s in senhas if s and 8 <= len(s) <= 63]:
            with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as arquivo:
                arquivo.write(_perfil_xml(ssid, senha))
            try:
                _netsh("add", "profile", f"filename={arquivo.name}", "user=current")
            finally:
                os.remove(arquivo.name)  # a senha nao fica em disco
            _netsh("connect", f"name={ssid}", f"ssid={ssid}", f"interface={interface}")
            log(f"entrando em {ssid}")
            if _esperar(lambda: _conectado_em(ssid), 20) and _esperar(_placa_responde, 15):
                return funcao(f"http://{IP_COLETOR}")
            ultimo = "a placa não respondeu na rede dela (senha da rede de socorro errada ou placa longe)"
        raise ErroWifi(ultimo)
    finally:
        _netsh("delete", "profile", f"name={ssid}")
        if volta:
            _netsh("connect", f"name={volta}", f"interface={interface}")
            if not _esperar(lambda: _conectado_em(volta) or (conexao_atual() or {}).get("perfil") == volta, 30):
                log(f"aviso: não voltou sozinho para {volta}")
