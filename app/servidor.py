"""
Servidor HTTP embutido do aplicativo desktop: no MESMO processo, serve o
painel (arquivos estaticos de painel/) em "/" e a API de controle da
leitura (/status, /iniciar, /parar, /dados, /sincronizacao, /conexao...).
ferramentas/controle_leitura_server.py usa este mesmo modulo (sem janela).

Dentro do .exe gerado pelo PyInstaller nao ha um "python.exe" separado para
rodar monitor_serial.py como subprocesso (sys.executable aponta para o
proprio aplicativo) - por isso aqui a leitura roda como uma THREAD no mesmo
processo, chamando monitor_serial.monitorar() diretamente - ou
monitor_wifi.monitorar(), quando dados/conexao.json pede leitura pelo Wi-Fi
(ESP32 guardando os ciclos na propria flash).

Seguranca na rede: o painel abre em outros PCs/celulares (painel.local),
mas so ESTE computador altera configuracoes sem senha. Os outros so podem
alterar com o PIN definido em dados/seguranca.json:
    {"pin_remoto": "4821"}
Sem esse arquivo, os outros aparelhos ficam somente leitura.

Modo nuvem (VPS, acesso de fora da rede - ver ferramentas/nuvem.py e
docs/nuvem-vps.md): PAINEL_MODO=nuvem. Sem leitura do ESP32 (ele envia
sozinho para /api/nuvem/enviar), sem anuncio na rede local, painel com
login por SENHA UNICA (definida no notebook, chega aqui como hash junto com
a configuracao) e SEMPRE somente leitura - atras do proxy toda visita chega
de 127.0.0.1, que no modo local seria "este computador".
Variaveis: PAINEL_PORTA, PAINEL_ESCUTA, PAINEL_DADOS, NUVEM_CHAVE.
"""

import gzip
import hmac
import json
import mimetypes
import os
import re
import socket
import sys
import threading
import logging
import time
import urllib.error
import urllib.request
import platform
import shutil
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, quote, unquote, urlparse

from caminhos import dir_backup, dir_base_bundle, dir_dados_usuario

APP_VERSAO = "2.2.1"
MODO_NUVEM = os.environ.get("PAINEL_MODO", "").strip().lower() == "nuvem"
# porta padrao da web: http://painel.local (sem ":porta"); na VPS fica atras do Caddy
PORTA_SERVIDOR = int(os.environ.get("PAINEL_PORTA") or (8080 if MODO_NUVEM else 80))
# todas as placas de rede (acesso por outros PCs); na VPS so o Caddy, na mesma maquina
ENDERECO_ESCUTA = os.environ.get("PAINEL_ESCUTA") or ("127.0.0.1" if MODO_NUVEM else "::")
NUVEM_CHAVE = os.environ.get("NUVEM_CHAVE", "").strip()  # VPS: a mesma do .env da fabrica
TIMEOUT_CONEXAO_S = 30  # cliente parado no meio da requisicao nao prende uma thread para sempre
MAX_CORPO_BYTES = 1_000_000
ARQUIVO_SEGURANCA = "seguranca.json"
ROTAS_HARDWARE = ("/iniciar", "/parar", "/esp/acao", "/conexao", "/coletores/usb", "/coletores/firmware", "/coletores/wifi",
                  "/coletores/campanha", "/redes-wifi")  # nunca pela VPS

_BASE = dir_base_bundle()
PAINEL_DIR = os.path.normpath(os.path.join(_BASE, "painel"))
FERRAMENTAS_DIR = os.path.join(_BASE, "ferramentas")

sys.path.insert(0, FERRAMENTAS_DIR)
import backup_banco  # noqa: E402 (precisa do sys.path.insert acima)
import monitor_serial  # noqa: E402
import monitor_wifi  # noqa: E402
import nuvem  # noqa: E402
import setores as cadastro_setores  # noqa: E402
import dispositivos  # noqa: E402
import receptor_push  # noqa: E402
import provisionar_coletor  # noqa: E402
import wifi_windows  # noqa: E402
import campanha_ota  # noqa: E402 (2.0.0-alfa.10: atualizacao em ondas)
import redes_wifi  # noqa: E402 (2.0.0-alfa.25: cadastro das redes Wi-Fi dos coletores)
import firmware_coletor  # noqa: E402 (2.0.0-alfa.13: firmware embutido no app e gravacao pela USB)
import descoberta  # noqa: E402 (2.0.0-alfa.27: os coletores acham o painel sozinhos)
import coletores_nuvem  # noqa: E402 (2.0.0-alfa.30: caminho duplo dos Coletores Individuais)
from banco_dados import BancoDados, NOME_ARQUIVO, imagem_do_logo  # noqa: E402
from monitor_serial import SETOR_PADRAO  # noqa: E402

banco = BancoDados(os.path.join(dir_dados_usuario(), NOME_ARQUIVO))
limite = nuvem.LimiteTentativas() if MODO_NUVEM else None
# 2.0 (fase 2): assinaturas erradas no /api/v2/coletor, por IP
limite_coletor = nuvem.LimiteTentativas()
sessoes = nuvem.Sessoes(dir_dados_usuario()) if MODO_NUVEM else None
enviador_nuvem = None  # notebook: EnviadorConfig (configuracao -> VPS)

_thread_leitura = None
INICIADO_EM = datetime.now().isoformat(timespec="seconds")  # aba Sistema: ha quanto tempo o servidor esta no ar
_evento_parar = threading.Event()
_trava_leitura = threading.Lock()

_TIPOS_EXTRAS = {".ico": "image/x-icon"}

# CSV de /dados ja montado (e comprimido) para a versao atual dos ciclos de
# cada setor - varios aparelhos consultando a cada 5 s nao remontam o
# historico inteiro. {setor: {"versao", "bruto", "gzip"}}
_cache_csv = {}
_trava_cache = threading.Lock()


def esta_rodando():
    return _thread_leitura is not None and _thread_leitura.is_alive()


def iniciar():
    """Comeca a gravar ciclos reais no banco de dados persistente: pelo
    Wi-Fi se conexao.json tiver o endereco do ESP32, senao pela porta serial
    detectada automaticamente. Silenciosamente nao faz nada se ja estiver
    rodando ou se nenhuma porta serial for encontrada (o painel reflete
    isso pelo /status continuar "rodando": false)."""
    global _thread_leitura, _evento_parar
    with _trava_leitura:
        if esta_rodando():
            if not _evento_parar.is_set():
                return
            # leitura anterior ainda encerrando (ex.: troca de origem) - espera
            # ela terminar para nunca haver duas lendo ao mesmo tempo
            _thread_leitura.join(timeout=15)
            if _thread_leitura.is_alive():
                return
        enderecos = monitor_wifi.endereco_configurado(dir_dados_usuario())
        if enderecos is not None:  # lista vazia = so os enderecos padrao do ESP32
            alvo, origem = monitor_wifi.monitorar, enderecos
        else:
            alvo, origem = monitor_serial.monitorar, monitor_serial.encontrar_porta()
            if not origem:
                return
        _evento_parar = threading.Event()
        _thread_leitura = threading.Thread(
            target=alvo,
            args=(origem,),
            kwargs={"banco": banco, "parar_evento": _evento_parar, "log": lambda *_: None},
            name="leitura",
            daemon=True,
        )
        _thread_leitura.start()


def status_sincronizacao():
    """O que o painel mostra na barra de sincronizacao: origem dos dados,
    leitura rodando ou nao e, no Wi-Fi, a situacao gravada pelo monitor."""
    if MODO_NUVEM:
        return {**nuvem.status_nuvem(dir_dados_usuario()), "backup": backup_banco.status()}
    modo = monitor_wifi.modo_conexao(dir_dados_usuario())
    status = monitor_wifi.ler_status_sincronizacao(dir_dados_usuario()) if modo == "wifi" else {}
    extra = {"nuvem": enviador_nuvem.status()} if enviador_nuvem is not None else {}
    return {**status, **extra, "modo": modo, "rodando": esta_rodando(), "backup": backup_banco.status()}


def parar():
    """Pede para a leitura parar e espera ate 12 s (uma consulta ao ESP32
    pode estar no meio, com timeout de 8 s). Se ainda nao terminou, a
    thread fica registrada - iniciar() espera por ela antes de abrir outra."""
    global _thread_leitura
    with _trava_leitura:
        if not esta_rodando():
            return
        _evento_parar.set()
        _thread_leitura.join(timeout=12)
        if not _thread_leitura.is_alive():
            _thread_leitura = None


def _pin_remoto():
    try:
        with open(os.path.join(dir_dados_usuario(), ARQUIVO_SEGURANCA), "r", encoding="utf-8") as arquivo:
            pin = json.load(arquivo).get("pin_remoto", "")
    except (OSError, ValueError, AttributeError):
        return ""
    return str(pin).strip()


_ENDERECOS_LOCAIS = {"127.0.0.1", "::1"}
_cache_ips = {"ips": (), "em": 0.0}


def _enderecos_deste_pc():
    """IPv4 E IPv6 deste PC: o Windows abre http://painel.local preferindo
    IPv6, entao o painel aberto assim no proprio PC chega por um endereco
    IPv6 dele - sem isso, cairia em "somente leitura"."""
    from anuncio_rede import _ips_locais  # so no modo local (zeroconf nao e preciso na VPS)

    ips = set(_ips_locais())
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            ips.add(str(info[4][0]).split("%", 1)[0])
    except OSError:
        pass
    return tuple(ips)


SEGREDO_REDE_COLETORES = "rede_coletores"  # rede Wi-Fi dos coletores guardada neste PC (nunca vai para a VPS)
SEGREDO_FIRMWARE_COLETOR = "firmware_coletor"  # o .bin para a atualizacao pelo Wi-Fi (versao, sha256, tamanho)


_trava_wifi = threading.Lock()  # uma troca de rede por vez


def _chave_guardada(dispositivo):
    """A chave aprovada de um aparelho cadastrado sem USB (ou None)."""
    try:
        c = banco.chaves_do_aparelho(dispositivo)
    except Exception:  # noqa: BLE001
        return None
    return c.get("chave") if c else None


def _pasta_firmware():
    return os.path.join(dir_dados_usuario(), "firmware_coletor")


def _arquivo_firmware():
    caminho = os.path.join(_pasta_firmware(), firmware_coletor.ARQ_APP)
    return caminho if os.path.isfile(caminho) else None


def _meta_firmware_guardada():
    try:
        meta = json.loads(banco.obter_segredo(SEGREDO_FIRMWARE_COLETOR) or "null")
    except ValueError:
        return None
    return meta if isinstance(meta, dict) and meta.get("sha256") else None


def _firmware_coletor():
    """{versao, sha256, tamanho, enviadoEm, origem, usb} do firmware guardado,
    ou None. origem: "embutido" (veio com o app) ou "enviado" (pelo painel);
    usb: da para gravar uma placa pela USB com ele (2.0.0-alfa.13)."""
    if not _arquivo_firmware():
        return None
    meta = _meta_firmware_guardada()
    if meta is None:
        return None
    return {**meta, "origem": meta.get("origem", "enviado"),
            "usb": firmware_coletor.arquivos_usb(_pasta_firmware()) is not None}


_firmware_embutido_cache = []


def _firmware_embutido():
    """2.0.0-alfa.14: {versao, usb} do firmware que veio com o aplicativo (ou
    None). Lido uma vez: o .exe nao muda enquanto roda."""
    if not _firmware_embutido_cache:
        try:
            meta = firmware_coletor.ler_pasta(firmware_coletor.pasta_embutida())
        except Exception:  # noqa: BLE001
            meta = None
        _firmware_embutido_cache.append({k: meta[k] for k in ("versao", "usb")} if meta else None)
    return _firmware_embutido_cache[0]


def instalar_firmware_embutido():
    """2.0.0-alfa.13: ao iniciar, o firmware que veio com o app passa a ser o
    dos coletores quando e mais novo que o guardado (nunca no meio de uma
    atualizacao em ondas). Nunca impede o app de abrir."""
    if MODO_NUVEM:
        return None
    try:
        meta = firmware_coletor.instalar_embutido(_pasta_firmware(), _meta_firmware_guardada() if _arquivo_firmware() else None,
                                                  campanha_andando=campanha_ota.em_andamento(banco))
        if meta:
            banco.salvar_segredo(SEGREDO_FIRMWARE_COLETOR, json.dumps(meta))
            logging.getLogger("painel").info("Firmware do Coletor Individual %s instalado (veio com o app)", meta["versao"])
        return meta
    except Exception:  # noqa: BLE001
        logging.getLogger("painel").exception("Firmware embutido")
        return None


def _rede_coletores():
    """A ultima rede guardada (compatibilidade: o formulario USB/Wi-Fi ainda
    sugere uma). 2.0.0-alfa.25: as redes ficam no cadastro (redes_wifi)."""
    try:
        dados = json.loads(banco.obter_segredo(SEGREDO_REDE_COLETORES) or "{}")
        return dados if isinstance(dados, dict) else {}
    except ValueError:
        return {}


def _senha_rede_propria():
    """A senha gravada nos coletores para a rede propria (COLETOR-xxxxxx): a
    do .env (AP dos coletores) se tiver 8+ caracteres; senao "" = a padrao
    da placa (coletor-xxxxxx), que o painel monta pelo codigo."""
    senha = provisionar_coletor.senha_ap()
    return senha if senha and len(senha) >= 8 else ""


