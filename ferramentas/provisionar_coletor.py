"""
Provisionamento do COLETOR INDIVIDUAL (firmware 4.0, sistema 2.0) pela USB.

Com o ESP32 ligado no cabo USB (firmware 4.0 ja gravado), grava nele:
  - a rede Wi-Fi dedicada (SSID e senha);
  - o endereco do servidor local (mini-PC), ex.: http://<IP-do-computador>;
  - a CHAVE PROPRIA do aparelho = HMAC-SHA256(COLETOR_CHAVE_MESTRA, id) -
    a mestra fica so no servidor (.env -> app/segredos_app.json) e nunca vai
    para o aparelho; a chave nunca e mostrada na tela;
  - a senha da rede de socorro (AP_SENHA do .env);
  - a hora (acerta o RTC).
No fim confere o STATUS do aparelho e imprime a etiqueta (CI-xxxxxx) para
colar no aparelho e na maquina. Depois disso, e so instalar na maquina: o
aparelho aparece como "Novo" em Configuracoes -> Maquinas -> Coletores e
e adotado numa maquina pelo painel.

Uso:
    python ferramentas/provisionar_coletor.py                       # porta detectada, rede do .env
    python ferramentas/provisionar_coletor.py --porta COM5 --ssid PRODUCAO-COLETORES
    python ferramentas/provisionar_coletor.py --listar              # portas USB

A rede dedicada pode ficar no .env (COLETOR_WIFI_SSID, COLETOR_WIFI_SENHA,
COLETOR_SERVIDOR); o que vier na linha de comando tem prioridade. Sem senha
em lugar nenhum, ela e perguntada (sem aparecer na tela).

Registro dos aparelhos provisionados (sem chave nem senha):
distribuir/coletores_provisionados.csv (fora do git).
"""

# argparse e getpass so no terminal (main): o .exe carrega este modulo como
# arquivo solto, e o PyInstaller nao empacotou o getpass (2.0.0-alfa.6 nao abria)
import calendar
import csv
import json
import os
import re
import sys
import time
from datetime import datetime

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "ferramentas"))

import dispositivos  # noqa: E402
import receptor_push  # noqa: E402

BAUD = 115200
# sem --servidor nem COLETOR_SERVIDOR no .env: http://<PAINEL_NOME_REDE>.local (mDNS do painel)
ARQUIVO_REGISTRO = os.path.join(RAIZ, "distribuir", "coletores_provisionados.csv")


class ErroProvisionamento(Exception):
    pass


