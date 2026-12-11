"""
2.0.0-alfa.27: os Coletores Individuais acham o painel sozinhos, mesmo
quando o IP do computador da fabrica muda (DHCP do roteador) - sem reservar
IP, sem regravar nada.

Duas pecas, so no computador da fabrica (nunca na VPS, nunca num servidor de
teste - so com o painel na porta 80, a do .exe):

1. Farol (`Farol`): a cada FAROL_INTERVALO_S o painel avisa a rede local por
   UDP broadcast: "PAINEL-COLETORES 1 <porta>" na porta
   COLETOR_DESCOBERTA_PORTA do .env. O firmware 4.0.0-alfa.9 escuta e, quando
   o servidor configurado para de responder, experimenta o IP de quem mandou o
   aviso. O aviso nao tem segredo: o coletor so aceita o endereco novo se a
   resposta vier assinada com a chave dele (`srv_assinatura`, ver
   receptor_push.assinatura_servidor) - um aviso falso nao leva os ciclos.

2. Reapontar (`Reapontador`): para coletores com firmware que ainda nao ouve o
   farol (4.0.0-alfa.8, que ja tem a pagina com POST /config) - e como rede de
   seguranca para os mais novos. A cada REAPONTAR_INTERVALO_S procura os
   coletores ADOTADOS calados ha mais de SILENCIO_S; acha cada um pelo ultimo
   IP conhecido (ou varrendo a rede local /24, no maximo a cada VARRER_A_CADA_S)
   pelo GET /info, confere que e ele mesmo e:
     - se o servidor configurado nele ja e este computador: nao mexe (calado
       por outro motivo);
     - se o servidor configurado responde (outro computador, um teste): nao
       mexe - nunca "rouba" um coletor de um servidor vivo;
     - senao: POST /config com a senha do equipamento, a mesma rede Wi-Fi e o
       servidor = o IP deste computador na rede dele. O coletor grava e
       reinicia; os ciclos guardados na flash dele chegam em seguida.
   Tudo vai para a auditoria e para o app.log.
"""

import ipaddress
import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

log = logging.getLogger("painel")

PREFIXO_FAROL = "PAINEL-COLETORES 1 "
PREFIXO_COLETIVO = "HORIMETRO-COLETIVO 1 "   # firmware 3.3.0 do Coletor Coletivo
ANUNCIO_COLETIVO_VALIDO_S = 60
FAROL_INTERVALO_S = 5
REAPONTAR_INTERVALO_S = 60
CARENCIA_S = 120            # depois de abrir o app: os coletores voltam sozinhos primeiro
SILENCIO_S = 180            # calado ha mais que isso (e sem o servidor dele no ar): reapontar
REPETIR_APARELHO_S = 600    # no maximo uma tentativa por aparelho a cada 10 min
VARRER_A_CADA_S = 180       # varredura da rede local no maximo a cada 3 min (enquanto houver calado sem achar)
VARRER_TIMEOUT_S = 2.5      # o ESP32 atras do repetidor demora: 0,8 s perdia 6 de 8 coletores (11/12/2026)
FIRMWARE_COM_CONFIG = "4.0.0-alfa.8"   # POST /config pelo IP da fabrica
FIRMWARE_COM_FAROL = "4.0.0-alfa.9"    # ouve o farol e confere a assinatura


def mensagem_farol(porta_http, lendo_coletivo=False):
    """"PAINEL-COLETORES 1 <porta>[ L]". O " L" (firmware 3.3.0 do Coletor
    Coletivo) diz que o painel esta lendo o Coletor Coletivo pelo Wi-Fi: se o
    painel avisa que esta lendo e nao chega ate ele, o caminho (repetidor)
    esta com problema e ele se recupera sozinho."""
    return f"{PREFIXO_FAROL}{int(porta_http)}{' L' if lendo_coletivo else ''}".encode("ascii")


def ler_farol(dados):
    """b"PAINEL-COLETORES 1 80 L" -> 80; outra coisa -> None (o que o firmware faz)."""
    try:
        texto = dados.decode("ascii")
    except (UnicodeDecodeError, AttributeError):
        return None
    if not texto.startswith(PREFIXO_FAROL):
        return None
    partes = texto[len(PREFIXO_FAROL):].split()
    try:
        porta = int(partes[0]) if partes else 0
    except ValueError:
        return None
    return porta if 1 <= porta <= 65535 else None