def _senha_da_rede(ssid, senha):
    """Senha digitada; vazia = a guardada no cadastro de redes (ou None)."""
    if senha:
        return senha
    guardada = redes_wifi.senha_de(banco, ssid)
    if guardada is not None:
        return guardada
    rede = _rede_coletores()
    return rede.get("senha", "") if rede.get("ssid") == ssid else ""


def _leitura_pelo_cabo():
    """A leitura do Coletor Coletivo pela USB esta ligada (ai nao se abre porta
    nenhuma: abrir reinicia a placa ligada nela)."""
    return monitor_wifi.modo_conexao(dir_dados_usuario()) == "serial" and esta_rodando()


def _situacao_usb(porta_servidor=PORTA_SERVIDOR):
    """GET /coletores/usb: portas, rede guardada (sem a senha) e enderecos
    deste servidor para o coletor - com a porta em que ESTE servidor atende
    (um servidor de teste numa porta diferente nunca sugere o de producao)."""
    porta = "" if porta_servidor == 80 else f":{porta_servidor}"
    servidores = [f"http://{ip}{porta}" for ip in provisionar_coletor.enderecos_deste_computador()]
    if porta_servidor == 80 and servidores:
        # 2.0.0-alfa.27: o nome na rede vem primeiro - nao depende do IP deste
        # computador (que o roteador pode trocar); o firmware 4.0.0-alfa.9 ainda
        # acha o servidor sozinho pelo farol se o nome falhar
        servidores.insert(0, f"http://{monitor_wifi.rede_app()['painel_nome_rede']}.local")
    rede = _rede_coletores()
    return {"ok": True, "portas": provisionar_coletor.listar_portas(), "servidores": servidores,
            "rede": {"ssid": rede.get("ssid", ""), "temSenha": bool(rede.get("senha"))},
            "redes": redes_wifi.publica(banco),
            "leituraPeloCabo": _leitura_pelo_cabo(), "temChaveMestra": bool(receptor_push.chave_mestra()),
            "firmware": _firmware_coletor(), "firmwareColetivo": _firmware_coletivo()}


def _firmware_coletivo():
    """2.1.0: o firmware do Coletor Coletivo que veio com o app ({versao,
    tamanho, usb}) ou None - gravado pela USB e atualizado pelo Wi-Fi."""
    meta = firmware_coletor.coletivo_embutido()
    return {k: meta[k] for k in ("versao", "tamanho", "usb")} if meta else None


def _setor_de_coletivo(slug):
    """2.1.0: setor lido por Coletor Coletivo (tipo de coleta "multi"):
    "rodando" depende da leitura dele. Antes: so o setor legado."""
    s = banco.obter_setor(slug)
    return bool(s and s.get("tipoColeta") == "multi") if s else slug == SETOR_PADRAO


def _cadastrar_maquina_do_aparelho(d, origem, autor):
    """Adotar numa maquina que o setor ainda nao tem cadastra a maquina (com o
    apelido do aparelho como nome) - entra na auditoria e sincroniza."""
    if d and d.get("situacao") == "ativo" and d.get("maquina") and str(d["maquina"]) not in banco.obter_maquinas(d["setor"]):
        nuvem.aplicar_config(banco, {"setor": d["setor"], "maquinas": {str(d["maquina"]): {
            "nome": d.get("apelido") or f"Máquina {d['maquina']}", "metrosPorMin": 0}}},
            SETOR_PADRAO, origem=origem, autor=autor)


def _informacoes_sistema(este_computador):
    """GET /sistema: versao, banco, backup, disco, coletores e sincronizacao.
    Caminhos de pastas e o nome do computador so para este computador (nunca
    pela VPS nem para outro aparelho da rede)."""
    detalhes = este_computador and not MODO_NUVEM
    nomes = {s["setor"]: s for s in banco.listar_setores()}
    est = banco.estatisticas_sistema()
    for item in est["porSetor"]:
        item["nome"] = nomes.get(item["setor"], {}).get("nome", item["setor"])
    lista = dispositivos.lista_para_painel(banco)
    contagem = {k: sum(1 for d in lista if d.get("situacao") == k) for k in ("novo", "ativo", "reserva", "bloqueado")}
    fw = None if MODO_NUVEM else _firmware_coletor()
    pasta_dados = dir_dados_usuario()
    try:
        uso = shutil.disk_usage(pasta_dados)
        disco = {"livreBytes": uso.free, "totalBytes": uso.total}
    except OSError:
        disco = None
    pasta_bk = dir_backup()
    backup = {**backup_banco.status(), **backup_banco.resumo_pasta(pasta_bk),
              "diarios": backup_banco.MANTER_DIARIOS, "mensais": backup_banco.MANTER_MENSAIS}
    if not detalhes:
        for chave in ("arquivo", "pasta_extra", "erro_extra"):
            backup.pop(chave, None)
    if MODO_NUVEM:
        st = nuvem.status_nuvem(dir_dados_usuario())
        sinc = {"tipo": "nuvem", **{k: st.get(k) for k in ("estado", "fonte", "ultima_sincronizacao", "ultimo_contato_notebook")}}
    else:
        env = enviador_nuvem.status() if enviador_nuvem is not None else {}
        hist = env.get("historico") or {}
        sinc = {"tipo": "fabrica", "ativo": bool(env.get("ativo")), "servidor": urlparse(env.get("url") or "").netloc,
                "ultimoEnvio": env.get("ultimo_envio", ""), "erro": env.get("erro", ""),
                "historico": {k: hist.get(k) for k in ("pendentes", "total_nuvem", "ultimo_envio", "erro")},
                "leitura": {"rodando": esta_rodando(), "modo": monitor_wifi.modo_conexao(dir_dados_usuario())}}
    resposta = {
        "app": {"versao": APP_VERSAO, "modo": "nuvem" if MODO_NUVEM else "fabrica", "iniciadoEm": INICIADO_EM,
                "agora": datetime.now().isoformat(timespec="seconds")},
        "banco": est,
        "disco": disco,
        "backup": backup,
        "setores": {"total": len(nomes), "ativos": sum(1 for s in nomes.values() if s.get("ativo")),
                    "maquinas": sum(len(banco.obter_maquinas(slug)) for slug in nomes)},
        "coletores": {**contagem, "total": len(lista),
                      "semSinal": sum(1 for d in lista if d.get("situacao") == "ativo" and d.get("semSinal")),
                      "individuais": sum(1 for d in lista if d.get("perfil") == "unitario"),
                      "coletivos": sum(1 for d in lista if d.get("perfil") == "multi"),
                      "firmwareDisponivel": (fw or {}).get("versao", "")},
        "sincronizacao": sinc,
    }
    if detalhes:
        resposta["computador"] = {"nome": socket.gethostname(), "sistema": platform.platform(terse=True),
                                  "python": platform.python_version(), "pastaDados": pasta_dados, "pastaBackup": pasta_bk}
    return resposta


def _eh_este_computador(ip):
    """True para acessos deste mesmo PC - por localhost ou pelo proprio IP
    na rede (ex.: abrindo http://painel.local aqui mesmo)."""
    ip = ip.split("%", 1)[0]
    if ip.startswith("::ffff:"):
        ip = ip[7:]
    if ip in _ENDERECOS_LOCAIS or ip.startswith("127."):
        return True
    agora = time.monotonic()
    if agora - _cache_ips["em"] > 60:  # o IP pode mudar (troca de rede)
        _cache_ips.update({"ips": _enderecos_deste_pc(), "em": agora})
    return ip in _cache_ips["ips"]


def _eh_loopback(ip):
    ip = ip.split("%", 1)[0]
    return ip in _ENDERECOS_LOCAIS or ip.startswith("127.") or ip.startswith("::ffff:127.")


def _resposta_setores():
    """GET /setores (e resposta do POST): o cadastro, o setor padrao e, por
    setor, quantas maquinas tem e se tem dados (com dados: so desativar)."""
    lista = banco.listar_setores()
    for s in lista:
        s["maquinas"] = len(banco.obter_maquinas(s["setor"]))
        s["temDados"] = banco.setor_tem_dados(s["setor"])
    return {"setores": lista, "padrao": cadastro_setores.setor_padrao(banco),
            "tiposColeta": list(cadastro_setores.TIPOS_COLETA)}


def _min_do_dia(hhmm):
    h, m = str(hhmm).split(":")
    return int(h) * 60 + int(m)


def _turno_decorrido_hoje_s(turnos, agora):
    """2.0.0-alfa.11: segundos de turno de hoje ja passados ate agora (cada
    turno conta uma vez; o que passa da meia-noite conta o trecho de hoje,
    inclusive o que veio de ontem). Sem refeicao e calendario: e a base
    aproximada do "uso dos turnos" da visao Fabrica."""
    agora_min = agora.hour * 60 + agora.minute + agora.second / 60
    hoje = (agora.weekday() + 1) % 7  # 0 = domingo, como nos turnos
    ontem = (hoje + 6) % 7
    trechos = []
    for t in turnos or []:
        def horario(dia):
            d = (t.get("dias") or {}).get(str(dia)) or {}
            return d.get("inicio", t["inicio"]), d.get("fim", t["fim"])
        try:
            ini, fim = (_min_do_dia(x) for x in horario(hoje))
            ini_o, fim_o = (_min_do_dia(x) for x in horario(ontem))
        except (ValueError, KeyError, AttributeError):
            continue
        if fim > ini:
            trechos.append((ini, fim))
        else:
            trechos.append((ini, 24 * 60))
        if fim_o <= ini_o:  # o turno de ontem passou da meia-noite
            trechos.append((0, fim_o))
    trechos.sort()
    total, fim_ate = 0.0, 0.0
    for ini, fim in trechos:  # sem contar duas vezes o que se sobrepoe
        ini, fim = max(ini, fim_ate), min(fim, agora_min)
        if fim > ini:
            total += fim - ini
            fim_ate = fim
    return round(total * 60)


def _rotulo(cadastro, n):
    """2.2.1: nome e numero na linha (so visual) de uma maquina do cadastro."""
    m = cadastro.get(str(n)) or {}
    return {k: v for k, v in (("nome", m.get("nome")), ("numero", m.get("numero"))) if v}


def _resumo_fabrica(agora=None):
    """2.0.0-alfa.11: GET /fabrica - um resumo por setor ativo para a visao
    Fabrica: maquinas, situacao agora (rodando / parada / sem sinal), tempo
    ligado de hoje (com os ciclos em andamento) e o uso dos turnos ate agora
    (aproximado: sem refeicao nem calendario - o rendimento exato fica no
    painel de cada setor)."""
    agora = agora or datetime.now()
    hoje = agora.strftime("%Y-%m-%d")
    meia_noite = agora.replace(hour=0, minute=0, second=0, microsecond=0)
    saida = []
    for s in banco.listar_setores(incluir_inativos=False):
        slug = s["setor"]
        cadastro = banco.obter_maquinas(slug)
        maquinas = [int(n) for n in cadastro]
        if _setor_de_coletivo(slug):
            rodando = nuvem.status_nuvem(dir_dados_usuario())["rodando"] if MODO_NUVEM else esta_rodando()
        else:
            rodando = True
        vivo = banco.obter_estado_ao_vivo(slug) if rodando else {}
        ligadas = paradas = sem_sinal = 0
        andamento_s = 0.0
        estados = []  # 2.2.1: situacao de cada maquina (quadradinhos dos cartoes de setor)
        for n in maquinas:
            info = vivo.get(str(n))
            if not rodando:
                estados.append({"n": n, "e": None, **_rotulo(cadastro, n)})
                continue
            if not info or (info.get("segundosSemSinal") or 0) > dispositivos.SEM_SINAL_S:
                sem_sinal += 1
                estados.append({"n": n, "e": "sem_sinal", **_rotulo(cadastro, n)})
            elif info.get("ligado"):
                ligadas += 1
                estados.append({"n": n, "e": "ligada", **_rotulo(cadastro, n)})
                try:
                    desde = datetime.fromisoformat(str(info.get("desde"))[:19])
                    andamento_s += max(0.0, (agora - max(desde, meia_noite)).total_seconds())
                except ValueError:
                    pass
            else:
                paradas += 1
                estados.append({"n": n, "e": "parada", **_rotulo(cadastro, n)})
        resumo = banco.resumo(slug, hoje, hoje, "dia")
        ligado_s = sum(l["segundosLigada"] for l in resumo) + andamento_s
        turno_s = _turno_decorrido_hoje_s(banco.obter_turnos(slug), agora)
        base = turno_s * len(maquinas)
        saida.append({"setor": slug, "nome": s["nome"], "tipoColeta": s["tipoColeta"], "maquinas": len(maquinas),
                      "aoVivo": rodando, "ligadas": ligadas, "paradas": paradas, "semSinal": sem_sinal, "estados": estados,
                      "ligadoHojeS": round(ligado_s), "turnoHojeS": turno_s,
                      "usoTurnosPct": round(min(100.0, ligado_s / base * 100), 1) if base > 0 else None})
    return {"setores": saida, "agora": agora.isoformat(timespec="seconds")}