def ler_env(caminho=os.path.join(RAIZ, ".env")):
    """Chave=valor do .env (sem interpretar nada alem disso)."""
    valores = {}
    try:
        with open(caminho, "r", encoding="utf-8") as arquivo:
            for linha in arquivo:
                linha = linha.strip()
                if linha and not linha.startswith("#") and "=" in linha:
                    k, v = linha.split("=", 1)
                    valores[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return valores


def senha_ap():
    try:
        with open(receptor_push.ARQUIVO_CHAVE_APP, "r", encoding="utf-8") as arquivo:
            return str(json.load(arquivo).get("ap_senha", "")).strip()
    except (OSError, ValueError, AttributeError):
        return ""


def hora_local_epoch():
    """A hora LOCAL como epoch "sem fuso" - o formato do RTC (igual ao 3.x)."""
    return calendar.timegm(datetime.now().timetuple())


class Aparelho:
    """Conversa linha a linha com o firmware 4.0 (comandos da Serial)."""

    def __init__(self, porta, log=print):
        self.porta = porta  # algo com write(bytes), readline() -> bytes, reset_input_buffer()
        self.log = log

    def _enviar(self, comando):
        self.porta.write((comando + "\n").encode("utf-8"))

    def _esperar(self, prefixos, timeout=5.0):
        fim = time.monotonic() + timeout
        while time.monotonic() < fim:
            linha = self.porta.readline().decode("utf-8", errors="replace").strip()
            if not linha:
                continue
            for p in prefixos:
                if linha.startswith(p):
                    return linha
        return None

    def comando(self, comando, nome=None, timeout=5.0):
        """Envia e exige "OK <nome>"."""
        nome = nome or comando.split(" ", 1)[0].upper()
        self._enviar(comando)
        linha = self._esperar((f"OK {nome}", f"ERRO {nome}", "ERRO comando"), timeout)
        if not linha or not linha.startswith("OK"):
            raise ErroProvisionamento(f"o aparelho recusou {nome}" + (f" ({linha})" if linha else " (sem resposta)"))

    def identificar(self, tentativas=10):
        """O id do aparelho ("esp-<MAC>"). Repete o pedido: o ESP32 pode estar
        reiniciando (abrir a porta USB costuma reiniciar a placa)."""
        for _ in range(tentativas):
            self._enviar("ID")
            linha = self._esperar(("ID ",), timeout=1.5)
            if linha:
                dispositivo = dispositivos.normalizar_id(linha[3:].strip())
                if dispositivo and dispositivo.startswith("esp-"):
                    return dispositivo
                raise ErroProvisionamento(f"resposta inesperada ao ID: {linha} (é um Coletor Individual com o firmware 4.0?)")
        raise ErroProvisionamento("o aparelho não respondeu ao ID (firmware 4.0 gravado? porta certa? 115200?)")

    def status(self):
        self._enviar("STATUS")
        linha = self._esperar(("STATUS ",), timeout=5)
        if not linha:
            raise ErroProvisionamento("o aparelho não respondeu ao STATUS")
        try:
            return json.loads(linha[7:])
        except ValueError:
            raise ErroProvisionamento("STATUS ilegível") from None


def provisionar(aparelho, mestra, ssid, senha, servidor, ap_senha="", hora=None, reiniciar=True, tentativas_id=10,
                ssid2="", senha2=""):
    """Provisiona e confere. Devolve o STATUS final (dict). Nunca registra a
    chave nem as senhas no log."""
    if not mestra:
        raise ErroProvisionamento("falta a COLETOR_CHAVE_MESTRA (rode python ferramentas/gerar_segredos.py)")
    if not ssid or len(ssid) > 32:
        raise ErroProvisionamento("rede Wi-Fi (SSID) vazia ou com mais de 32 caracteres")
    if len(senha or "") > 63 or (senha and len(senha) < 8):
        raise ErroProvisionamento("senha da rede Wi-Fi: de 8 a 63 caracteres (WPA2)")
    ssid2 = (ssid2 or "").strip()
    if len(ssid2) > 32 or (ssid2 and ssid2 == ssid):
        raise ErroProvisionamento("a rede reserva precisa ser diferente da principal (até 32 caracteres)")
    if ssid2 and senha2 and not 8 <= len(senha2) <= 63:
        raise ErroProvisionamento("senha da rede reserva: de 8 a 63 caracteres (WPA2)")
    servidor = (servidor or "").strip().rstrip("/")
    if not servidor.startswith("http://"):
        raise ErroProvisionamento("servidor precisa começar com http:// (ex.: http://<IP-do-computador>)")
    dispositivo = aparelho.identificar(tentativas_id)
    aparelho.log(f"Aparelho: {dispositivo}")
    chave = receptor_push.chave_do_aparelho(mestra, dispositivo)
    aparelho.comando(f"SSID {ssid}")
    aparelho.comando(f"SENHA {senha or ''}", "SENHA")  # vazia = rede aberta
    if ssid2:  # 2.2.0: rede reserva (firmware 4.1.0)
        try:
            aparelho.comando(f"SSID2 {ssid2}", "SSID2")
        except ErroProvisionamento:
            raise ErroProvisionamento("a rede reserva precisa do firmware 4.1.0 ou mais nova no coletor: "
                                      "grave o firmware deste computador junto (ou prepare sem a reserva)") from None
        aparelho.comando(f"SENHA2 {senha2 or ''}", "SENHA2")
    aparelho.comando(f"SERVIDOR {servidor}")
    aparelho.comando(f"CHAVE {chave}")
    if ap_senha and len(ap_senha) >= 8:
        aparelho.comando(f"APSENHA {ap_senha}")
    aparelho.comando(f"HORA {hora if hora is not None else hora_local_epoch()}")
    st = aparelho.status()
    if not ssid2 and st.get("ssid2"):  # sem reserva escolhida: apaga a que estava
        aparelho.comando("SSID2", "SSID2")
        st = aparelho.status()
    if st.get("dispositivo") != dispositivo or not st.get("provisionado") or st.get("ssid") != ssid or st.get("servidor") != servidor \
            or (ssid2 and st.get("ssid2") != ssid2):
        raise ErroProvisionamento("o STATUS do aparelho não confere com o que foi gravado")
    if reiniciar:
        aparelho.comando("REINICIAR")
    return st


def registrar(st, ssid, servidor, caminho=ARQUIVO_REGISTRO):
    """Uma linha por aparelho provisionado (sem chave nem senha)."""
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    novo = not os.path.exists(caminho)
    with open(caminho, "a", newline="", encoding="utf-8") as arquivo:
        w = csv.writer(arquivo)
        if novo:
            w.writerow(["provisionado_em", "etiqueta", "dispositivo", "firmware", "rede", "servidor"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), st.get("etiqueta", ""), st.get("dispositivo", ""),
                    st.get("firmware", ""), ssid, servidor])


# ---------------------------------------------------------------------------
# Pelo painel (2.0.0-alfa.6): Configuracoes -> Maquinas -> Coletores ->
# "+ Novo coletor (USB)". O servidor do computador da fabrica chama estas
# funcoes; ninguem precisa do terminal depois de gravar o firmware.
# ---------------------------------------------------------------------------
VIDS_USB_SERIAL = {"10C4": "Silicon Labs CP210x", "1A86": "WCH CH340/CH9102", "0403": "FTDI", "303A": "USB do próprio ESP32"}
_trava_usb = __import__("threading").Lock()  # uma porta USB por vez