def ler_anuncio_coletivo(dados):
    """b"HORIMETRO-COLETIVO 1 <id do aparelho>" -> o id; outra coisa -> None."""
    try:
        texto = dados.decode("ascii").strip()
    except (UnicodeDecodeError, AttributeError):
        return None
    if not texto.startswith(PREFIXO_COLETIVO):
        return None
    ident = texto[len(PREFIXO_COLETIVO):].strip()
    return ident if ident and len(ident) <= 40 and ident.replace("-", "").isalnum() else None


def ips_locais():
    """IPv4 deste computador nas redes locais (o da rota padrao primeiro)."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # nao envia nada: so escolhe a placa de rede
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if info[4][0] not in ips:
                ips.append(info[4][0])
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith(("127.", "169.254.", "0."))]


def _rede24(ip):
    try:
        return ipaddress.ip_network(f"{ip}/24", strict=False)
    except ValueError:
        return None


def ip_na_rede_do(meus, ip_aparelho):
    """O IP deste computador na mesma rede (/24) do aparelho; senao o primeiro."""
    rede = _rede24(ip_aparelho) if ip_aparelho else None
    for ip in meus:
        if rede is not None and ipaddress.ip_address(ip) in rede:
            return ip
    return meus[0] if meus else None


def separar_servidor(url):
    """"http://192.168.15.4:8080/x" -> ("192.168.15.4", 8080); ilegivel -> (None, None)."""
    try:
        partes = urllib.parse.urlsplit(str(url or "").strip())
        if partes.scheme != "http" or not partes.hostname:
            return None, None
        return partes.hostname, partes.port or 80
    except ValueError:
        return None, None


def url_servidor(ip, porta):
    return f"http://{ip}" + ("" if int(porta) == 80 else f":{int(porta)}")


# ---------------------------------------------------------------------------
# Farol
# ---------------------------------------------------------------------------
class Farol:
    def __init__(self, porta_http, porta_udp, ips=ips_locais, intervalo=FAROL_INTERVALO_S, lendo_coletivo=lambda: False):
        self.porta_http = int(porta_http)
        self.lendo_coletivo = lendo_coletivo
        self.mensagem = mensagem_farol(porta_http)
        self.porta_udp = int(porta_udp)
        self.ips = ips
        self.intervalo = intervalo
        self._parar = threading.Event()
        self._thread = None
        self.enviados = 0

    def enviar_uma_vez(self):
        """Um aviso por placa de rede (ao broadcast geral e ao da rede /24)."""
        try:
            self.mensagem = mensagem_farol(self.porta_http, bool(self.lendo_coletivo()))
        except Exception:  # noqa: BLE001 - na duvida, avisa sem o " L" (o Coletivo nao se mexe)
            self.mensagem = mensagem_farol(self.porta_http)
        for ip in self.ips():
            destinos = {"255.255.255.255"}
            rede = _rede24(ip)
            if rede is not None:
                destinos.add(str(rede.broadcast_address))
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.bind((ip, 0))  # sai por esta placa de rede
                    for destino in destinos:
                        s.sendto(self.mensagem, (destino, self.porta_udp))
                        self.enviados += 1
            except OSError:
                continue  # placa sem rede agora: tenta de novo na proxima volta

    def _rodar(self):
        while not self._parar.is_set():
            try:
                self.enviar_uma_vez()
            except Exception:  # noqa: BLE001 - o farol nunca derruba o painel
                log.exception("Farol dos coletores")
            self._parar.wait(self.intervalo)

    def iniciar(self):
        self._thread = threading.Thread(target=self._rodar, name="farol-coletores", daemon=True)
        self._thread.start()
        log.info("Farol dos coletores ligado (UDP %s, a cada %s s)", self.porta_udp, self.intervalo)
        return self

    def parar(self):
        self._parar.set()


# ---------------------------------------------------------------------------
# Aviso do Coletor Coletivo (firmware 3.3.0)
# ---------------------------------------------------------------------------
class OuvinteColetivo:
    """Escuta o aviso que o Coletor Coletivo manda a cada 5 s e guarda de que
    IP ele veio: o monitor_wifi experimenta esse endereco primeiro (o
    Coletor Coletivo pode trocar de IP - DHCP - e continua sendo achado)."""

    def __init__(self, porta_udp, agora=time.monotonic):
        self.porta_udp = int(porta_udp)
        self.agora = agora
        self._ultimo = None  # (ip, id, instante)
        self._parar = threading.Event()
        self._sock = None

    def anotar(self, dados, ip):
        ident = ler_anuncio_coletivo(dados)
        if ident:
            self._ultimo = (ip, ident, self.agora())
        return ident

    def endereco_recente(self, max_idade=ANUNCIO_COLETIVO_VALIDO_S):
        u = self._ultimo
        return u[0] if u and self.agora() - u[2] <= max_idade else None

    def _rodar(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.porta_udp))
            s.settimeout(1.0)
        except OSError:
            log.warning("Aviso do Coletor Coletivo: porta UDP %s indisponivel - segue pelos enderecos conhecidos", self.porta_udp)
            return
        self._sock = s
        while not self._parar.is_set():
            try:
                dados, (ip, _porta) = s.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                if self._parar.wait(1.0):
                    break
                continue
            antes = self.endereco_recente()
            if self.anotar(dados, ip) and antes != ip:
                log.info("Coletor Coletivo avisou que esta em %s", ip)
        s.close()

    def iniciar(self):
        threading.Thread(target=self._rodar, name="ouvinte-coletivo", daemon=True).start()
        return self

    def parar(self):
        self._parar.set()


# ---------------------------------------------------------------------------
# Reapontar
# ---------------------------------------------------------------------------
# sem proxy do Windows: os coletores estao na rede local
_abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def _get_info(ip, timeout=2.0):
    try:
        with _abrir(f"http://{ip}/info", timeout=timeout) as r:
            if r.status != 200:
                return None
            dados = json.loads(r.read(16384).decode("utf-8", errors="replace"))
            return dados if isinstance(dados, dict) else None
    except (OSError, ValueError):
        return None


def _post_config(ip, campos, timeout=5.0):
    corpo = urllib.parse.urlencode(campos).encode("utf-8")
    pedido = urllib.request.Request(f"http://{ip}/config", data=corpo, method="POST",
                                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with _abrir(pedido, timeout=timeout) as r:
            return r.status, r.read(4096).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as erro:
        return erro.code, erro.read(4096).decode("utf-8", errors="replace")
    except OSError as erro:
        return 0, str(erro)


def _servidor_responde(host, porta, timeout=1.5):
    try:
        with socket.create_connection((host, porta), timeout=timeout):
            return True
    except OSError:
        return False


def _quando(texto):
    try:
        return datetime.fromisoformat(str(texto).replace(" ", "T")[:19])
    except ValueError:
        return None


class Reapontador:
    def __init__(self, banco, porta_http, senha_equipamento, mais_nova, ips=ips_locais,
                 get_info=_get_info, post_config=_post_config, servidor_responde=_servidor_responde,
                 agora=time.monotonic, iniciado_em=None):
        self.banco = banco
        self.porta_http = int(porta_http)
        self.senha_equipamento = senha_equipamento  # () -> a senha da rede COLETOR-xxxxxx gravada nos coletores
        self.mais_nova = mais_nova                  # (a, b) -> True se a versao a e mais nova que b
        self.ips = ips
        self.get_info = get_info
        self.post_config = post_config
        self.servidor_responde = servidor_responde
        self.agora = agora
        self.iniciado_em = agora() if iniciado_em is None else iniciado_em
        self._tentado = {}       # dispositivo -> instante da ultima tentativa
        self._varrido_em = None
        self._parar = threading.Event()
        self._thread = None

    # -- regras -------------------------------------------------------------
    def _versao_ok(self, versao, minima):
        return versao == minima or self.mais_nova(versao, minima)

    def calados(self, agora_relogio=None):
        """Coletores adotados, com a pagina /config, calados ha mais de SILENCIO_S."""
        agora_relogio = agora_relogio or datetime.now()
        saida = []
        for d in self.banco.listar_dispositivos():
            if d.get("perfil") != "unitario" or d.get("situacao") != "ativo":
                continue
            if not self._versao_ok(str(d.get("firmware") or ""), FIRMWARE_COM_CONFIG):
                continue
            visto = _quando(d.get("ultimo_contato"))
            if visto is not None and (agora_relogio - visto).total_seconds() < SILENCIO_S:
                continue
            saida.append(d)
        return saida

    def decidir(self, d, info, meus, ip_aparelho):
        """None = nao mexer (com o motivo no log); senao o servidor novo."""
        if not isinstance(info, dict) or info.get("dispositivo") != d["dispositivo"]:
            return None, "outro aparelho nesse IP"
        if not info.get("ssid"):
            return None, "sem rede configurada"
        host, porta = separar_servidor(info.get("servidor"))
        if host is None:
            return None, "servidor configurado ilegivel"
        saude = info.get("saude") if isinstance(info.get("saude"), dict) else {}
        h_usado, p_usado = separar_servidor(saude.get("servidor"))
        if (host in meus and porta == self.porta_http) or (h_usado in meus and p_usado == self.porta_http):
            return None, "ja aponta para este computador"
        firmware = str(info.get("firmware") or d.get("firmware") or "")
        if host.endswith(".local"):
            if self._versao_ok(firmware, FIRMWARE_COM_FAROL):
                return None, "usa o nome na rede e acha o servidor sozinho"
        elif self.servidor_responde(host, porta):
            return None, f"o servidor dele ({host}:{porta}) esta no ar"
        meu = ip_na_rede_do(meus, ip_aparelho)
        if not meu:
            return None, "este computador sem rede"
        return url_servidor(meu, self.porta_http), ""

    def _senha_para(self, info):
        senha = str(self.senha_equipamento() or "")
        if len(senha) >= 8:
            return senha
        etiqueta = str(info.get("etiqueta") or "")
        return "coletor-" + etiqueta[3:] if etiqueta.startswith("CI-") else ""

    def reapontar(self, d, ip, info, meus):
        novo, motivo = self.decidir(d, info, meus, ip)
        nome = d.get("apelido") or info.get("etiqueta") or d["dispositivo"]
        if not novo:
            log.info("Coletor %s calado (IP %s): nao reapontado - %s", nome, ip, motivo)
            return False
        senha = self._senha_para(info)
        if not senha:
            log.warning("Coletor %s: sem a senha do equipamento para reapontar", nome)
            return False
        antigo = info.get("servidor")
        status, texto = self.post_config(ip, {"senha_equip": senha, "ssid": info["ssid"], "senha": "", "servidor": novo})
        if status == 200:
            log.info("Coletor %s reapontado: %s -> %s (o coletor reinicia e manda o que guardou)", nome, antigo, novo)
            try:
                self.banco.registrar_alteracao(
                    datetime.now().isoformat(timespec="seconds"), "local", "reapontar automatico",
                    f"dispositivo:{d['dispositivo']}",
                    f"Coletor {nome} reapontado sozinho: o servidor {antigo} nao respondia; agora {novo}.")
            except Exception:  # noqa: BLE001 - a auditoria nunca impede
                pass
            return True
        log.warning("Coletor %s: reapontar falhou (HTTP %s: %s)", nome, status, " ".join(str(texto).split())[:120])
        return False

    def _varrer(self, meus):
        """{dispositivo: (ip, info)} dos coletores que respondem na rede /24 deste computador."""
        alvos = []
        for ip in meus:
            rede = _rede24(ip)
            if rede is None or not rede.is_private:
                continue
            alvos += [str(h) for h in rede.hosts() if str(h) not in meus]
        achados = {}

        def olhar(ip):
            info = self.get_info(ip, timeout=VARRER_TIMEOUT_S)
            if isinstance(info, dict) and str(info.get("dispositivo") or "").startswith("esp-"):
                achados[info["dispositivo"]] = (ip, info)

        with ThreadPoolExecutor(max_workers=64) as executor:
            list(executor.map(olhar, alvos))
        return achados

    def verificar(self):
        """Uma volta. Devolve quantos foram reapontados."""
        agora = self.agora()
        if agora - self.iniciado_em < CARENCIA_S:
            return 0
        meus = self.ips()
        if not meus:
            return 0
        pendentes = [d for d in self.calados()
                     if agora - self._tentado.get(d["dispositivo"], -1e12) >= REPETIR_APARELHO_S]
        if not pendentes:
            return 0
        feitos, sem_resposta = 0, []
        for d in pendentes:
            ip = d.get("ip")
            info = self.get_info(ip) if ip and ip not in meus and _rede24(ip) is not None else None
            if isinstance(info, dict) and info.get("dispositivo") == d["dispositivo"]:
                self._tentado[d["dispositivo"]] = agora
                feitos += self.reapontar(d, ip, info, meus)
            else:
                sem_resposta.append(d)
        if sem_resposta and (self._varrido_em is None or agora - self._varrido_em >= VARRER_A_CADA_S):
            self._varrido_em = agora
            achados = self._varrer(meus)
            for d in sem_resposta:
                if d["dispositivo"] in achados:  # nao achado: tenta de novo na proxima volta (sem esperar 10 min)
                    self._tentado[d["dispositivo"]] = agora
                    ip, info = achados[d["dispositivo"]]
                    feitos += self.reapontar(d, ip, info, meus)
        return feitos

    def _rodar(self):
        while not self._parar.wait(REAPONTAR_INTERVALO_S):
            try:
                self.verificar()
            except Exception:  # noqa: BLE001 - nunca derruba o painel
                log.exception("Reapontar coletores")

    def iniciar(self):
        self._thread = threading.Thread(target=self._rodar, name="reapontar-coletores", daemon=True)
        self._thread.start()
        return self

    def parar(self):
        self._parar.set()