def _csv_atual(setor, desde=None):
    """desde (2.0): so os ciclos que terminaram desse dia em diante - a
    janela que o painel pede nos setores novos (ver js do painel)."""
    versao = banco.versao_ciclos(setor)
    chave = (setor, desde or "")
    with _trava_cache:
        atual = _cache_csv.get(chave)
        if atual is None or atual["versao"] != versao:
            texto, ultimo = banco.csv_e_ultimo_id(setor, desde=desde)
            bruto = texto.encode("utf-8")
            atual = {"versao": versao, "bruto": bruto, "gzip": gzip.compress(bruto, 6), "ultimo": ultimo}
            if len(_cache_csv) >= 16:  # varias janelas (aparelhos em dias diferentes): nao cresce sem fim
                _cache_csv.clear()
            _cache_csv[chave] = atual
        return dict(atual)


def versao_numerica(versao):
    """"2.0.0-alfa.1" -> "2.0.0" (so a parte numerica)."""
    achou = re.match(r"\d+(?:\.\d+)*", str(versao or ""))
    return achou.group(0) if achou else ""


ROTAS_POR_SETOR = ("/dados", "/ao-vivo", "/config", "/api/v2/ciclos", "/api/v2/resumo")
_RE_DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_DIAS_CICLOS = 400  # /api/v2/ciclos: no maximo ~1 ano e pouco por pedido
MAX_DIAS_RESUMO = 3700  # /api/v2/resumo: ~10 anos (sao poucas linhas por dia)


def _dia_valido(texto):
    if not _RE_DIA.match(str(texto or "")):
        return None
    try:
        return datetime.strptime(texto, "%Y-%m-%d")
    except ValueError:
        return None


def _periodo_da_consulta(consulta, max_dias):
    """(de, ate, maquinas, erro) de ?de=AAAA-MM-DD&ate=AAAA-MM-DD&maquinas=1,2.
    Sem "ate" = hoje; sem "de" = o mesmo dia de "ate"."""
    ate_txt = consulta.get("ate", [""])[0] or datetime.now().strftime("%Y-%m-%d")
    de_txt = consulta.get("de", [""])[0] or ate_txt
    de, ate = _dia_valido(de_txt), _dia_valido(ate_txt)
    if de is None or ate is None:
        return None, None, None, "Use de/ate no formato AAAA-MM-DD."
    if de > ate:
        return None, None, None, "O início (de) é depois do fim (ate)."
    if (ate - de).days + 1 > max_dias:
        return None, None, None, f"Período longo demais (máximo de {max_dias} dias por pedido)."
    maquinas = []
    for parte in consulta.get("maquinas", [""])[0].split(","):
        if parte.strip():
            if not parte.strip().isdigit() or not 1 <= int(parte) <= 64:
                return None, None, None, "Máquinas: números de 1 a 64, separados por vírgula."
            maquinas.append(int(parte))
    return de_txt, ate_txt, maquinas, None


# ---------------------------------------------------------------------
# Programa remoto para download na VPS (PainelSantexRemoto.exe)
# ---------------------------------------------------------------------
ARQUIVO_APP_REMOTO = "PainelSantexRemoto.exe"  # nome interno (ASCII)
NOME_DOWNLOAD_APP_REMOTO = "Painel de Produção.exe"  # nome com que o arquivo chega ao usuario
_cache_app_remoto = {"chave": None, "info": None}


def _caminho_app_remoto():
    """Onde esta o .exe para download, em ordem: enviado a mao para a pasta
    de dados (/var/lib/painel-nuvem/app-remoto), instalado pelo
    vps/instalar.sh (/opt/painel-nuvem/app-remoto) ou o do repositorio
    (vps/app-remoto, rodando do clone). None = nao disponivel."""
    for pasta in (os.path.join(dir_dados_usuario(), "app-remoto"), os.path.join(_BASE, "app-remoto"),
                  os.path.join(_BASE, "vps", "app-remoto")):
        caminho = os.path.join(pasta, ARQUIVO_APP_REMOTO)
        if os.path.isfile(caminho):
            return caminho
    return None


def info_app_remoto():
    """{"disponivel", "versao", "tamanho", "atualizado_em"} - lido do .json ao
    lado do .exe (gerar/exe_remoto.py), com cache pela data do arquivo."""
    caminho = _caminho_app_remoto()
    if not caminho:
        return {"disponivel": False}
    estado = os.stat(caminho)
    chave = (caminho, estado.st_mtime_ns, estado.st_size)
    if _cache_app_remoto["chave"] != chave:
        try:
            with open(os.path.splitext(caminho)[0] + ".json", "r", encoding="utf-8") as arquivo:
                meta = json.load(arquivo)
        except (OSError, ValueError):
            meta = {}
        _cache_app_remoto.update(chave=chave, info={
            "disponivel": True, "tamanho": estado.st_size, "versao": str(meta.get("versao", ""))[:20],
            "atualizado_em": str(meta.get("gerado_em", ""))[:25], "url": "/app-remoto/" + ARQUIVO_APP_REMOTO,
            "nome": NOME_DOWNLOAD_APP_REMOTO,
            "icone": "/app-remoto/icone.png" if os.path.isfile(os.path.join(os.path.dirname(caminho), "icone.png")) else ""})
    return dict(_cache_app_remoto["info"])


class _SemCorpo:
    """Saida que descarta o corpo da resposta (requisicoes HEAD)."""

    closed = False

    def write(self, dados):
        return len(dados)

    def flush(self):
        pass

    def close(self):
        pass