def listar_portas():
    """[{porta, descricao, provavelEsp}] das portas seriais do computador."""
    import serial.tools.list_ports
    saida = []
    for p in serial.tools.list_ports.comports():
        vid = f"{p.vid:04X}" if p.vid is not None else ""
        # 2.0.0-alfa.14: "serie" do adaptador USB - outra placa na MESMA porta (COM) tem outra serie
        saida.append({"porta": p.device, "descricao": p.description or "", "chip": VIDS_USB_SERIAL.get(vid, ""),
                      "provavelEsp": vid in VIDS_USB_SERIAL, "serie": p.serial_number or p.hwid or ""})
    _anotar_vistas(saida)
    return sorted(saida, key=lambda x: (not x["provavelEsp"], x["porta"]))


# 2.0.0-alfa.16: placa recem-ligada. Na 1a vez que uma placa (numero de serie
# novo) e ligada, o Windows instala o driver e, no meio disso, remove e reinicia
# o dispositivo (~1 s). Abrir a porta nesse instante deixa a conexao presa: a
# placa parece "muda" ate religar o cabo. Por isso a porta so e usada depois
# de PORTA_ESTAVEL_S desde que apareceu.
PORTA_ESTAVEL_S = 4.0
PAUSA_MUDA_S = 3.0  # placa muda: espera e tenta de novo antes de desistir
_vistas = {}  # "porta|serie" -> time.monotonic() de quando apareceu


def _anotar_vistas(portas):
    agora = time.monotonic()
    atuais = {f"{p['porta']}|{p.get('serie', '')}" for p in portas}
    for chave in list(_vistas):
        if chave not in atuais:
            del _vistas[chave]
    for p in portas:
        chave = f"{p['porta']}|{p.get('serie', '')}"
        _vistas.setdefault(chave, agora)
        p["aguardarS"] = round(max(0.0, PORTA_ESTAVEL_S - (agora - _vistas[chave])), 1)


def _esperar_porta_estavel(porta):
    """Espera a porta recem-aparecida estabilizar (driver instalado). Sem
    efeito se nao der para listar as portas."""
    try:
        portas = listar_portas()
    except Exception:  # noqa: BLE001
        return
    p = next((x for x in portas if x["porta"] == porta), None)
    if p is None:
        raise ErroProvisionamento(f"a placa não está mais na {porta}: confira o cabo e clique em Procurar portas.")
    if p.get("aguardarS"):
        time.sleep(p["aguardarS"])


def _abrir_reiniciando(porta, baud, timeout):
    """2.0.0-alfa.19: abre a porta e REINICIA a placa de proposito (pulso no RTS,
    que liga no EN; DTR solto = IO0 alto = partida normal, nunca modo de
    gravacao). Antes, contava-se com o reinicio "de brinde" ao abrir a porta,
    que nem toda placa faz: sem ele, uma placa com firmware calado (o teste de
    fabrica) parecia "muda" e o Coletor Coletivo nao se apresentava."""
    import serial
    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = porta, baud, timeout
    ser.dtr = False
    ser.rts = False
    ser.open()
    try:
        ser.rts = True   # EN baixo: segura a placa em reset
        time.sleep(0.12)
        ser.rts = False  # solta: a placa parte normalmente
    except Exception:  # noqa: BLE001
        ser.close()
        raise
    return ser


def _abrir(porta, recebido=None):
    """Abre a porta a 115200 e espera a placa reiniciar. recebido (lista):
    guarda o que chegou nesse intervalo (2.0.0-alfa.14: placa "muda")."""
    import serial
    try:
        ser = _abrir_reiniciando(porta, BAUD, 0.5)
    except serial.SerialException:
        raise ErroProvisionamento(f"não consegui abrir a {porta}: a placa está conectada (cabo de dados)? Feche o monitor "
                                  "serial do Arduino IDE, se estiver aberto.") from None
    time.sleep(2.0)  # a placa reinicia (_abrir_reiniciando) e termina a partida
    if recebido is not None:
        recebido.append(ser.read(ser.in_waiting or 0))
    ser.reset_input_buffer()
    return ser


# ---------------------------------------------------------------------------
# 2.0.0-alfa.16: porta USB que cai ou trava
# No Windows, se a placa e mexida/desconectada (ou o driver do adaptador
# reinicia a porta) com a porta aberta, a leitura falha com "GetOverlappedResult
# failed (Acesso negado)" e a porta pode ficar "presa": abre, mas nao passa
# nenhum dado ate tirar e recolocar o cabo. Por isso: (1) toda falha da Serial
# vira uma mensagem clara (antes era "Erro interno"); (2) quando a placa parece
# muda ou a porta falha, o app reinicia o dispositivo USB daquela porta (o
# mesmo que tirar e recolocar o cabo) e tenta de novo uma vez.
# ---------------------------------------------------------------------------
MSG_PORTA_CAIU = ("a comunicação com a placa caiu no meio (cabo mexido, mau contato ou a porta USB travou). "
                  "Tire e recoloque o cabo USB, espere 3 s e tente de novo.")


