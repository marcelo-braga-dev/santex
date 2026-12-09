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


def provisionar(aparelho, mestra, ssid, senha, servidor, ap_senha="", hora=None, reiniciar=True, tentativas_id=10):
    """Provisiona e confere. Devolve o STATUS final (dict). Nunca registra a
    chave nem as senhas no log."""
    if not mestra:
        raise ErroProvisionamento("falta a COLETOR_CHAVE_MESTRA (rode python ferramentas/gerar_segredos.py)")
    if not ssid or len(ssid) > 32:
        raise ErroProvisionamento("rede Wi-Fi (SSID) vazia ou com mais de 32 caracteres")
    if len(senha or "") > 63 or (senha and len(senha) < 8):
        raise ErroProvisionamento("senha da rede Wi-Fi: de 8 a 63 caracteres (WPA2)")
    servidor = (servidor or "").strip().rstrip("/")
    if not servidor.startswith("http://"):
        raise ErroProvisionamento("servidor precisa começar com http:// (ex.: http://<IP-do-computador>)")
    dispositivo = aparelho.identificar(tentativas_id)
    aparelho.log(f"Aparelho: {dispositivo}")
    chave = receptor_push.chave_do_aparelho(mestra, dispositivo)
    aparelho.comando(f"SSID {ssid}")
    aparelho.comando(f"SENHA {senha or ''}", "SENHA")  # vazia = rede aberta
    aparelho.comando(f"SERVIDOR {servidor}")
    aparelho.comando(f"CHAVE {chave}")
    if ap_senha and len(ap_senha) >= 8:
        aparelho.comando(f"APSENHA {ap_senha}")
    aparelho.comando(f"HORA {hora if hora is not None else hora_local_epoch()}")
    st = aparelho.status()
    if st.get("dispositivo") != dispositivo or not st.get("provisionado") or st.get("ssid") != ssid or st.get("servidor") != servidor:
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
        saida.append({"porta": p.device, "descricao": p.description or "", "chip": VIDS_USB_SERIAL.get(vid, ""),
                      "provavelEsp": vid in VIDS_USB_SERIAL})
    return sorted(saida, key=lambda x: (not x["provavelEsp"], x["porta"]))


def _abrir(porta):
    import serial
    try:
        ser = serial.Serial(porta, BAUD, timeout=0.5)
    except serial.SerialException:
        raise ErroProvisionamento(f"não consegui abrir a {porta}: a placa está conectada (cabo de dados)? Feche o monitor "
                                  "serial do Arduino IDE, se estiver aberto.") from None
    time.sleep(2.0)  # abrir a porta reinicia a maioria das placas
    ser.reset_input_buffer()
    return ser


def ler_aparelho(porta):
    """Le o STATUS de um Coletor Individual na USB (sem gravar nada)."""
    with _trava_usb, _abrir(porta) as ser:
        aparelho = Aparelho(ser, log=lambda *_: None)
        aparelho.identificar()
        return aparelho.status()


def preparar_pela_usb(porta, mestra, ssid, senha, servidor, ap_senha="", registro=None, gravar=None, apagar=False):
    """Provisiona pela USB (o que o terminal fazia) e devolve o STATUS.
    2.0.0-alfa.13: gravar = [(endereco, arquivo)] grava o firmware antes
    (apagar=True apaga a flash inteira antes - placa nova ou com outro
    programa; sem apagar, os ciclos guardados e a configuracao ficam)."""
    with _trava_usb:
        try:
            if gravar:
                _gravar_firmware(porta, gravar, apagar)
            _progresso("preparando", 95)
            with _abrir(porta) as ser:
                # depois de gravar, a 1a partida formata a memoria dos ciclos: espera mais
                st = provisionar(Aparelho(ser, log=lambda *_: None), mestra, ssid, senha, servidor, ap_senha=ap_senha,
                                 tentativas_id=30 if gravar else 10)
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


def _parece_coletivo(porta, segundos=3.0):
    """Escuta (sem enviar nada) a abertura da placa a 9600: o Coletor Coletivo
    se apresenta com "Controle de producao - horimetro". Nunca se manda
    comando a ele por aqui (o "X" dele apaga os ciclos)."""
    import serial
    try:
        ser = serial.Serial(porta, BAUD_COLETIVO, timeout=0.3)
    except serial.SerialException:
        raise ErroProvisionamento(f"não consegui abrir a {porta}: a placa está conectada (cabo de dados)? Feche o monitor "
                                  "serial do Arduino IDE, se estiver aberto.") from None
    try:
        fim = time.monotonic() + segundos
        while time.monotonic() < fim:
            if ASSINATURA_COLETIVO in ser.readline().decode("ascii", errors="replace").lower():
                return True
        return False
    finally:
        ser.close()


def reconhecer_placa(porta):
    """O que esta na USB: {"tipo": "individual", "status": {...}} (Coletor
    Individual respondendo), {"tipo": "coletivo"} (o Coletor Coletivo - nunca
    gravar) ou {"tipo": "desconhecida"} (placa nova, vazia ou com outro
    programa: precisa gravar o firmware)."""
    with _trava_usb:
        if _parece_coletivo(porta):
            return {"tipo": "coletivo"}
        with _abrir(porta) as ser:
            aparelho = Aparelho(ser, log=lambda *_: None)
            try:
                aparelho.identificar(tentativas=6)
            except ErroProvisionamento:
                return {"tipo": "desconhecida"}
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


def _rodar_esptool(argumentos, saida):
    import contextlib
    import esptool
    with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
        try:
            esptool.main(argumentos)
        except SystemExit as fim:
            if fim.code not in (0, None):
                raise ErroProvisionamento("a gravação falhou: " + (saida.ultimas() or str(fim.code))) from None
        except Exception as erro:  # noqa: BLE001 - FatalError do esptool, porta caiu...
            raise ErroProvisionamento(f"a gravação falhou: {erro}. Se repetir, segure o botão BOOT da placa ao "
                                      "clicar em gravar (algumas placas não entram no modo de gravação sozinhas)") from None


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
    _rodar_esptool(base + ["write-flash", "-z", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep"] + mapa,
                   _SaidaEsptool(10, 80, len(arquivos)))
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
            conexao = serial.Serial(porta, BAUD, timeout=0.5)
        except serial.SerialException:
            portas = ", ".join(f"{p.device} ({p.description})" for p in serial.tools.list_ports.comports()) or "nenhuma"
            raise ErroProvisionamento(f"não consegui abrir a porta {porta}: o ESP32 está conectado? (cabo de dados, "
                                      f"outra porta USB) ou outro programa está usando a porta (feche o monitor serial "
                                      f"do Arduino IDE). Portas encontradas: {portas}") from None
        with conexao as ser:
            print(f"Porta {porta} aberta - aguardando o aparelho...")
            time.sleep(2.0)  # abrir a porta reinicia a maioria das placas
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