class Handler(BaseHTTPRequestHandler):
    timeout = TIMEOUT_CONEXAO_S
    protocol_version = "HTTP/1.0"

    # -- autorizacao -----------------------------------------------------

    def _ip_cliente(self):
        """IP de quem pediu: atras do proxy da VPS (LiteSpeed/Caddy) vem no
        X-Forwarded-For. Vale o ULTIMO item - o que o proxy acrescentou; os
        anteriores vem do proprio cliente e podem ser inventados (trocar de
        "IP" a cada tentativa burlaria o bloqueio por senhas erradas)."""
        ip = self.client_address[0]
        encaminhado = self.headers.get("X-Forwarded-For", "")
        if encaminhado and _eh_loopback(ip):
            return encaminhado.split(",")[-1].strip() or ip
        return ip

    def end_headers(self):
        if MODO_NUVEM:  # painel publico na internet: protecoes do navegador
            self.send_header("X-Frame-Options", "DENY")  # nenhum site embute o painel (clickjacking)
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        super().end_headers()
        if self.command == "HEAD" and not hasattr(self, "_wfile_real"):
            # HEAD: mesmos cabecalhos do GET, corpo descartado
            self._wfile_real, self.wfile = self.wfile, _SemCorpo()

    def finish(self):
        if hasattr(self, "_wfile_real"):
            self.wfile = self._wfile_real
        super().finish()

    @staticmethod
    def _hashes_papeis():
        """Senha atual de cada papel; edicao so vale se o notebook deixar."""
        edicao = nuvem.dados_senha_edicao(banco).get("hash") if nuvem.edicao_remota_ativa(banco) else None
        return {"leitura": nuvem.dados_senha_remota(banco).get("hash"), "edicao": edicao}

    def _papel(self):
        """"local" fora da VPS; na VPS "leitura"/"edicao" pela sessao, ou None."""
        if not MODO_NUVEM:
            return "local"
        if hasattr(self, "_papel_cache"):
            return self._papel_cache
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:  # noqa: BLE001 - cookie malformado = sem sessao
            cookie = SimpleCookie()
        token = cookie[nuvem.COOKIE_SESSAO].value if nuvem.COOKIE_SESSAO in cookie else ""
        self._papel_cache = sessoes.papel(token, self._hashes_papeis())
        return self._papel_cache

    def _sessao_valida(self):
        return self._papel() is not None

    @staticmethod
    def _cookie_sessao(token):
        return (f"{nuvem.COOKIE_SESSAO}={token}; Path=/; Max-Age={nuvem.DIAS_SESSAO * 86400}; "
                "HttpOnly; Secure; SameSite=Lax")

    def _autorizar_visitante(self):
        """Modo nuvem: o painel e os dados so depois do login (senha unica).
        Sem sessao: a pagina inicial vira a tela de login e o resto responde
        401 (o painel recarrega e cai na tela de login). Devolve True se pode
        seguir; senao ja respondeu."""
        if not MODO_NUVEM:
            return True
        caminho = urlparse(self.path).path
        if self.command in ("GET", "HEAD") and caminho in ("/assets/logo.png", "/assets/icone-empresa.png"):
            return True  # o logo e o icone aparecem na propria tela de login
        if self._sessao_valida():
            return True
        if self.command in ("GET", "HEAD") and caminho in ("/", "/index.html"):
            self._responder_html(nuvem.pagina_login(senha_definida=any(self._hashes_papeis().values()),
                                                    app_remoto=info_app_remoto()))
        else:
            self._responder_json({"ok": False, "erro": "login"}, status=401)
        return False

    def _responder_html(self, html, status=200, cabecalhos=None):
        dados = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        for nome, valor in (cabecalhos or {}).items():
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _redirecionar(self, destino, cookie=None):
        self.send_response(303)
        self.send_header("Location", destino)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _login(self):
        """POST /login (VPS): confere a senha unica e abre a sessao (30 dias)."""
        ip = self._ip_cliente()
        if limite.bloqueado(ip):
            self._responder_html(nuvem.pagina_login("Muitas tentativas erradas. Aguarde 10 minutos."), status=429)
            return
        tamanho = min(int(self.headers.get("Content-Length", 0) or 0), 4096)
        bruto = self.rfile.read(tamanho).decode("utf-8", errors="replace") if tamanho else ""
        if "json" in self.headers.get("Content-Type", ""):
            try:
                senha = str(json.loads(bruto).get("senha", ""))
            except (ValueError, AttributeError):
                senha = ""
        else:
            senha = parse_qs(bruto).get("senha", [""])[0]
        hashes = self._hashes_papeis()
        for papel in ("edicao", "leitura"):  # edicao primeiro: as duas senhas sao diferentes
            if hashes[papel] and nuvem.verificar_senha(senha, hashes[papel]):
                self._redirecionar("/", self._cookie_sessao(sessoes.criar(hashes[papel], papel)))
                return
        edicao = nuvem.dados_senha_edicao(banco).get("hash")
        if not hashes["edicao"] and edicao and nuvem.verificar_senha(senha, edicao):
            self._responder_html(nuvem.pagina_login(
                "A edição remota está desligada no computador da fábrica. Use a senha de visualização."), status=403)
            return
        limite.falhou(ip)
        self._responder_html(nuvem.pagina_login("Senha incorreta.", senha_definida=any(hashes.values())), status=401)

    def _pode_editar(self):
        """Este computador (o mestre) sempre pode; os outros da rede local so
        com o PIN correto. Na VPS, so quem entrou com a senha de edicao."""
        if MODO_NUVEM:
            return self._papel() == "edicao"
        if _eh_este_computador(self.client_address[0]):
            return True
        pin = _pin_remoto()
        enviado = self.headers.get("X-Pin", "")
        return bool(pin) and hmac.compare_digest(pin.encode("utf-8"), enviado.encode("utf-8"))

    def _origem_confere(self):
        """Contra CSRF na VPS: edicao exige o cabecalho X-Painel-Edicao (um
        formulario de outro site nao consegue enviar) e, se o navegador mandar
        Origin, ele precisa ser este mesmo site."""
        if self.headers.get("X-Painel-Edicao", "") != "1":
            return False
        origem = self.headers.get("Origin", "")
        if not origem:
            return True
        hosts = {self.headers.get("Host", "")}
        if _eh_loopback(self.client_address[0]):  # atras do proxy
            hosts.add(self.headers.get("X-Forwarded-Host", "").split(",")[0].strip())
        return urlparse(origem).netloc in {h for h in hosts if h}

    def _negar_edicao(self):
        if MODO_NUVEM:
            self._responder_json({
                "ok": False, "erro": "somente_leitura", "pinConfigurado": False,
                "mensagem": "Seu acesso é só de visualização. Entre com a senha de edição para alterar.",
            }, status=403)
            return
        self._responder_json({
            "ok": False,
            "erro": "somente_leitura",
            "pinConfigurado": bool(_pin_remoto()),
            "mensagem": "Este aparelho está em modo somente leitura. Altere pelo computador do painel ou informe o PIN.",
        }, status=403)

    # -- respostas -------------------------------------------------------

    def _responder_json(self, corpo, status=200, cabecalhos=None, cors=True):
        dados = json.dumps(corpo).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        if not MODO_NUVEM and cors:  # na VPS o painel e do mesmo site: nada de CORS
            self.send_header("Access-Control-Allow-Origin", "*")
        for nome, valor in (cabecalhos or {}).items():
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_OPTIONS(self):
        self.send_response(204)
        if MODO_NUVEM:  # outro site nunca e liberado a chamar a VPS
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Pin, X-Painel-Edicao, If-None-Match, Authorization")
        self.send_header("Access-Control-Expose-Headers", "ETag")
        self.end_headers()

    def do_GET(self):
        try:
            self._get()
        except (ConnectionError, socket.timeout):
            pass  # cliente desistiu no meio - nada a fazer
        except Exception as erro:  # noqa: BLE001 - nunca derruba o servidor
            self._erro_interno(erro)

    def do_HEAD(self):
        """Monitores de disponibilidade (UptimeRobot etc.) usam HEAD - antes
        respondia 501 e o site parecia fora do ar."""
        self.do_GET()

    def do_POST(self):
        try:
            self._post()
        except (ConnectionError, socket.timeout):
            pass
        except Exception as erro:  # noqa: BLE001
            self._erro_interno(erro)

    def _erro_interno(self, erro):
        # detalhe completo no log - no notebook o app.log (main.py), na VPS o
        # journalctl -u painel-nuvem; na internet o visitante so ve "erro interno"
        logging.getLogger("painel").error("Erro interno em %s %s", self.command, urlparse(self.path).path,
                                          exc_info=(type(erro), erro, erro.__traceback__))
        mensagem = "erro interno" if MODO_NUVEM else f"{type(erro).__name__}: {erro}"
        try:
            self._responder_json({"ok": False, "erro": mensagem}, status=500)
        except Exception:  # noqa: BLE001 - conexao ja fechada
            pass

    def _get(self):
        if MODO_NUVEM and urlparse(self.path).path.startswith("/app-remoto"):
            self._responder_app_remoto()  # publico: o programa nao tem segredo nenhum (e pede a senha)
            return
        if not self._autorizar_visitante():
            return
        url = urlparse(self.path)
        consulta = parse_qs(url.query)
        setor = None
        if url.path in ROTAS_POR_SETOR:  # so as rotas por setor consultam o cadastro
            setor = cadastro_setores.resolver(banco, consulta.get("setor", [""])[0])
            if setor is None:
                self._responder_json({"ok": False, "erro": "setor_desconhecido",
                                      "mensagem": "Setor não encontrado."}, status=404)
                return
        if url.path == "/status":
            if MODO_NUVEM:
                s = nuvem.status_nuvem(dir_dados_usuario())
                self._responder_json({"rodando": s["rodando"], "modo": "nuvem", "modoServidor": "nuvem",
                                      "versao": APP_VERSAO, "podeEditar": self._pode_editar(), "pinConfigurado": False,
                                      "papel": self._papel(), "configRev": nuvem.versao_config()})
                return
            self._responder_json({
                "rodando": esta_rodando(),
                "modo": monitor_wifi.modo_conexao(dir_dados_usuario()),
                "modoServidor": "local",
                "versao": APP_VERSAO,
                "podeEditar": self._pode_editar(),
                "pinConfigurado": bool(_pin_remoto()),
                "papel": "local" if _eh_este_computador(self.client_address[0]) else "rede",
                "configRev": nuvem.versao_config(),
            })
        elif url.path == "/sincronizacao":
            self._responder_json(status_sincronizacao())
        elif url.path == "/dados":
            desde = consulta.get("desde", [""])[0]
            if desde and _dia_valido(desde) is None:
                self._responder_json({"ok": False, "erro": "desde: use AAAA-MM-DD."}, status=400)
                return
            apos = consulta.get("apos", [""])[0]
            if apos and not apos.isdigit():
                self._responder_json({"ok": False, "erro": "apos: id numérico."}, status=400)
                return
            if apos:
                self._responder_csv_novos(setor, desde or None, int(apos))
            else:
                self._responder_csv(setor, desde or None)
        elif url.path == "/api/v2/ciclos":
            self._responder_ciclos_periodo(setor, consulta)
        elif url.path == "/api/v2/resumo":
            self._responder_resumo(setor, consulta)
        elif url.path == "/setores":
            self._responder_json(_resposta_setores())
        elif url.path == "/fabrica":  # 2.0.0-alfa.11: todos os setores num resumo so
            self._responder_json(_resumo_fabrica())
        elif url.path == "/coletores/firmware.bin":  # 2.0.0-alfa.6: o coletor baixa daqui (rede local)
            caminho = _arquivo_firmware()
            if MODO_NUVEM or not caminho:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            with open(caminho, "rb") as arquivo:
                dados = arquivo.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
        elif url.path == "/coletores/wifi":  # 2.0.0-alfa.8: coletores sem configuracao por perto (so neste PC)
            if MODO_NUVEM or not _eh_este_computador(self.client_address[0]):
                self._responder_json({"ok": False, "erro": "Só no computador da fábrica."}, status=403)
                return
            try:
                coletores, conexao, erro = wifi_windows.listar_coletores(), wifi_windows.conexao_atual(), ""
            except wifi_windows.ErroWifi as e:
                coletores, conexao, erro = [], None, str(e)
            situacao = _situacao_usb(self.server.server_address[1])
            self._responder_json({"ok": True, "coletores": coletores, "conexao": conexao, "erro": erro,
                                  "servidores": situacao["servidores"], "rede": situacao["rede"],
                                  "temChaveMestra": situacao["temChaveMestra"]})
        elif url.path == "/coletores/usb":  # 2.0.0-alfa.6: preparar coletor pelo painel (so neste PC)
            if MODO_NUVEM or not _eh_este_computador(self.client_address[0]):
                self._responder_json({"ok": False, "erro": "Só no computador da fábrica (onde a placa está na USB)."}, status=403)
                return
            if consulta.get("progresso"):  # 2.0.0-alfa.13: o painel acompanha a gravacao
                self._responder_json({"ok": True, **provisionar_coletor.progresso()})
                return
            self._responder_json(_situacao_usb(self.server.server_address[1]))
        elif url.path == "/redes-wifi":  # 2.0.0-alfa.25: cadastro das redes Wi-Fi (sem as senhas)
            if MODO_NUVEM or not _eh_este_computador(self.client_address[0]):
                self._responder_json({"ok": False, "erro": "As redes Wi-Fi ficam só no computador da fábrica."}, status=403)
                return
            self._responder_json({"ok": True, "redes": redes_wifi.publica(banco, banco.listar_dispositivos())})
        elif url.path == "/sistema":  # 2.0.0-alfa.8: aba Sistema das Configuracoes
            self._responder_json(_informacoes_sistema(_eh_este_computador(self.client_address[0])))
        elif url.path == "/dispositivos":  # 2.0 (fase 2): coletores; na VPS so leitura
            self._responder_json({"dispositivos": dispositivos.lista_para_painel(banco),
                                  "alertas": dispositivos.alertas(banco),
                                  "semSinalS": dispositivos.SEM_SINAL_S, "podeAlterar": not MODO_NUVEM,
                                  "firmwareColetor": None if MODO_NUVEM else _firmware_coletor(),
                                  "firmwareColetivo": firmware_coletor.VERSAO_COLETIVO,
                                  "firmwareColetivoInfo": None if MODO_NUVEM else _firmware_coletivo(),  # 2.1.0
                                  # 2.0.0-alfa.27: o .bin do Coletor Coletivo que veio com o app (atualizar com um clique)
                                  "firmwareColetivoEmbutido": bool(not MODO_NUVEM and _eh_este_computador(self.client_address[0])
                                                                   and firmware_coletor.coletivo_embutido()),
                                  "firmwareEmbutido": None if MODO_NUVEM else _firmware_embutido(),
                                  "campanha": None if MODO_NUVEM else campanha_ota.situacao(banco, banco.listar_dispositivos()),
                                  "esteComputador": _eh_este_computador(self.client_address[0]),
                                  # 2.1.0: aviso "coletor em outra rede" (so para este computador)
                                  "ipsLocais": (provisionar_coletor.enderecos_deste_computador()
                                                if not MODO_NUVEM and _eh_este_computador(self.client_address[0]) else []),
                                  # 2.0.0-alfa.26: senha da rede propria dos coletores (so para este computador)
                                  "senhaRedePropria": (_senha_rede_propria() if not MODO_NUVEM and _eh_este_computador(self.client_address[0])
                                                       else None)})
        elif url.path == "/ao-vivo":
            if _setor_de_coletivo(setor):  # setor de Coletor Coletivo: depende da leitura dele (ou do envio direto a VPS)
                rodando = nuvem.status_nuvem(dir_dados_usuario())["rodando"] if MODO_NUVEM else esta_rodando()
            else:
                # 2.0.0-alfa.4: setor de Coletores Individuais - cada aparelho envia
                # sozinho; "sem sinal" sai do ultimo contato de cada maquina
                rodando = True
            # 2.0.0-alfa.12: repetidor / rede fora que atinge este setor (faixa na Visao geral)
            try:
                rede = [a for a in dispositivos.alertas(banco) if a["tipo"] in ("rede", "repetidor") and setor in a.get("setores", [])]
            except Exception:  # noqa: BLE001 - o alerta nunca derruba o ao vivo
                rede = []
            self._responder_json({"rodando": rodando, "maquinas": banco.obter_estado_ao_vivo(setor), "rede": rede})
        elif url.path == "/esp/diagnostico":
            if MODO_NUVEM:
                self._responder_json({"ok": False, "status": status_sincronizacao(),
                                      "erro": "O diagnóstico do controlador só está disponível no computador do painel, na rede da empresa."})
            else:
                self._responder_json(monitor_wifi.diagnostico_esp(status_sincronizacao()))
        elif url.path == "/config":
            config = nuvem.config_do_setor(banco, setor)
            config["setor"] = setor
            if not MODO_NUVEM and self._pode_editar():  # notebook: situacao das senhas remotas (nunca o hash)
                config["acessoRemoto"] = {**nuvem.status_senha_remota(banco),
                                          "url": nuvem.config_nuvem_app(dir_dados_usuario())["url"]}
            elif MODO_NUVEM and self._papel() == "edicao":
                config["acessoRemoto"] = {**nuvem.status_senha_remota(banco), "url": ""}
            config["configRev"] = nuvem.versao_config()
            self._responder_json(config)
        elif url.path == "/alteracoes":
            if not self._pode_editar():
                self._negar_edicao()
                return
            avisos = enviador_nuvem.avisos() if enviador_nuvem is not None else []
            self._responder_json({"alteracoes": banco.ultimas_alteracoes(50), "avisos": avisos})
        elif url.path == "/acesso-remoto/senhas":
            if not self._so_este_computador():
                return
            self._responder_json({"ok": True, "senhas": nuvem.senhas_guardadas(banco)}, cors=False)
        else:
            self._responder_estatico(url.path)

    def _so_este_computador(self):
        """1.7.2: o texto das senhas remotas so aparece no proprio painel do
        computador da fabrica - nunca na VPS, num aparelho da rede (nem com o
        PIN) ou num site aberto no navegador deste PC: exige localhost no Host
        (contra DNS rebinding), nenhuma Origin de fora e o cabecalho do painel;
        a resposta sai sem CORS."""
        host = (self.headers.get("Host") or "").lower()
        nome_host = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
        origem = self.headers.get("Origin")
        origem_ok = origem is None or urlparse(origem).hostname in ("localhost", "127.0.0.1", "::1")
        if (MODO_NUVEM or not _eh_este_computador(self.client_address[0])
                or nome_host not in ("localhost", "127.0.0.1", "[::1]")
                or not origem_ok or self.headers.get("X-Painel-Edicao") != "1"):
            self._responder_json({"ok": False, "erro": "Só no painel do computador da fábrica."}, status=403, cors=False)
            return False
        return True

    def _responder_app_remoto(self):
        """VPS: GET /app-remoto (informacoes) e /app-remoto/PainelSantexRemoto.exe."""
        caminho_url = urlparse(self.path).path.rstrip("/")
        info = info_app_remoto()
        if caminho_url == "/app-remoto":
            self._responder_json(info)
            return
        caminho = _caminho_app_remoto()
        icone = os.path.join(os.path.dirname(caminho), "icone.png") if caminho else ""
        if caminho_url == "/app-remoto/icone.png" and os.path.isfile(icone):
            with open(icone, "rb") as arquivo:
                dados = arquivo.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
            return
        if caminho_url != "/app-remoto/" + ARQUIVO_APP_REMOTO or not caminho:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.microsoft.portable-executable")
        # nome com acento: filename* (RFC 6266) + alternativa ASCII para navegadores antigos
        self.send_header("Content-Disposition", 'attachment; filename="Painel de Producao.exe"; '
                         f"filename*=UTF-8''{quote(NOME_DOWNLOAD_APP_REMOTO)}")
        self.send_header("Content-Length", str(info["tamanho"]))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(caminho, "rb") as arquivo:
            while True:
                bloco = arquivo.read(256 * 1024)
                if not bloco:
                    break
                self.wfile.write(bloco)

    def _responder_ciclos_periodo(self, setor, consulta):
        """2.0: GET /api/v2/ciclos?setor=&de=&ate=&maquinas=&formato=csv|json -
        os ciclos que terminaram entre os dias de e ate (inclusive). CSV no
        mesmo formato do /dados (o painel ja sabe ler)."""
        de, ate, maquinas, erro = _periodo_da_consulta(consulta, MAX_DIAS_CICLOS)
        if erro:
            self._responder_json({"ok": False, "erro": erro}, status=400)
            return
        texto = banco.csv_do_setor(setor, desde=de, ate=ate, maquinas=maquinas)
        if consulta.get("formato", ["csv"])[0] == "json":
            linhas = texto.splitlines()[1:]
            ciclos = []
            for linha in linhas:
                p = linha.split(",")
                ciclos.append({"maquina": int(p[0]), "ciclo": int(p[1]), "duracaoS": float(p[4]),
                               "obs": ",".join(p[5:-1]), "fim": p[-1].replace("T", " ") or None})
            self._responder_json({"setor": setor, "de": de, "ate": ate, "ciclos": ciclos})
            return
        dados = texto.encode("utf-8")
        usar_gzip = "gzip" in self.headers.get("Accept-Encoding", "") and len(dados) > 1024
        if usar_gzip:
            dados = gzip.compress(dados, 6)
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        if usar_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _responder_resumo(self, setor, consulta):
        """2.0: GET /api/v2/resumo?setor=&de=&ate=&agrupar=dia|maquina|dia_maquina
        &maquinas= - ciclos e tempo ligado somados do resumo_dia (rapido mesmo
        com anos de historico). Por turno ainda nao: as regras de turno
        (pausas, calendario, turno que passa da meia-noite) ficam no painel."""
        de, ate, maquinas, erro = _periodo_da_consulta(consulta, MAX_DIAS_RESUMO)
        agrupar = consulta.get("agrupar", ["dia"])[0]
        if not erro and agrupar not in ("dia", "maquina", "dia_maquina"):
            erro = ("Agrupar por turno ainda não está disponível no servidor." if agrupar == "turno"
                    else "agrupar: dia, maquina ou dia_maquina.")
        if erro:
            self._responder_json({"ok": False, "erro": erro}, status=400)
            return
        linhas = banco.resumo(setor, de, ate, agrupar, maquinas)
        self._responder_json({"setor": setor, "de": de, "ate": ate, "agrupar": agrupar, "linhas": linhas,
                              "totais": {"ciclos": sum(l["ciclos"] for l in linhas),
                                         "segundosLigada": round(sum(l["segundosLigada"] for l in linhas), 1)}})

    def _responder_csv(self, setor, desde=None):
        """Historico completo em CSV. Com If-None-Match igual a versao atual
        responde 304 (sem corpo) - o painel consulta a cada 5 s, mas o
        historico so muda quando chega um ciclo novo. Comprimido com gzip
        quando o navegador aceita (CSV encolhe ~6x)."""
        atual = _csv_atual(setor, desde)
        etag = f'"{setor}-{desde or "tudo"}-{atual["versao"]}"'
        if self.headers.get("If-None-Match", "") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("X-Ultimo-Id", str(atual["ultimo"]))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "ETag, X-Ultimo-Id")
            self.end_headers()
            return
        usar_gzip = "gzip" in self.headers.get("Accept-Encoding", "")
        self._enviar_csv(atual["gzip"] if usar_gzip else atual["bruto"], usar_gzip, atual["ultimo"], etag)

    def _responder_csv_novos(self, setor, desde, apos):
        """2.0 (fase 2): GET /dados?setor=&desde=&apos=<id> - so os ciclos com
        id > apos (o painel acrescenta ao que ja tem). Sem cache nem ETag: a
        consulta pelo indice setor+id e instantanea, e sem nada novo a
        resposta e so o cabecalho do CSV."""
        texto, ultimo = banco.csv_e_ultimo_id(setor, desde=desde, apos=apos)
        bruto = texto.encode("utf-8")
        usar_gzip = "gzip" in self.headers.get("Accept-Encoding", "") and len(bruto) > 1024
        self._enviar_csv(gzip.compress(bruto, 6) if usar_gzip else bruto, usar_gzip, ultimo)

    def _enviar_csv(self, dados, usar_gzip, ultimo, etag=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("X-Ultimo-Id", str(ultimo))  # 2.0: o painel pede os novos a partir dele
        if usar_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Expose-Headers", "ETag, X-Ultimo-Id")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _responder_logo_empresa(self, caminho_url):
        """Logo enviado em Identidade visual (config_extra "logo"): substitui o
        assets/logo.png em todo lugar (painel, PDF, login da VPS, programa
        remoto). O icone do navegador e o enviado ou, sem ele, o proprio logo.
        Devolve False quando nao ha logo guardado (serve o arquivo padrao)."""
        try:
            extras = banco.obter_extras(SETOR_PADRAO)
        except Exception:  # noqa: BLE001 - banco indisponivel: arquivo padrao
            return False
        img = None
        if caminho_url == "/assets/icone-empresa.png":
            img = imagem_do_logo(extras, "icone")
        if img is None:
            img = imagem_do_logo(extras, "logo")
        if img is None:
            if caminho_url != "/assets/icone-empresa.png":
                return False
            caminho_padrao = os.path.join(PAINEL_DIR, "assets", "logo.png")
            if not os.path.isfile(caminho_padrao):
                return False
            with open(caminho_padrao, "rb") as arquivo:
                img = (arquivo.read(), "image/png")
        dados, tipo = img
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(dados)
        return True

    def _responder_estatico(self, caminho_url):
        """Serve o painel (index.html, assets/logo.png, ...) direto da
        pasta painel/ - e como o painel passa a ser aberto, em vez de
        file://, pra evitar qualquer restricao de fetch/XHR que alguns
        webviews impoem a paginas abertas como arquivo local."""
        if caminho_url == "/":
            caminho_url = "/index.html"
        if caminho_url in ("/assets/logo.png", "/assets/icone-empresa.png") and self._responder_logo_empresa(caminho_url):
            return

        alvo = os.path.normpath(os.path.join(PAINEL_DIR, unquote(caminho_url).lstrip("/")))
        partes = os.path.relpath(alvo, PAINEL_DIR).split(os.sep)
        oculto = any(p.startswith(("_", ".")) for p in partes)  # painel/_backup/ etc. nunca sao servidos
        if not (alvo == PAINEL_DIR or alvo.startswith(PAINEL_DIR + os.sep)) or oculto or not os.path.isfile(alvo):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        tipo, _ = mimetypes.guess_type(alvo)
        tipo = tipo or _TIPOS_EXTRAS.get(os.path.splitext(alvo)[1], "application/octet-stream")
        # Sem "charset=utf-8" o WebView2 adivinha a codificacao sozinho e
        # corrompe os acentos (o HTML e sempre salvo em UTF-8 neste projeto).
        if tipo.startswith("text/") or tipo in ("application/javascript", "application/json"):
            tipo += "; charset=utf-8"
        with open(alvo, "rb") as arquivo:
            dados = arquivo.read()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        # no-cache: o navegador sempre confere - depois de atualizar o app,
        # nenhum aparelho fica preso na versao antiga do painel.
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _corpo_json(self):
        tamanho = int(self.headers.get("Content-Length", 0) or 0)
        if not tamanho:
            return {}
        if tamanho > MAX_CORPO_BYTES:
            raise ValueError("corpo grande demais")
        corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
        return corpo if isinstance(corpo, dict) else {}

    def _post(self):
        rota = urlparse(self.path).path
        if MODO_NUVEM and rota.startswith("/api/nuvem/"):
            self._post_nuvem(rota)
            return
        if rota == "/api/v2/coletor/cadastro":  # 2.0.0-alfa.8: cadastro sem USB (aprovado no painel)
            self._cadastro_coletor()
            return
        if rota == "/api/v2/coletor":  # 2.0: coletores autenticam pela assinatura (sem PIN nem login)
            # 2.0.0-alfa.30: a VPS tambem recebe - so dos coletores que o notebook mandou no cadastro
            self._post_coletor()
            return
        if MODO_NUVEM and rota == "/login":
            self._login()
            return
        if MODO_NUVEM and rota == "/logout":
            self._redirecionar("/", f"{nuvem.COOKIE_SESSAO}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")
            return
        if not self._autorizar_visitante():
            return
        if rota == "/esp/firmware/embutido":  # 2.0.0-alfa.27: o firmware do Coletor Coletivo que veio com o app
            if not self._so_este_computador():
                return
            meta = firmware_coletor.coletivo_embutido()
            if not meta:
                self._responder_json({"ok": False, "mensagem": "Este aplicativo não trouxe o firmware do Coletor Coletivo "
                                      "(envie o .bin em Diagnóstico do Coletor Coletivo → Atualizar firmware)."}, status=400, cors=False)
                return
            with open(meta["caminho"], "rb") as arquivo:
                dados = arquivo.read()
            r = monitor_wifi.atualizar_firmware_esp(status_sincronizacao(), dados, firmware_coletor.ARQ_COLETIVO, dir_dados_usuario())
            self._responder_json(r, status=200 if r.get("ok") else 400, cors=False)
            return
        if rota == "/esp/firmware":  # 1.7.4: atualizar o firmware do ESP32 pelo painel deste computador
            if not self._so_este_computador():
                return
            try:
                tamanho = int(self.headers.get("Content-Length", 0) or 0)
            except ValueError:
                tamanho = 0
            if not 0 < tamanho <= monitor_wifi.TAMANHO_MAX_FIRMWARE:
                mensagem = (monitor_wifi.validar_firmware(b"") if tamanho <= 0 else
                            "Arquivo grande demais para o controlador — use o coletor_coletivo.ino.bin "
                            "(não o .merged.bin).")
                self._responder_json({"ok": False, "mensagem": mensagem}, status=400, cors=False)
                return
            self.connection.settimeout(120)  # 1,3 MB pela rede local
            dados = self.rfile.read(tamanho)
            nome = unquote(self.headers.get("X-Arquivo", "") or "firmware.bin")
            r = monitor_wifi.atualizar_firmware_esp(status_sincronizacao(), dados, nome, dir_dados_usuario())
            self._responder_json(r, status=200 if r.get("ok") else 400, cors=False)
            return
        if rota == "/acesso-remoto/guardar":  # 1.7.2: guarda o texto de uma senha remota que ja vale
            if not self._so_este_computador():
                return
            try:
                corpo = self._corpo_json()
            except (ValueError, UnicodeDecodeError):
                corpo = {}
            papel = corpo.get("papel")
            if papel not in ("leitura", "edicao"):
                self._responder_json({"ok": False, "erro": "papel inválido"}, status=400, cors=False)
                return
            if not nuvem.guardar_senha_texto(banco, papel, corpo.get("senha", "")):
                self._responder_json({"ok": False, "erro": "Essa não é a senha em vigor — nada foi guardado. "
                                      "Se ninguém lembra, defina uma nova acima."}, status=400, cors=False)
                return
            self._responder_json({"ok": True, "senhas": nuvem.senhas_guardadas(banco)}, cors=False)
            return
        if rota == "/backup":  # 2.0.0-alfa.9: backup agora e pasta da copia extra (aba Sistema)
            if not self._so_este_computador():
                return
            try:
                corpo = self._corpo_json()
            except (ValueError, UnicodeDecodeError):
                corpo = {}
            acao = corpo.get("acao")
            if acao == "agora":
                backup_banco.fazer_backup_do_dia(banco, dir_dados_usuario(), forcar=True, pasta=dir_backup())
                s = backup_banco.status()
                self._responder_json({"ok": not s["erro"], "erro": s["erro"], "backup": s},
                                     status=200 if not s["erro"] else 500, cors=False)
            elif acao == "pasta_extra":
                erro = backup_banco.definir_pasta_extra(dir_dados_usuario(), corpo.get("pasta", ""))
                if not erro and str(corpo.get("pasta") or "").strip():  # ja faz a primeira copia la
                    backup_banco.fazer_backup_do_dia(banco, dir_dados_usuario(), pasta=dir_backup())
                self._responder_json({"ok": not erro, "erro": erro, "backup": backup_banco.status()},
                                     status=200 if not erro else 400, cors=False)
            else:
                self._responder_json({"ok": False, "erro": "ação inválida"}, status=400, cors=False)
            return
        if rota not in ("/iniciar", "/parar", "/config", "/esp/acao", "/conexao", "/setores", "/dispositivos", "/coletores/usb",
                        "/coletores/firmware", "/coletores/wifi", "/coletores/campanha", "/redes-wifi"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if MODO_NUVEM and rota in ROTAS_HARDWARE:
            self._responder_json({"ok": False, "erro": "so_no_computador_do_painel",
                                  "mensagem": "Leitura e controlador só pelo computador da fábrica."}, status=403)
            return
        if not self._pode_editar():
            self._negar_edicao()
            return
        if MODO_NUVEM and not self._origem_confere():
            self._responder_json({"ok": False, "erro": "origem"}, status=403)
            return
        if rota == "/iniciar":
            iniciar()
            self._responder_json({"rodando": esta_rodando()})
        elif rota == "/parar":
            parar()
            self._responder_json({"rodando": esta_rodando()})
        elif rota == "/config":
            self._salvar_config()
        elif rota == "/setores":
            self._salvar_setores()
        elif rota == "/dispositivos":
            self._salvar_dispositivos()
        elif rota == "/coletores/usb":
            self._coletor_usb()
        elif rota == "/coletores/firmware":
            self._receber_firmware_coletor()
        elif rota == "/coletores/wifi":
            self._coletor_wifi()
        elif rota == "/coletores/campanha":
            self._campanha_ota()
        elif rota == "/redes-wifi":
            self._salvar_redes_wifi()
        elif rota == "/esp/acao":
            try:
                corpo = self._corpo_json()
            except (ValueError, UnicodeDecodeError):
                corpo = {}
            self._responder_json(monitor_wifi.acao_esp(status_sincronizacao(), str(corpo.get("acao", ""))))
        elif rota == "/conexao":
            self._salvar_conexao()

    def _post_coletor(self):
        """2.0 (fase 2): POST /api/v2/coletor - ver ferramentas/receptor_push.py."""
        ip = self._ip_cliente() if MODO_NUVEM else self.client_address[0]
        if ip.lower().startswith("::ffff:"):  # IPv4 num socket IPv6 (dual-stack): "::ffff:192.168.15.7" -> "192.168.15.7"
            ip = ip[7:]
        try:
            tamanho = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            tamanho = -1
        if not 0 < tamanho <= receptor_push.MAX_CORPO:
            self._responder_json({"ok": False, "erro": "tamanho do corpo"}, status=413 if tamanho > 0 else 400, cors=False)
            return
        corpo = self.rfile.read(tamanho)
        limite_id = ip
        if MODO_NUVEM:
            # 2.0.0-alfa.30: na VPS todos os coletores da fabrica chegam pelo MESMO IP
            # publico - o bloqueio conta por aparelho (um com problema nao tranca os
            # outros) e um aparelho que o notebook ainda nao mandou no cadastro recebe
            # "desconhecido" (nada e gravado; o coletor nao segura a memoria por isso)
            try:
                ident = dispositivos.normalizar_id(json.loads(corpo.decode("utf-8")).get("dispositivo"))
            except (ValueError, UnicodeDecodeError, AttributeError):
                ident = None
            limite_id = f"{ip}|{ident}"
            if ident and not coletores_nuvem.chaves_vps(banco, ident):
                self._responder_json({"ok": True, "nuvem": True, "adotado": False, "ack_ate": 0, "desconhecido": True,
                                      "hora": int(time.time()), "comando": None}, cors=False)
                return
        if limite_coletor.bloqueado(limite_id):
            self._responder_json({"ok": False, "erro": "muitas tentativas"}, status=429, cors=False)
            return
        # VPS (2.0.0-alfa.30): nunca a mestra - so as chaves de cada aparelho mandadas pelo notebook
        mestra = "" if MODO_NUVEM else receptor_push.chave_mestra()
        guardada = (lambda ident: coletores_nuvem.chaves_vps(banco, ident)) if MODO_NUVEM else _chave_guardada
        try:
            dados, dispositivo = receptor_push.autenticar(self.headers, corpo, mestra, chave_guardada=guardada)
            chave = receptor_push.chave_que_assinou(self.headers, corpo, mestra, dispositivo, chave_guardada=guardada)
            status, resposta = receptor_push.processar(banco, dados, dispositivo, ip, chave=chave, nuvem=MODO_NUVEM)
        except receptor_push.ErroColetor as erro:
            if erro.erro == "assinatura":
                limite_coletor.falhou(limite_id)
            resposta = erro.resposta()
            dispositivo = getattr(erro, "dispositivo", None)
            if erro.erro == "relogio" and dispositivo:  # 2.0.0-alfa.27: o aparelho confere quem respondeu
                chave = receptor_push.chave_que_assinou(self.headers, corpo, mestra, dispositivo, chave_guardada=guardada)
                if chave:
                    resposta["srv_assinatura"] = receptor_push.assinatura_servidor(chave, self.headers.get("X-Ts"), dispositivo)
            self._responder_json(resposta, status=erro.status, cors=False)
            return
        if status == 200 and not resposta.get("comando") and not MODO_NUVEM:
            # 2.0.0-alfa.10: campanha em ondas - o aparelho da vez recebe "ota"
            # ate aparecer na versao nova (o firmware adia com a maquina ligada)
            try:
                if campanha_ota.no_envio(banco, banco.obter_dispositivo(dispositivo)):
                    resposta["comando"] = "ota"
            except Exception:  # noqa: BLE001 - a campanha nunca atrapalha o recebimento dos ciclos
                logging.getLogger("painel").exception("Campanha de atualizacao")
        if resposta.get("comando") == "ota":  # 2.0.0-alfa.6: atualizar o firmware pelo Wi-Fi
            meta = _firmware_coletor()
            if meta:
                host = str(self.headers.get("Host") or "").strip() or f"{socket.gethostbyname(socket.gethostname())}:{PORTA_SERVIDOR}"
                resposta.update(ota_url=f"http://{host}/coletores/firmware.bin", ota_sha256=meta["sha256"], ota_versao=meta["versao"])
            else:
                resposta["comando"] = None
        if chave:  # 2.0.0-alfa.27: prova de que e o painel desta fabrica (firmware 4.0.0-alfa.9 confere)
            resposta["srv_assinatura"] = receptor_push.assinatura_servidor(chave, self.headers.get("X-Ts"), dispositivo)
        self._responder_json(resposta, status=status, cors=False)

    def _coletor_wifi(self):
        """2.0.0-alfa.8: POST /coletores/wifi {acao: "cadastrar", ssidColetor,
        ssid, senha, lembrar, servidor, setor?, maquina?, apelido?} - entra na
        rede de socorro da placa (COLETOR-xxxxxx), grava rede/servidor/chave/
        hora pelo http://192.168.4.1/provisionar e VOLTA para a rede de antes."""
        if not _eh_este_computador(self.client_address[0]):
            self._responder_json({"ok": False, "erro": "Só no computador da fábrica."}, status=403)
            return
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            self._responder_json({"ok": False, "erro": "JSON invalido"}, status=400)
            return
        origem, autor = self._origem_autor()
        alvo = str(corpo.get("ssidColetor") or "").strip()
        if not re.fullmatch(r"COLETOR-[0-9A-Fa-f]{6}", alvo):
            self._responder_json({"ok": False, "erro": "Escolha a rede do coletor (COLETOR-xxxxxx)."}, status=400)
            return
        ssid = str(corpo.get("ssid") or "").strip()
        senha = _senha_da_rede(ssid, str(corpo.get("senha") or ""))
        servidor = str(corpo.get("servidor") or "").strip().rstrip("/")
        mestra = receptor_push.chave_mestra()
        erro_validacao = ("falta a chave-mestra dos coletores" if not mestra else
                          "informe a rede Wi-Fi" if not ssid or len(ssid) > 32 else
                          "senha da rede Wi-Fi: de 8 a 63 caracteres" if senha and not 8 <= len(senha) <= 63 else
                          "servidor precisa começar com http://" if not servidor.startswith("http://") else "")
        if erro_validacao:
            self._responder_json({"ok": False, "erro": erro_validacao[:1].upper() + erro_validacao[1:] + "."}, status=400)
            return
        ap_senha = provisionar_coletor.senha_ap()

        def gravar(base):
            with urllib.request.urlopen(base + "/info", timeout=5) as resp:
                info = json.loads(resp.read().decode("utf-8"))
            dispositivo = dispositivos.normalizar_id(info.get("dispositivo"))
            if not dispositivo or not dispositivo.startswith("esp-"):
                raise wifi_windows.ErroWifi("a placa não respondeu como um Coletor Individual")
            pedido = {"ssid": ssid, "senha": senha, "servidor": servidor,
                      "chave": receptor_push.chave_do_aparelho(mestra, dispositivo),
                      "apsenha": ap_senha if ap_senha and len(ap_senha) >= 8 else "",
                      "hora": provisionar_coletor.hora_local_epoch()}
            req = urllib.request.Request(base + "/provisionar", data=json.dumps(pedido).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    resposta = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    raise wifi_windows.ErroWifi("o firmware da placa é antigo (sem cadastro pelo Wi-Fi): grave o 4.0.0-alfa.4 "
                                                "ou mais novo pela USB uma vez") from None
                raise wifi_windows.ErroWifi(f"a placa recusou a configuração (HTTP {e.code})") from None
            if not resposta.get("ok"):
                raise wifi_windows.ErroWifi(resposta.get("erro") or "a placa recusou a configuração")
            return {**info, "dispositivo": dispositivo, "provisionado": True, "ssid": ssid, "servidor": servidor}

        try:
            with _trava_wifi:
                st = wifi_windows.com_coletor(alvo, [wifi_windows.senha_padrao(alvo), ap_senha], gravar)
        except wifi_windows.ErroWifi as erro:
            self._responder_json({"ok": False, "erro": str(erro)[:1].upper() + str(erro)[1:] + "."}, status=400)
            return
        self._concluir_preparo(corpo, st, ssid, senha, origem, autor)

    def _cadastro_coletor(self):
        """POST /api/v2/coletor/cadastro - ver receptor_push.pedir_cadastro. So
        no servidor local; limitado por IP."""
        if MODO_NUVEM:
            self._responder_json({"ok": False, "erro": "nao encontrado"}, status=404, cors=False)
            return
        ip = self.client_address[0]
        if ip.lower().startswith("::ffff:"):
            ip = ip[7:]
        if limite_coletor.bloqueado(ip):
            self._responder_json({"ok": False, "erro": "muitas tentativas"}, status=429, cors=False)
            return
        try:
            tamanho = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            tamanho = -1
        if not 0 < tamanho <= 4096:
            self._responder_json({"ok": False, "erro": "tamanho do corpo"}, status=400, cors=False)
            return
        status, resposta = receptor_push.pedir_cadastro(banco, self.rfile.read(tamanho), ip)
        if status == 400:
            limite_coletor.falhou(ip)
        self._responder_json(resposta, status=status, cors=False)

    def _campanha_ota(self):
        """2.0.0-alfa.10: POST /coletores/campanha {acao: iniciar | parar |
        continuar | encerrar} - atualizacao dos Coletores Individuais em ondas
        (ferramentas/campanha_ota.py)."""
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            corpo = {}
        acao = corpo.get("acao")
        origem, autor = self._origem_autor()
        try:
            if acao == "iniciar":
                campanha_ota.iniciar(banco, _firmware_coletor(), banco.listar_dispositivos(), autor)
                banco.registrar_alteracao(datetime.now().isoformat(timespec="seconds"), origem, autor, "campanha_ota",
                                          f"Atualização dos coletores iniciada (versão {(_firmware_coletor() or {}).get('versao', '?')})")
            elif acao == "parar":
                campanha_ota.parar(banco)
            elif acao == "continuar":
                campanha_ota.continuar(banco)
            elif acao == "encerrar":
                campanha_ota.encerrar(banco)
            else:
                raise campanha_ota.ErroCampanha("Ação inválida.")
        except campanha_ota.ErroCampanha as erro:
            self._responder_json({"ok": False, "erro": str(erro)}, status=400)
            return
        self._responder_json({"ok": True, "campanha": campanha_ota.situacao(banco, banco.listar_dispositivos())})

    def _receber_firmware_coletor(self):
        """POST /coletores/firmware (corpo = o .bin): guarda o firmware que os
        Coletores Individuais vao baixar pelo Wi-Fi."""
        try:
            tamanho = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            tamanho = 0
        if campanha_ota.em_andamento(banco):  # 2.0.0-alfa.10: nunca troca o arquivo no meio das ondas
            # 2.0.0-alfa.13: le (e descarta) o corpo antes de responder - fechar com dados
            # nao lidos manda um RST e o painel mostraria "Servidor indisponivel"
            if 0 < tamanho <= provisionar_coletor.TAMANHO_MAX_FIRMWARE + 1:
                self.rfile.read(tamanho)
            else:
                self.close_connection = True
            self._responder_json({"ok": False, "erro": "Há uma atualização em ondas em andamento: encerre-a antes de enviar outro firmware."},
                                 status=409)
            return
        if not 0 < tamanho <= provisionar_coletor.TAMANHO_MAX_FIRMWARE + 1:
            self._responder_json({"ok": False, "erro": "Arquivo vazio ou grande demais para ser um firmware."}, status=400)
            return
        dados = self.rfile.read(tamanho)
        try:
            meta = provisionar_coletor.ler_firmware_bin(dados)
        except provisionar_coletor.ErroProvisionamento as erro:
            self._responder_json({"ok": False, "erro": str(erro)[:1].upper() + str(erro)[1:] + "."}, status=400)
            return
        pasta = os.path.join(dir_dados_usuario(), "firmware_coletor")
        os.makedirs(pasta, exist_ok=True)
        with open(os.path.join(pasta, "coletor_individual.bin"), "wb") as arquivo:
            arquivo.write(dados)
        meta["enviadoEm"] = datetime.now().isoformat(timespec="seconds")
        meta["origem"] = "enviado"
        banco.salvar_segredo(SEGREDO_FIRMWARE_COLETOR, json.dumps(meta))
        self._responder_json({"ok": True, "firmwareColetor": _firmware_coletor()})

    def _post_nuvem(self, rota):
        """VPS: recebe do ESP32 (/api/nuvem/enviar) e do notebook
        (/api/nuvem/config). Chave errada -> 403 (o ESP32 e o notebook
        mostram "chave recusada")."""
        if rota not in ("/api/nuvem/enviar", "/api/nuvem/config", "/api/nuvem/historico", "/api/nuvem/ping", "/api/nuvem/coletores"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        ip = self._ip_cliente()
        # Chave certa passa sempre: tentativas erradas de terceiros (no mesmo
        # IP ou com o IP mascarado pelo proxy) nunca travam o ESP32/notebook.
        if not nuvem.chave_confere(NUVEM_CHAVE, self.headers.get("X-Chave-Nuvem", "")):
            if limite.bloqueado(ip):
                self._responder_json({"ok": False, "erro": "muitas tentativas"}, status=429)
                return
            limite.falhou(ip)
            self._responder_json({"ok": False, "erro": "chave invalida"}, status=403)
            return
        if rota == "/api/nuvem/ping":  # so confere a chave (teste da instalacao), nao grava nada
            # 2.0: "versao" so com numeros (o notebook 1.7.x faz int() em cada
            # parte e um "-alfa.1" o faria achar que a VPS e antiga); a
            # versao inteira vai em "versaoCompleta"
            self._responder_json({"ok": True, "versao": versao_numerica(APP_VERSAO), "versaoCompleta": APP_VERSAO})
            return
        try:
            corpo = self._corpo_json()
            if rota == "/api/nuvem/enviar":
                resposta = nuvem.receber_do_esp(banco, dir_dados_usuario(), SETOR_PADRAO, corpo, ip)
            elif rota == "/api/nuvem/historico":
                resposta = nuvem.receber_historico(banco, dir_dados_usuario(), corpo, SETOR_PADRAO)
            elif rota == "/api/nuvem/coletores":  # 2.0.0-alfa.30: cadastro dos Coletores Individuais
                resposta = coletores_nuvem.receber_cadastro(banco, corpo)
            else:
                resposta = nuvem.receber_config(banco, dir_dados_usuario(), corpo, SETOR_PADRAO)
        except (ValueError, UnicodeDecodeError) as erro:
            self._responder_json({"ok": False, "erro": str(erro)}, status=400)
            return
        self._responder_json(resposta)

    def _origem_autor(self):
        if MODO_NUVEM:
            return "nuvem", f"edição remota ({self._ip_cliente()})"
        # o proprio computador da fabrica, ou um aparelho da rede com o PIN
        return "notebook", ("notebook" if _eh_este_computador(self.client_address[0])
                            else f"rede local ({self.client_address[0]})")

    def _salvar_setores(self):
        """2.0: POST /setores {"acao": "criar"|"editar"|"apagar", ...}."""
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            self._responder_json({"ok": False, "erro": "JSON invalido"}, status=400)
            return
        origem, autor = self._origem_autor()
        try:
            setor = nuvem.alterar_setores(banco, str(corpo.get("acao", "")), corpo, origem, autor)
        except cadastro_setores.ErroSetor as erro:
            self._responder_json({"ok": False, "erro": str(erro)}, status=400)
            return
        if enviador_nuvem is not None:  # chega a VPS sem esperar a proxima troca
            threading.Thread(target=enviador_nuvem.enviar_agora, daemon=True).start()
        self._responder_json({"ok": True, "setor": setor, **_resposta_setores(), "configRev": nuvem.versao_config()})

    def _salvar_dispositivos(self):
        """2.0 (fase 2): POST /dispositivos {"acao": adotar|trocar|liberar|
        bloquear|desbloquear|renomear, ...}. So no computador da fabrica (a
        VPS so mostra o cadastro). Adotar numa maquina que ainda nao existe
        no setor cadastra a maquina pela configuracao (sincroniza com a VPS)."""
        if MODO_NUVEM:
            self._responder_json({"ok": False, "erro": "Aparelhos só pelo computador da fábrica."}, status=403)
            return
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            self._responder_json({"ok": False, "erro": "JSON invalido"}, status=400)
            return
        origem, autor = self._origem_autor()
        acao = str(corpo.get("acao", ""))
        if acao == "rede" and not _eh_este_computador(self.client_address[0]):
            # 2.0.0-alfa.24: a senha do Wi-Fi so e digitada no computador da fabrica
            self._responder_json({"ok": False, "erro": "Trocar a rede só no computador da fábrica."}, status=403)
            return
        if acao == "rede":  # 2.0.0-alfa.25: rede escolhida no cadastro (a senha fica no servidor)
            ssid = str(corpo.get("ssid") or "").strip()
            corpo["senha"] = _senha_da_rede(ssid, str(corpo.get("senha") or ""))
            if "reserva" in corpo and corpo["reserva"] is not None:  # 2.2.0: "" = sem reserva
                r = str(corpo.get("reserva") or "").strip()
                corpo["reserva"] = (r, _senha_da_rede(r, "") or "") if r else ("", "")
        if acao in ("atualizar", "atualizar_todos"):  # firmware pelo Wi-Fi
            meta = _firmware_coletor()
            if not meta:
                self._responder_json({"ok": False, "erro": "Envie antes o arquivo do firmware (.bin)."}, status=400)
                return
            if acao == "atualizar_todos":
                # 2.0.0-alfa.10: o painel usa a atualizacao em ondas; todos de uma vez so sem campanha
                if campanha_ota.em_andamento(banco):
                    self._responder_json({"ok": False, "erro": "Há uma atualização em ondas em andamento."}, status=409)
                    return
                pedidos = [d["dispositivo"] for d in banco.listar_dispositivos()
                           if d["perfil"] == "unitario" and d["situacao"] in ("ativo", "novo", "reserva") and d.get("firmware") != meta["versao"]]
                for disp in pedidos:
                    dispositivos.pedir_comando(banco, disp, "ota")
                self._responder_json({"ok": True, "pedidos": len(pedidos), "dispositivos": dispositivos.lista_para_painel(banco)})
                return
        try:
            d = dispositivos.executar(banco, acao, corpo, autor)
        except dispositivos.ErroDispositivo as erro:
            self._responder_json({"ok": False, "erro": str(erro)}, status=400)
            return
        _cadastrar_maquina_do_aparelho(d, origem, autor)
        self._responder_json({"ok": True, "dispositivo": d, "dispositivos": dispositivos.lista_para_painel(banco),
                              "configRev": nuvem.versao_config()})

    def _salvar_redes_wifi(self):
        """2.0.0-alfa.25: POST /redes-wifi {acao: salvar, id?, ssid, senha?} |
        {acao: remover, id}. So neste computador; a resposta nunca traz senhas."""
        if not _eh_este_computador(self.client_address[0]):
            self._responder_json({"ok": False, "erro": "As redes Wi-Fi ficam só no computador da fábrica."}, status=403)
            return
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            self._responder_json({"ok": False, "erro": "JSON invalido"}, status=400)
            return
        acao = str(corpo.get("acao") or "")
        try:
            if acao == "salvar":
                redes_wifi.salvar(banco, corpo.get("ssid"), corpo.get("senha") or "", corpo.get("id") or None)
            elif acao == "remover":
                redes_wifi.remover(banco, str(corpo.get("id") or ""))
            else:
                raise redes_wifi.ErroRede("Ação inválida.")
        except redes_wifi.ErroRede as erro:
            self._responder_json({"ok": False, "erro": str(erro)}, status=400)
            return
        self._responder_json({"ok": True, "redes": redes_wifi.publica(banco, banco.listar_dispositivos())})

    def _coletor_usb(self):
        """2.0.0-alfa.6: POST /coletores/usb {acao: ler|preparar, ...} - o que o
        terminal (ferramentas/provisionar_coletor.py) fazia, pelo painel. So
        neste computador: a placa esta na USB dele."""
        if not _eh_este_computador(self.client_address[0]):
            self._responder_json({"ok": False, "erro": "Só no computador da fábrica (onde a placa está na USB)."}, status=403)
            return
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            self._responder_json({"ok": False, "erro": "JSON invalido"}, status=400)
            return
        if _leitura_pelo_cabo():
            self._responder_json({"ok": False, "erro": "A leitura do Coletor Coletivo está ligada pelo cabo USB: pause a "
                                  "leitura antes (abrir uma porta USB reinicia a placa ligada nela)."}, status=409)
            return
        origem, autor = self._origem_autor()
        porta = str(corpo.get("porta") or "").strip()
        if not porta or porta not in [p["porta"] for p in provisionar_coletor.listar_portas()]:
            self._responder_json({"ok": False, "erro": "Escolha a porta USB da placa (clique em Procurar)."}, status=400)
            return
        if corpo.get("acao") == "reiniciar":
            # 2.0.0-alfa.18: botao "Reiniciar porta USB" (o mesmo que tirar e recolocar o cabo)
            if provisionar_coletor.reiniciar_porta(porta, elevar=True):
                self._responder_json({"ok": True})
            else:
                self._responder_json({"ok": False, "erro": f"Não deu para reiniciar a {porta} (a permissão do Windows foi negada "
                                      "ou a porta não voltou). Tire e recoloque o cabo USB."}, status=400)
            return
        try:
            if corpo.get("acao") == "ler":
                # 2.0.0-alfa.13: Coletor Individual, Coletor Coletivo (nunca gravar) ou placa sem o firmware
                placa = provisionar_coletor.reconhecer_placa(porta)
                st = placa.get("status") or None
                if st:
                    st.pop("saude", None)
                existente = banco.obter_dispositivo(st.get("dispositivo", "")) if st else None
                self._responder_json({"ok": True, "tipo": placa["tipo"], "muda": bool(placa.get("muda")), "portaReiniciada": bool(placa.get("portaReiniciada")), "aparelho": st, "cadastro": existente,
                                      "firmware": _firmware_coletor()})
                return
            if corpo.get("acao") != "preparar":
                self._responder_json({"ok": False, "erro": "Ação inválida."}, status=400)
                return
            if corpo.get("firmware") == "coletivo":  # 2.1.0: o Coletor Coletivo tambem pela USB
                self._preparar_coletivo_usb(corpo, porta, origem, autor)
                return
            ssid = str(corpo.get("ssid") or "").strip()
            senha = _senha_da_rede(ssid, str(corpo.get("senha") or ""))  # vazia: a do cadastro de redes
            servidor = str(corpo.get("servidor") or "").strip().rstrip("/")
            gravar = None
            if corpo.get("gravar"):  # 2.0.0-alfa.13: grava o firmware guardado antes de preparar
                gravar = firmware_coletor.arquivos_usb(_pasta_firmware()) if _arquivo_firmware() else None
                if not gravar:
                    self._responder_json({"ok": False, "erro": "Este computador não tem o firmware completo para gravar pela USB "
                                          "(ele vem com o app; pelo código-fonte: python ferramentas/compilar_firmware.py)."}, status=400)
                    return
                if corpo.get("apagar") and provisionar_coletor.reconhecer_placa(porta)["tipo"] == "coletivo" \
                        and not corpo.get("trocarTipo"):
                    # 2.1.0: virar Individual so com a confirmacao de trocar o tipo (apaga os ciclos da placa)
                    self._responder_json({"ok": False, "erro": "Essa placa é um Coletor Coletivo: para transformá-la em Coletor "
                                          "Individual, confirme a troca de tipo (a memória da placa é apagada)."}, status=409)
                    return
            reserva = str(corpo.get("reserva") or "").strip()  # 2.2.0: rede reserva (do cadastro de redes)
            st = provisionar_coletor.preparar_pela_usb(
                porta, receptor_push.chave_mestra(), ssid, senha, servidor, ap_senha=provisionar_coletor.senha_ap(),
                registro=os.path.join(dir_dados_usuario(), "coletores_provisionados.csv"),
                gravar=gravar, apagar=bool(corpo.get("apagar")),
                ssid2=reserva, senha2=(_senha_da_rede(reserva, "") or "") if reserva else "")
        except provisionar_coletor.ErroProvisionamento as erro:
            self._responder_json({"ok": False, "erro": str(erro)[:1].upper() + str(erro)[1:]}, status=400)
            return
        self._concluir_preparo(corpo, st, ssid, senha, origem, autor)

    def _preparar_coletivo_usb(self, corpo, porta, origem, autor):
        """2.1.0: grava (se pedido) o firmware do Coletor Coletivo, a hora e
        a rede pela USB e o instala no setor (os outros Coletivos viram reserva)."""
        ssid = str(corpo.get("ssid") or "").strip()
        senha = _senha_da_rede(ssid, str(corpo.get("senha") or ""))
        gravar = None
        if corpo.get("gravar"):
            gravar = firmware_coletor.arquivos_usb_coletivo()
            if not gravar:
                self._responder_json({"ok": False, "erro": "Este computador não tem o firmware do Coletor Coletivo completo para "
                                      "gravar pela USB (ele vem com o app; pelo código-fonte: python ferramentas/compilar_firmware.py "
                                      "--coletivo)."}, status=400)
                return
            if corpo.get("apagar") and provisionar_coletor.reconhecer_placa(porta)["tipo"] == "individual" \
                    and not corpo.get("trocarTipo"):
                self._responder_json({"ok": False, "erro": "Essa placa é um Coletor Individual: para transformá-la em Coletor "
                                      "Coletivo, confirme a troca de tipo (a memória da placa é apagada)."}, status=409)
                return
        setor = str(corpo.get("setor") or "").strip()
        if setor and not banco.obter_setor(setor):
            self._responder_json({"ok": False, "erro": "Setor não encontrado."}, status=400)
            return
        try:
            reserva = str(corpo.get("reserva") or "").strip()  # 2.2.0: rede reserva
            st = provisionar_coletor.preparar_coletivo_pela_usb(
                porta, ssid, senha, gravar=gravar, apagar=bool(corpo.get("apagar")),
                registro=os.path.join(dir_dados_usuario(), "coletores_provisionados.csv"),
                ssid2=reserva, senha2=(_senha_da_rede(reserva, "") or "") if reserva else "")
        except provisionar_coletor.ErroProvisionamento as erro:
            self._responder_json({"ok": False, "erro": str(erro)[:1].upper() + str(erro)[1:]}, status=400)
            return
        if corpo.get("lembrar"):
            try:
                redes_wifi.lembrar(banco, ssid, senha)
            except redes_wifi.ErroRede:
                pass
        d = dispositivos.registrar_contato(banco, st["dispositivo"], "multi", st.get("firmware"))
        aviso, reservas = "", []
        try:
            apelido = str(corpo.get("apelido") or "").strip()
            if apelido:
                d = dispositivos.renomear(banco, st["dispositivo"], apelido, autor)
            if setor:
                d, reservas = dispositivos.instalar_coletivo(banco, st["dispositivo"], setor, autor)
        except dispositivos.ErroDispositivo as erro:
            aviso = f"Coletor Coletivo preparado, mas não foi instalado no setor: {erro}"
        if reservas:
            aviso = (f"{len(reservas)} Coletor(es) Coletivo(s) que estava(m) em uso virou(aram) reserva (o histórico fica): "
                     "o painel lê um Coletor Coletivo por vez.")
        self._responder_json({"ok": True, "aparelho": st, "dispositivo": d, "aviso": aviso, "reservas": reservas,
                              "dispositivos": dispositivos.lista_para_painel(banco), "configRev": nuvem.versao_config()})

    def _concluir_preparo(self, corpo, st, ssid, senha, origem, autor):
        """Depois de gravar rede/servidor/chave na placa (pela USB ou pelo
        Wi-Fi): guarda a rede, registra o aparelho e adota, se pedido."""
        if corpo.get("lembrar"):
            banco.salvar_segredo(SEGREDO_REDE_COLETORES, json.dumps({"ssid": ssid, "senha": senha}))
            try:
                redes_wifi.lembrar(banco, ssid, senha)  # 2.0.0-alfa.25: entra no cadastro de redes
            except redes_wifi.ErroRede:
                pass
        st.pop("saude", None)
        banco.esquecer_chave(st["dispositivo"])  # vale a chave derivada da mestra (gravada agora)
        d = dispositivos.registrar_contato(banco, st["dispositivo"], "unitario", st.get("firmware"))
        aviso = ""
        try:
            apelido = str(corpo.get("apelido") or "").strip()
            if apelido:
                d = dispositivos.renomear(banco, st["dispositivo"], apelido, autor)
            if corpo.get("setor") and corpo.get("maquina") and d and d["situacao"] in ("novo", "reserva"):
                ocupante = None
                try:
                    ocupante = banco.dispositivo_da_maquina(str(corpo["setor"]), int(corpo["maquina"]))
                except (TypeError, ValueError):
                    pass
                if ocupante and corpo.get("substituir") and ocupante["dispositivo"] != st["dispositivo"]:
                    # 2.0.0-alfa.13: substituicao - o antigo vira reserva, o novo assume a maquina (historico fica)
                    d = dispositivos.trocar(banco, ocupante["dispositivo"], st["dispositivo"], autor)
                else:
                    d = dispositivos.adotar(banco, st["dispositivo"], corpo["setor"], corpo["maquina"], autor)
                _cadastrar_maquina_do_aparelho(d, origem, autor)
        except dispositivos.ErroDispositivo as erro:  # preparado, mas a adocao ficou para depois
            aviso = f"Coletor preparado, mas não foi adotado: {erro}"
        self._responder_json({"ok": True, "aparelho": st, "dispositivo": d, "aviso": aviso,
                              "dispositivos": dispositivos.lista_para_painel(banco), "configRev": nuvem.versao_config()})

    def _salvar_config(self):
        try:
            corpo = self._corpo_json()
        except (ValueError, UnicodeDecodeError):
            self._responder_json({"ok": False, "erro": "JSON invalido"}, status=400)
            return
        setor = cadastro_setores.resolver(banco, corpo.get("setor"))
        if setor is None:
            self._responder_json({"ok": False, "erro": "Setor não encontrado."}, status=404)
            return
        corpo["setor"] = setor
        if "removerMaquinas" in corpo:  # 2.0.0-alfa.3: tirar maquinas do setor (historico fica guardado)
            try:
                corpo["removerMaquinas"] = cadastro_setores.validar_remocao_maquinas(banco, setor, corpo["removerMaquinas"])
            except cadastro_setores.ErroSetor as erro:
                self._responder_json({"ok": False, "erro": str(erro)}, status=400)
                return
        origem, autor = self._origem_autor()
        senhas = {papel: corpo[campo] for campo, papel in (("senhaRemota", "leitura"), ("senhaEdicao", "edicao"))
                  if campo in corpo}
        cabecalhos = {}
        if senhas:  # so o hash e guardado
            if MODO_NUVEM:  # pela VPS: so redigitando a senha de edicao atual (sessao roubada nao basta)
                atual = nuvem.dados_senha_edicao(banco).get("hash")
                ip = self._ip_cliente()
                if limite.bloqueado(ip):
                    self._responder_json({"ok": False, "erro": "Muitas tentativas erradas. Aguarde 10 minutos."}, status=429)
                    return
                if not (atual and nuvem.verificar_senha(str(corpo.get("senhaAtual", "")), atual)):
                    limite.falhou(ip)
                    self._responder_json({"ok": False, "erro": "Senha de edição atual incorreta."}, status=403)
                    return
            try:
                for papel, senha in senhas.items():
                    nuvem.definir_senha(banco, papel, senha, origem, autor)
                    if not MODO_NUVEM:  # 1.7.2: o notebook guarda o texto para consulta (a VPS nunca)
                        nuvem.guardar_senha_texto(banco, papel, senha)
            except ValueError as erro:
                self._responder_json({"ok": False, "erro": str(erro)}, status=400)
                return
            if MODO_NUVEM and "edicao" in senhas:  # quem trocou continua conectado com a senha nova
                cabecalhos["Set-Cookie"] = self._cookie_sessao(
                    sessoes.criar(nuvem.dados_senha_edicao(banco)["hash"], "edicao"))
        if "edicaoRemota" in corpo:
            if MODO_NUVEM:  # so o notebook (mestre) liga/desliga
                self._responder_json({"ok": False, "erro": "Só o computador da fábrica liga ou desliga a edição remota."}, status=403)
                return
            nuvem.definir_edicao_remota(banco, bool(corpo["edicaoRemota"]))
        nuvem.aplicar_config(banco, corpo, SETOR_PADRAO, origem=origem, autor=autor)
        if enviador_nuvem is not None:  # chega a VPS sem esperar a proxima troca
            threading.Thread(target=enviador_nuvem.enviar_agora, daemon=True).start()
        resposta = {"ok": True, "acessoRemoto": nuvem.status_senha_remota(banco), "configRev": nuvem.versao_config()}
        if "removerMaquinas" in corpo:  # 2.0.0-alfa.3: o painel so mostra "removida" com esta confirmacao
            ativas = banco.obter_maquinas(setor)
            resposta["maquinasRemovidas"] = [n for n in corpo["removerMaquinas"] if str(n) not in ativas]
        self._responder_json(resposta, cabecalhos=cabecalhos)

    def _salvar_conexao(self):
        """Troca a origem dos dados (Wi-Fi do ESP32 ou cabo USB) pelo
        painel - grava no conexao.json e reinicia a leitura na origem nova."""
        try:
            modo = self._corpo_json().get("modo")
        except (ValueError, UnicodeDecodeError):
            modo = None
        if modo not in ("wifi", "serial"):
            self._responder_json({"ok": False, "erro": "modo deve ser wifi ou serial"}, status=400)
            return
        monitor_wifi.salvar_modo_conexao(dir_dados_usuario(), modo)
        parar()
        iniciar()
        self._responder_json({"ok": True, **status_sincronizacao()})

    def log_message(self, format, *args):
        pass  # silencia o log padrao (GET /status a cada poucos segundos)


class _ServidorExclusivo(ThreadingHTTPServer):
    """Servidor que atende varias requisicoes ao mesmo tempo (uma consulta
    lenta ao ESP32 nao trava o painel dos outros) e NAO divide a porta com
    outro processo.

    O HTTPServer padrao liga SO_REUSEADDR - no Windows isso deixa DOIS
    processos escutando a mesma porta ao mesmo tempo (ex.: uma segunda
    janela do app, ou uma que nao fechou direito), e as requisicoes caem
    ora num, ora no outro: painel instavel, "so funciona fechando e
    abrindo". Com SO_EXCLUSIVEADDRUSE a segunda tentativa falha na hora
    (OSError) e o main.py mostra "O Painel ja esta aberto em outra janela".
    """

    daemon_threads = True
    # Linux: SO_REUSEADDR NAO deixa dois processos escutarem a mesma porta
    # (o segundo bind falha do mesmo jeito); so permite reabrir a porta logo
    # apos um reinicio. Sem ele, as conexoes em TIME-WAIT bloqueiam a porta
    # por ~60 s e o painel da VPS fica fora do ar a cada deploy/reinicio.
    # No Windows continua desligado (la ele divide a porta; vale o
    # SO_EXCLUSIVEADDRUSE de server_bind).
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    allow_reuse_port = False
    # IPv6 + IPv4 no mesmo socket ("dual-stack"): o Windows traduz nomes
    # (painel.local, nome do PC) primeiro para IPv6 - so IPv4 dava timeout.
    address_family = socket.AF_INET6 if ":" in ENDERECO_ESCUTA else socket.AF_INET
    anuncio = None  # AnuncioRede (painel.local), encerrado junto com o servidor
    descoberta = ()  # 2.0.0-alfa.27: Farol e Reapontador dos coletores
    parar_backup = None
    parar_nuvem = None

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # so existe no Windows
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def server_close(self):
        if self.anuncio is not None:
            self.anuncio.parar()
            self.anuncio = None
        for peca in self.descoberta:
            peca.parar()
        self.descoberta = ()
        if self.parar_backup is not None:
            self.parar_backup.set()
            self.parar_backup = None
        if self.parar_nuvem is not None:
            self.parar_nuvem.set()
            self.parar_nuvem = None
        super().server_close()


def _iniciar_descoberta(porta=None):
    """2.0.0-alfa.27: farol + reapontar dos Coletores Individuais (ver
    ferramentas/descoberta.py). So o painel de producao, na porta 80: um
    servidor de teste (outra porta) nunca chama os coletores para si."""
    porta = PORTA_SERVIDOR if porta is None else porta
    if MODO_NUVEM or porta != 80 or os.environ.get("PAINEL_SEM_DESCOBERTA"):
        return ()
    try:
        porta_udp = int(monitor_wifi.rede_app().get("coletor_descoberta_porta") or 47808)
        # " L" no aviso: o painel esta lendo o Coletor Coletivo pelo Wi-Fi (o
        # firmware 3.3.0 se recupera sozinho se o painel nao chegar ate ele)
        farol = descoberta.Farol(porta, porta_udp, lendo_coletivo=lambda: esta_rodando() and
                                 monitor_wifi.modo_conexao(dir_dados_usuario()) == "wifi").iniciar()
        reapontar = descoberta.Reapontador(banco, porta, provisionar_coletor.senha_ap, firmware_coletor.mais_nova).iniciar()
        ouvinte = descoberta.OuvinteColetivo(porta_udp).iniciar()
        monitor_wifi.anuncio_coletivo = ouvinte.endereco_recente
        return (farol, reapontar, ouvinte)
    except Exception:  # noqa: BLE001 - sem descoberta o painel continua (o IP configurado vale)
        logging.getLogger("painel").exception("Descoberta dos coletores")
        return ()


def iniciar_servidor_em_thread():
    """Sobe o servidor numa thread daemon e devolve a instancia, para o
    chamador poder encerra-lo (shutdown()) ao fechar a janela."""
    # Aceita conexoes de qualquer placa de rede: o painel abre neste PC
    # (http://localhost) e em outros computadores/celulares da mesma rede
    # (http://painel.local ou http://<IP-deste-PC>) - somente leitura para
    # eles, a menos que informem o PIN (ver docstring do modulo).
    global enviador_nuvem
    if not MODO_NUVEM:
        monitor_wifi.definir_chave_api(dir_dados_usuario())  # acoes do diagnostico mesmo com a leitura pausada
    servidor = _ServidorExclusivo((ENDERECO_ESCUTA, PORTA_SERVIDOR), Handler)
    thread = threading.Thread(target=servidor.serve_forever, name="servidor-http", daemon=True)
    thread.start()
    servidor.parar_backup = backup_banco.iniciar(banco, dir_dados_usuario(), pasta=dir_backup())
    if MODO_NUVEM:
        return servidor
    instalar_firmware_embutido()  # VPS: o ESP32 envia sozinho; nada de leitura nem anuncio local
    from anuncio_rede import AnuncioRede

    servidor.anuncio = AnuncioRede(PORTA_SERVIDOR, monitor_wifi.rede_app()["painel_nome_rede"])
    servidor.anuncio.iniciar()
    servidor.descoberta = _iniciar_descoberta()
    # acesso remoto: a configuracao editada aqui vai para a VPS
    enviador_nuvem = nuvem.EnviadorConfig(banco, dir_dados_usuario(), SETOR_PADRAO)
    servidor.parar_nuvem = enviador_nuvem.iniciar()
    # No Wi-Fi a sincronizacao comeca sozinha ao abrir o app - e so conectar
    # o notebook na rede do ESP32 (ou da empresa). Pela USB continua manual.
    if monitor_wifi.modo_conexao(dir_dados_usuario()) == "wifi":
        iniciar()
    return servidor