def _erro_serial(erro):
    """True para as falhas da Serial (porta sumiu, travou, acesso negado no meio da leitura)."""
    try:
        import serial
        if isinstance(erro, serial.SerialException):
            return True
    except ImportError:
        pass
    return isinstance(erro, OSError)


def _id_usb(porta):
    """Instancia USB do Windows da porta ("USB\\VID_1A86&PID_55D4\\<serie>") ou None."""
    try:
        import serial.tools.list_ports
        for p in serial.tools.list_ports.comports():
            if p.device == porta and p.vid is not None and p.pid is not None and p.serial_number:
                return f"USB\\VID_{p.vid:04X}&PID_{p.pid:04X}\\{p.serial_number}"
    except Exception:  # noqa: BLE001
        pass
    return None


def _pnputil_reiniciar(instancia, elevar):
    """Roda "pnputil /restart-device". Com elevar, pede a permissao de
    administrador ao Windows (janela do UAC). True se deu certo."""
    import subprocess
    sem_janela = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(["pnputil", "/restart-device", instancia], capture_output=True, timeout=20,
                           creationflags=sem_janela)
        if r.returncode == 0:
            return True
        if not elevar:
            return False
        # 2.0.0-alfa.18: o painel nao roda como administrador - o Windows pergunta "Sim/Nao"
        comando = ("$ErrorActionPreference='Stop'; try { $p = Start-Process -FilePath pnputil -ArgumentList "
                   f"'/restart-device','\"{instancia}\"' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode }} "
                   "catch { exit 1223 }")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
                           capture_output=True, timeout=90, creationflags=sem_janela)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def reiniciar_porta(porta, esperar_s=10.0, elevar=False):
    """Reinicia o dispositivo USB da porta (pnputil /restart-device: o mesmo que
    tirar e recolocar o cabo) e espera a porta voltar. True se reiniciou e
    voltou. Sem administrador: com elevar=False devolve False (o automatico
    nao incomoda); com elevar=True (botao do painel) o Windows pede a permissao."""
    if os.name != "nt":
        return False
    instancia = _id_usb(porta)
    if not instancia:
        return False
    with _trava_usb:
        if not _pnputil_reiniciar(instancia, elevar):
            return False
        _vistas.clear()  # a porta "reaparece": espera estabilizar de novo
    fim = time.monotonic() + esperar_s
    time.sleep(1.5)
    while time.monotonic() < fim:
        if any(p["porta"] == porta for p in listar_portas()):
            time.sleep(1.0)  # o driver termina de abrir a porta
            return True
        time.sleep(0.5)
    return False


def ler_aparelho(porta):
    """Le o STATUS de um Coletor Individual na USB (sem gravar nada)."""
    _esperar_porta_estavel(porta)
    try:
        with _trava_usb, _abrir(porta) as ser:
            aparelho = Aparelho(ser, log=lambda *_: None)
            aparelho.identificar()
            return aparelho.status()
    except ErroProvisionamento:
        raise
    except Exception as erro:  # noqa: BLE001
        if _erro_serial(erro):
            raise ErroProvisionamento(MSG_PORTA_CAIU) from None
        raise


def preparar_pela_usb(porta, mestra, ssid, senha, servidor, ap_senha="", registro=None, gravar=None, apagar=False,
                      ssid2="", senha2=""):
    """Provisiona pela USB (o que o terminal fazia) e devolve o STATUS.
    2.0.0-alfa.13: gravar = [(endereco, arquivo)] grava o firmware antes
    (apagar=True apaga a flash inteira antes - placa nova ou com outro
    programa; sem apagar, os ciclos guardados e a configuracao ficam)."""
    _esperar_porta_estavel(porta)
    with _trava_usb:
        try:
            if gravar:
                _gravar_firmware(porta, gravar, apagar)
            _progresso("preparando", 95)
            with _abrir(porta) as ser:
                # depois de gravar, a 1a partida formata a memoria dos ciclos: espera mais
                st = provisionar(Aparelho(ser, log=lambda *_: None), mestra, ssid, senha, servidor, ap_senha=ap_senha,
                                 tentativas_id=30 if gravar else 10, ssid2=ssid2, senha2=senha2)
        except ErroProvisionamento:
            raise
        except Exception as erro:  # noqa: BLE001 - 2.0.0-alfa.16: a Serial caiu no meio
            if _erro_serial(erro):
                raise ErroProvisionamento(MSG_PORTA_CAIU) from None
            raise
        finally:
            _progresso("", 0)
    if registro:
        try:
            registrar(st, ssid, servidor, registro)
        except OSError:
            pass  # o registro e so conferencia
    return st


# ---------------------------------------------------------------------------
# 2.0.0-alfa.13: reconhecer a placa e gravar o firmware pela USB (esptool)
# ---------------------------------------------------------------------------
BAUD_COLETIVO = 9600
ASSINATURA_COLETIVO = "horimetro"  # 1a linha do Coletor Coletivo: "Controle de producao - horimetro (...)"
BAUD_GRAVACAO = 460800
_estado_usb = {"etapa": "", "pct": 0}


def _progresso(etapa, pct):
    _estado_usb.update(etapa=etapa, pct=max(0, min(100, int(pct))))


def progresso():
    """{etapa, pct} do preparo em andamento (o painel consulta enquanto espera)."""
    return dict(_estado_usb)


def _abrir_coletivo(porta):
    import serial
    try:
        return _abrir_reiniciando(porta, BAUD_COLETIVO, 0.3)
    except serial.SerialException:
        raise ErroProvisionamento(f"não consegui abrir a {porta}: a placa está conectada (cabo de dados)? Feche o monitor "
                                  "serial do Arduino IDE, se estiver aberto.") from None


def _esperar_banner(ser, segundos, recebido=None):
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        linha = ser.readline()
        if recebido is not None and linha:
            recebido.append(linha)
        if ASSINATURA_COLETIVO in linha.decode("ascii", errors="replace").lower():
            return True
    return False


# 2.1.0: SO estes comandos sao mandados ao Coletivo (o "X" dele apaga os
# ciclos e o "W" volta o Wi-Fi de fabrica - nunca saem daqui)
COMANDOS_COLETIVO = ("STATUS", "S", "WIFI", "T")


def _status_coletivo(ser, segundos=8.0):
    """Situacao do Coletivo pela Serial: "STATUS" (3.4.0+, JSON) ou, no 3.3.0
    e anteriores, o diagnostico "S" (firmware e dispositivo). None se nada
    veio. O setup da placa demora alguns segundos: repete o pedido."""
    fim = time.monotonic() + segundos
    diag = {}
    proximo = 0.0
    tentativas = 0
    while time.monotonic() < fim:
        if time.monotonic() >= proximo:
            ser.write(b"STATUS\n" if tentativas % 2 == 0 else b"S\n")
            ser.flush()
            tentativas += 1
            proximo = time.monotonic() + 1.5
        texto = ser.readline().decode("utf-8", errors="replace").strip()
        if texto.startswith("# STATUS {"):
            try:
                st = json.loads(texto[len("# STATUS "):])
            except ValueError:
                continue
            if isinstance(st, dict) and st.get("dispositivo"):
                return st
        achou = re.match(r"# Firmware: (\S+)", texto)
        if achou:
            diag["firmware"] = achou.group(1)
        achou = re.match(r"# Dispositivo: (\S+)", texto)
        if achou:
            diag["dispositivo"] = achou.group(1)
        if diag.get("firmware") and diag.get("dispositivo"):
            return {**diag, "tipo": "coletivo"}
    return None


def _parece_coletivo(porta, segundos=3.0, recebido=None):
    """Escuta a abertura da placa a 9600: o Coletor Coletivo se apresenta com
    "Controle de producao - horimetro". Devolve None (nao e o Coletivo) ou a
    situacao dele (2.1.0: {"dispositivo", "firmware", ...}; {} se nao
    respondeu ao STATUS). So manda COMANDOS_COLETIVO."""
    ser = _abrir_coletivo(porta)
    try:
        if not _esperar_banner(ser, segundos, recebido):
            return None
        return _status_coletivo(ser) or {}
    finally:
        ser.close()


def _versao_tupla(v):
    achou = re.match(r"(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in achou.groups()) if achou else (0, 0, 0)


def preparar_coletivo_pela_usb(porta, ssid, senha, gravar=None, apagar=False, registro=None, ssid2="", senha2=""):
    """2.1.0: grava (opcional) o firmware do Coletor Coletivo, acerta a
    hora e grava a rede Wi-Fi (comando WIFI do 3.4.0). Devolve a situacao
    ({"dispositivo", "firmware", "rede", ...}). A senha nunca vai para log."""
    if not ssid or len(ssid.encode("utf-8")) > 32:
        raise ErroProvisionamento("informe a rede Wi-Fi (até 32 caracteres)")
    if senha and not 8 <= len(senha.encode("utf-8")) <= 63:
        raise ErroProvisionamento("a senha do Wi-Fi precisa ter de 8 a 63 caracteres")
    ssid2 = (ssid2 or "").strip()
    if len(ssid2.encode("utf-8")) > 32 or (ssid2 and ssid2 == ssid):
        raise ErroProvisionamento("a rede reserva precisa ser diferente da principal (até 32 caracteres)")
    if ssid2 and senha2 and not 8 <= len(senha2.encode("utf-8")) <= 63:
        raise ErroProvisionamento("a senha da rede reserva precisa ter de 8 a 63 caracteres")
    _esperar_porta_estavel(porta)
    with _trava_usb:
        try:
            if gravar:
                _gravar_firmware(porta, gravar, apagar)
            _progresso("preparando", 95)
            ser = _abrir_coletivo(porta)
            try:
                # depois de gravar, a 1a partida formata a memoria dos ciclos: espera mais
                st = _status_coletivo(ser, 40.0 if gravar else 15.0)
                if not st:
                    raise ErroProvisionamento("a placa não respondeu como Coletor Coletivo. Grave o firmware do Coletor Coletivo "
                                              "(marque a opção de gravar) e tente de novo.")
                if _versao_tupla(st.get("firmware")) < (3, 4, 0):
                    raise ErroProvisionamento(f"o Coletor Coletivo está no firmware {st.get('firmware')}, que não aceita a rede "
                                              "pela USB: grave o firmware atual junto (marque a opção de gravar).")
                ser.write(f"T{datetime.now():%Y-%m-%d %H:%M:%S}\n".encode("ascii"))
                ser.flush()
                time.sleep(0.4)
                ser.reset_input_buffer()
                senha_hex = senha.encode("utf-8").hex() if senha else "-"
                linha = f"WIFI {ssid.encode('utf-8').hex()} {senha_hex}"
                if _versao_tupla(st.get("firmware")) >= (3, 5, 0):  # 2.2.0: rede reserva ("- -" = sem reserva)
                    linha += (f" {ssid2.encode('utf-8').hex()} {senha2.encode('utf-8').hex() if senha2 else '-'}" if ssid2 else " - -")
                elif ssid2:
                    raise ErroProvisionamento(f"a rede reserva precisa do firmware 3.5.0 no Coletor Coletivo (está no "
                                              f"{st.get('firmware')}): grave o firmware atual junto (marque a opção de gravar).")
                ser.write((linha + "\n").encode("ascii"))
                ser.flush()
                fim = time.monotonic() + 6.0
                resposta = ""
                while time.monotonic() < fim:
                    resposta = ser.readline().decode("utf-8", errors="replace").strip()
                    if resposta.startswith("# WIFI"):
                        break
                if resposta != "# WIFI OK":
                    raise ErroProvisionamento("o Coletor Coletivo não confirmou a rede Wi-Fi"
                                              + (": formato recusado" if "ERRO" in resposta else " (sem resposta)"))
            finally:
                ser.close()
        except ErroProvisionamento:
            raise
        except Exception as erro:  # noqa: BLE001 - a Serial caiu no meio
            if _erro_serial(erro):
                raise ErroProvisionamento(MSG_PORTA_CAIU) from None
            raise
        finally:
            _progresso("", 0)
    st = {k: v for k, v in st.items() if k != "senha"}
    st.update(rede=ssid, tipo="coletivo", rede_reserva=ssid2)
    if registro:
        try:
            registrar({"dispositivo": st["dispositivo"], "etiqueta": "coletivo", "firmware": st.get("firmware", "")},
                      ssid, "", registro)
        except (OSError, KeyError):
            pass  # o registro e so conferencia
    return st


def reconhecer_placa(porta, reiniciar=True):
    """Ver _reconhecer. 2.0.0-alfa.16: placa muda ou falha da Serial -> reinicia
    a porta USB e tenta de novo uma vez ("portaReiniciada": True)."""
    _esperar_porta_estavel(porta)
    try:
        r = _reconhecer(porta)
    except ErroProvisionamento:
        raise
    except Exception as erro:  # noqa: BLE001
        if not _erro_serial(erro):
            raise
        r = None
    if r is None or r.get("muda"):  # pode ser so o momento: espera e tenta de novo
        time.sleep(PAUSA_MUDA_S)
        try:
            r = _reconhecer(porta)
        except ErroProvisionamento:
            raise
        except Exception as erro:  # noqa: BLE001
            if not _erro_serial(erro):
                raise
            r = None
    if (r is None or r.get("muda")) and reiniciar and reiniciar_porta(porta):
        try:
            r2 = _reconhecer(porta)
            r2["portaReiniciada"] = True
            return r2
        except Exception as erro:  # noqa: BLE001
            if not _erro_serial(erro):
                raise
    if r is None:
        raise ErroProvisionamento(MSG_PORTA_CAIU)
    return r


def _reconhecer(porta):
    """O que esta na USB: {"tipo": "individual", "status": {...}} (Coletor
    Individual respondendo), {"tipo": "coletivo"} (o Coletor Coletivo - nunca
    gravar) ou {"tipo": "desconhecida"} (placa nova, vazia ou com outro
    programa: precisa gravar o firmware).
    2.0.0-alfa.14: "muda": True quando a placa nao mandou nenhum byte (nem a
    mensagem de partida que toda ESP32 escreve ao reiniciar): a gravacao
    provavelmente vai falhar (cabo, placa sem energia, BOOT, defeito)."""
    recebido = []
    with _trava_usb:
        coletivo = _parece_coletivo(porta, recebido=recebido)
        if coletivo is not None:  # 2.1.0: com a situacao (dispositivo, firmware)
            return {"tipo": "coletivo", "status": coletivo or None}
        with _abrir(porta, recebido=recebido) as ser:
            aparelho = Aparelho(ser, log=lambda *_: None)
            try:
                aparelho.identificar(tentativas=6)
            except ErroProvisionamento:
                return {"tipo": "desconhecida", "muda": not any(recebido)}
            return {"tipo": "individual", "status": aparelho.status()}


class _SaidaEsptool:
    """Recebe o que o esptool escreve e transforma em progresso (o .exe
    nao tem console: sem isso o print do esptool falharia)."""

    def __init__(self, base, faixa, partes=1):
        self.base, self.faixa, self.texto = base, faixa, []
        self.partes, self.parte = max(1, partes), 0  # um arquivo de cada vez, cada um de 0 a 100%

    def write(self, texto):
        self.texto.append(texto)
        del self.texto[:-40]
        for pct in re.findall(r"(\d{1,3}(?:\.\d)?) ?%", texto):
            feito = (min(self.parte, self.partes - 1) + float(pct) / 100) / self.partes
            _progresso("gravando", self.base + feito * self.faixa)
        self.parte += texto.count("Hash of data verified")
        return len(texto)

    def flush(self):
        pass

    def ultimas(self):
        return " ".join("".join(self.texto).split())[-200:]


DICA_BOOT = ("segure o botão BOOT da placa enquanto clica em gravar e solte quando a barra começar a andar "
             "(algumas placas não entram no modo de gravação sozinhas)")


def _erro_gravacao(texto):
    """2.0.0-alfa.14: a mensagem do esptool (ingles) vira o que fazer."""
    t = str(texto or "")
    if "No serial data received" in t:
        return ("a placa não respondeu nada pela USB, nem ao reiniciar. Confira: 1) tire e recoloque o cabo USB; "
                "2) feche o monitor serial do Arduino IDE; 3) desligue fios ligados nos pinos da placa; 4) " + DICA_BOOT +
                ". Se continuar, teste outro cabo ou outra porta USB: a placa pode estar com defeito.")
    if "Wrong boot mode" in t or "Invalid head of packet" in t or "Timed out waiting for packet" in t:
        return "a placa respondeu, mas não entrou no modo de gravação: " + DICA_BOOT + "."
    if "could not open port" in t or "PermissionError" in t or "Acesso negado" in t or "Access is denied" in t:
        return "a porta USB está ocupada por outro programa (monitor serial do Arduino IDE ou outra janela do painel): feche-o e tente de novo."
    return f"{t}. Se repetir, {DICA_BOOT}."


def _rodar_esptool(argumentos, saida):
    import contextlib
    import esptool
    with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
        try:
            esptool.main(argumentos)
        except SystemExit as fim:
            if fim.code not in (0, None):
                raise ErroProvisionamento("a gravação falhou: " + _erro_gravacao(saida.ultimas() or str(fim.code))) from None
        except Exception as erro:  # noqa: BLE001 - FatalError do esptool, porta caiu...
            raise ErroProvisionamento("a gravação falhou: " + _erro_gravacao(f"{erro} {saida.ultimas()}")) from None


def _gravar_firmware(porta, arquivos, apagar=False):
    """Grava bootloader + particoes + boot_app0 + programa (o que o Arduino
    IDE faz no "Carregar"). Chamado com _trava_usb."""
    try:
        import esptool  # noqa: F401
    except ImportError:
        raise ErroProvisionamento("falta o gravador de firmware (pip install -r app/requirements.txt)") from None
    base = ["--chip", "esp32", "--port", porta, "--baud", str(BAUD_GRAVACAO)]
    if apagar:
        _progresso("apagando a placa", 2)
        _rodar_esptool(base + ["erase-flash"], _SaidaEsptool(2, 0))
    _progresso("gravando", 10)
    mapa = [x for endereco, caminho in arquivos for x in (endereco, caminho)]
    gravar = base + ["write-flash", "-z", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep"] + mapa
    try:
        _rodar_esptool(gravar, _SaidaEsptool(10, 80, len(arquivos)))
    except ErroProvisionamento as erro:
        # 2.0.0-alfa.16: porta presa (nenhum dado) - reinicia o USB e tenta mais uma vez
        if "não respondeu nada" not in str(erro):
            raise
        _progresso("reiniciando a porta USB", 10)
        if not reiniciar_porta(porta):
            raise
        _progresso("gravando", 10)
        _rodar_esptool(gravar, _SaidaEsptool(10, 80, len(arquivos)))
    _progresso("reiniciando a placa", 92)
    time.sleep(1.5)


def enderecos_deste_computador():
    """IPs IPv4 deste computador (para o coletor achar o servidor). O
    primeiro e o da rota padrao (o mais provavel)."""
    import socket
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # nao envia nada: so escolhe a placa de rede
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith(("127.", "169.254."))]


# ---------------------------------------------------------------------------
# Atualizacao pelo Wi-Fi (2.0.0-alfa.6): o .bin enviado pelo painel.
# ---------------------------------------------------------------------------
TAMANHO_MAX_FIRMWARE = 1310720  # particao de programa do esquema padrao (1,25 MB)


def ler_firmware_bin(dados):
    """Confere que `dados` e o firmware do Coletor Individual (.bin do Arduino)
    e devolve {"versao", "sha256", "tamanho"}. ErroProvisionamento senao."""
    import hashlib
    import re
    if not dados or len(dados) < 1024:
        raise ErroProvisionamento("arquivo vazio ou pequeno demais para ser um firmware")
    if len(dados) > TAMANHO_MAX_FIRMWARE:
        raise ErroProvisionamento(f"arquivo maior que a área de programa do ESP32 ({TAMANHO_MAX_FIRMWARE} bytes)")
    if dados[0] != 0xE9:
        raise ErroProvisionamento("não é um firmware de ESP32 (use o .bin do sketch, não o .bootloader nem o .merged)")
    if b"Coletor Individual - firmware " not in dados:
        raise ErroProvisionamento("esse firmware não é o do Coletor Individual (firmware/coletor_individual)")
    achou = re.search(rb"\x00(4\.\d+\.\d+(?:-[a-z]+\.\d+)?)\x00", dados)
    if not achou:
        raise ErroProvisionamento("não achei a versão dentro do firmware")
    return {"versao": achou.group(1).decode("ascii"), "sha256": hashlib.sha256(dados).hexdigest(), "tamanho": len(dados)}


def _porta_unica():
    import serial.tools.list_ports
    portas = list(serial.tools.list_ports.comports())
    if len(portas) == 1:
        return portas[0].device
    lista = ", ".join(f"{p.device} ({p.description})" for p in portas) or "nenhuma"
    raise ErroProvisionamento(f"escolha a porta com --porta (encontradas: {lista})")


def main(argv=None):
    import argparse
    import getpass
    env = ler_env()
    ap = argparse.ArgumentParser(description="Provisiona um Coletor Individual (firmware 4.0) pela USB.")
    ap.add_argument("--porta", help="porta USB (ex.: COM5); sem ela, usa a única encontrada")
    ap.add_argument("--ssid", default=env.get("COLETOR_WIFI_SSID", ""), help="rede Wi-Fi dedicada")
    ap.add_argument("--servidor", default=env.get("COLETOR_SERVIDOR") or f"http://{env.get('PAINEL_NOME_REDE') or 'painel'}.local", help="servidor local (http://...)")
    ap.add_argument("--sem-reiniciar", action="store_true", help="não reinicia o aparelho no fim")
    ap.add_argument("--listar", action="store_true", help="só lista as portas USB")
    args = ap.parse_args(argv)

    if args.listar:
        import serial.tools.list_ports
        for p in serial.tools.list_ports.comports():
            print(f"{p.device}\t{p.description}")
        return 0
    try:
        import serial.tools.list_ports
        porta = args.porta or _porta_unica()
        encontradas = [p.device for p in serial.tools.list_ports.comports()]
        if porta.upper() not in (p.upper() for p in encontradas):  # confere antes de pedir a senha
            raise ErroProvisionamento(f"a porta {porta} não existe agora: o ESP32 está conectado (cabo de dados)? "
                                      f"Portas encontradas: {', '.join(encontradas) or 'nenhuma'}")
        ssid = args.ssid or input("Rede Wi-Fi dedicada (SSID): ").strip()
        senha = env.get("COLETOR_WIFI_SENHA") or getpass.getpass("Senha da rede dedicada (não aparece): ")
        import serial
        import serial.tools.list_ports
        try:
            conexao = _abrir_reiniciando(porta, BAUD, 0.5)
        except serial.SerialException:
            portas = ", ".join(f"{p.device} ({p.description})" for p in serial.tools.list_ports.comports()) or "nenhuma"
            raise ErroProvisionamento(f"não consegui abrir a porta {porta}: o ESP32 está conectado? (cabo de dados, "
                                      f"outra porta USB) ou outro programa está usando a porta (feche o monitor serial "
                                      f"do Arduino IDE). Portas encontradas: {portas}") from None
        with conexao as ser:
            print(f"Porta {porta} aberta - aguardando o aparelho...")
            time.sleep(2.0)  # a placa reinicia (_abrir_reiniciando) e termina a partida
            ser.reset_input_buffer()
            st = provisionar(Aparelho(ser), receptor_push.chave_mestra(), ssid, senha, args.servidor,
                             ap_senha=senha_ap(), reiniciar=not args.sem_reiniciar)
    except ErroProvisionamento as erro:
        print(f"ERRO: {erro}")
        return 1
    registrar(st, ssid, args.servidor)
    print()
    print("Provisionado com sucesso.")
    print(f"  Etiqueta : {st.get('etiqueta')}   (cole no aparelho e na máquina)")
    print(f"  Aparelho : {st.get('dispositivo')}  · firmware {st.get('firmware')}")
    print(f"  Rede     : {ssid}  ->  servidor {args.servidor}")
    print("Próximo passo: instalar na máquina e adotar em Configurações → Máquinas → Coletores.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
