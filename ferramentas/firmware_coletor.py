"""
Biblioteca do firmware dos coletores: Individual (2.0.0-alfa.13) e Coletivo
(2.0.0-alfa.27; gravado pela USB desde a 2.1.0).

Os ~50 coletores sao replicas: todos rodam o MESMO firmware (rede, servidor
e chave ficam na memoria de cada placa, gravados no preparo). Por isso o
proprio app guarda o firmware e ninguem precisa procurar arquivo:

  - EMBUTIDO: o .exe da fabrica leva o firmware compilado
    (ferramentas/compilar_firmware.py -> firmware/coletor_individual/build/,
    fora do git). Rodando pelo codigo-fonte, vale a mesma pasta build/.
  - INSTALADO: na pasta de dados do app (firmware_coletor/). Ao iniciar,
    instalar_embutido() copia o embutido para la quando ele e MAIS NOVO que o
    instalado (nunca no meio de uma atualizacao em ondas). Um .bin enviado
    pelo painel ("Enviar firmware") continua valendo ate chegar um mais novo.

Arquivos instalados (os 4 que o Arduino IDE grava pela USB):
  coletor_individual.bin  programa (0x10000) - tambem o da atualizacao pelo Wi-Fi
  bootloader.bin          0x1000
  partitions.bin          0x8000  (tabela de particoes: a mesma do sketch)
  boot_app0.bin           0xe000  (faz a placa iniciar pelo programa novo)
Sem os 3 auxiliares, so a atualizacao pelo Wi-Fi funciona (o .bin enviado
pelo painel traz so o programa) - a gravacao pela USB pede o embutido.
"""

import os
import re
import shutil
import sys
from datetime import datetime

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ARQ_APP = "coletor_individual.bin"
ARQ_BOOT = "bootloader.bin"
ARQ_PART = "partitions.bin"
ARQ_APP0 = "boot_app0.bin"
AUXILIARES = (ARQ_BOOT, ARQ_PART, ARQ_APP0)
# endereco na flash de cada arquivo (ESP32 classico, esquema de particao padrao)
ENDERECOS = (("0x1000", ARQ_BOOT), ("0x8000", ARQ_PART), ("0xe000", ARQ_APP0), ("0x10000", ARQ_APP))
# nomes que o arduino-cli / Arduino IDE ("Exportar binario compilado") usam
NOMES_ARDUINO = {ARQ_APP: "coletor_individual.ino.bin", ARQ_BOOT: "coletor_individual.ino.bootloader.bin",
                 ARQ_PART: "coletor_individual.ino.partitions.bin", ARQ_APP0: "boot_app0.bin"}

_ETAPAS = {"alfa": 0, "alpha": 0, "beta": 1, "rc": 2}

# 2.0.0-alfa.27: versao atual do firmware do Coletor Coletivo
# (firmware/coletor_coletivo/coletor_coletivo.ino, FIRMWARE_VERSAO - o teste
# confere que as duas andam juntas). O painel marca o Coletivo "em dia" ou
# "desatualizado" como faz com os Coletores Individuais.
VERSAO_COLETIVO = "3.4.0"
ARQ_COLETIVO = "coletor_coletivo.ino.bin"  # so o programa: o Coletivo atualiza pelo Wi-Fi (POST /atualizar)


def pasta_coletivo_embutida():
    """Onde esta o firmware do Coletor Coletivo que veio com o app: dentro do
    .exe ou, pelo codigo-fonte, a saida do arduino-cli (--export-binaries)."""
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "firmware_coletivo")
    return os.path.join(RAIZ, "firmware", "coletor_coletivo", "build", "esp32.esp32.esp32")


# 2.1.0: o Coletivo tambem e gravado pela USB (docs/plano-dois-firmwares.md)
# - os mesmos 4 arquivos do Individual, com os nomes do arduino-cli --export-binaries
NOMES_COLETIVO_USB = (("0x1000", "coletor_coletivo.ino.bootloader.bin"), ("0x8000", "coletor_coletivo.ino.partitions.bin"),
                      ("0xe000", "boot_app0.bin"), ("0x10000", ARQ_COLETIVO))
TIPOS = ("individual", "coletivo")


def arquivos_usb_coletivo(pasta=None):
    """[(endereco, caminho)] do Coletivo para gravar pela USB, ou None se faltar algum."""
    pasta = pasta or pasta_coletivo_embutida()
    saida = [(endereco, os.path.join(pasta, nome)) for endereco, nome in NOMES_COLETIVO_USB]
    return saida if all(os.path.isfile(c) for _e, c in saida) else None


def coletivo_embutido(pasta=None):
    """{"caminho", "versao", "tamanho", "usb"} do firmware do Coletor Coletivo
    que veio com o app (2.0.0-alfa.27), ou None. Vale so se o .bin tiver a
    versao VERSAO_COLETIVO dentro (um .bin velho no build/ nunca e oferecido).
    usb (2.1.0): os 4 arquivos estao la (da para gravar pela USB)."""
    pasta = pasta or pasta_coletivo_embutida()
    caminho = os.path.join(pasta, ARQ_COLETIVO)
    try:
        with open(caminho, "rb") as arquivo:
            dados = arquivo.read()
    except OSError:
        return None
    if b"\x00" + VERSAO_COLETIVO.encode() + b"\x00" not in dados:
        return None
    return {"caminho": caminho, "versao": VERSAO_COLETIVO, "tamanho": len(dados),
            "usb": arquivos_usb_coletivo(pasta) is not None}


def chave_versao(versao):
    """"4.0.0-alfa.6" -> (4, 0, 0, 0, 6); "4.0.0" (final) > qualquer alfa/beta/rc
    da mesma versao. Texto ilegivel -> (-1,) (perde de qualquer versao)."""
    achou = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-([a-z]+)\.?(\d+)?)?", str(versao or "").strip())
    if not achou:
        return (-1,)
    a, b, c, etapa, n = achou.groups()
    return (int(a), int(b), int(c), _ETAPAS.get(etapa, -1) if etapa else 9, int(n or 0))


def mais_nova(a, b):
    """True se a versao a e mais nova que b."""
    return chave_versao(a) > chave_versao(b)


def pasta_embutida():
    """Onde esta o firmware que veio com o app: dentro do .exe (PyInstaller)
    ou, pelo codigo-fonte, firmware/coletor_individual/build/."""
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "firmware_coletor")
    return os.path.join(RAIZ, "firmware", "coletor_individual", "build")


def _arquivo(pasta, nome):
    """O arquivo `nome` na pasta, com o nome padrao ou o do Arduino."""
    for candidato in (nome, NOMES_ARDUINO.get(nome, "")):
        caminho = os.path.join(pasta, candidato) if candidato else ""
        if caminho and os.path.isfile(caminho):
            return caminho
    return None


def ler_pasta(pasta):
    """{versao, sha256, tamanho, usb} do firmware na pasta, ou None (sem
    programa, ou um arquivo que nao e o do Coletor Individual). usb = os 3
    auxiliares estao la (da para gravar uma placa pela USB)."""
    import provisionar_coletor
    app = _arquivo(pasta, ARQ_APP) if pasta and os.path.isdir(pasta) else None
    if not app:
        return None
    try:
        with open(app, "rb") as arq:
            meta = provisionar_coletor.ler_firmware_bin(arq.read())
    except (OSError, provisionar_coletor.ErroProvisionamento):
        return None
    meta["usb"] = all(_arquivo(pasta, n) for n in AUXILIARES)
    return meta


def arquivos_usb(pasta):
    """[(endereco, caminho)] para gravar pela USB, ou None se faltar algum."""
    saida = []
    for endereco, nome in ENDERECOS:
        caminho = _arquivo(pasta, nome)
        if not caminho:
            return None
        saida.append((endereco, caminho))
    return saida


def _copiar(origem, destino_pasta, nome):
    caminho = _arquivo(origem, nome)
    if caminho:
        temporario = os.path.join(destino_pasta, nome + ".novo")
        shutil.copyfile(caminho, temporario)
        os.replace(temporario, os.path.join(destino_pasta, nome))  # nunca fica um arquivo pela metade


def instalar_embutido(pasta_instalada, meta_instalada, campanha_andando=False, embutida=None, agora=None):
    """Chamado ao iniciar o app. Devolve a meta nova para guardar (ou None se
    nada mudou). Copia o programa embutido quando ele e mais novo que o
    instalado (ou nao ha instalado) - nunca durante uma campanha; os
    auxiliares (bootloader, particoes, boot_app0) sao copiados sempre que
    faltarem, porque nao mudam de uma versao para outra do firmware."""
    embutida = embutida or pasta_embutida()
    emb = ler_pasta(embutida)
    if not emb:
        return None
    os.makedirs(pasta_instalada, exist_ok=True)
    if emb["usb"]:
        for nome in AUXILIARES:
            if not os.path.isfile(os.path.join(pasta_instalada, nome)):
                _copiar(embutida, pasta_instalada, nome)
    instalado_ok = bool(meta_instalada and meta_instalada.get("sha256")
                        and os.path.isfile(os.path.join(pasta_instalada, ARQ_APP)))
    if campanha_andando or (instalado_ok and not mais_nova(emb["versao"], meta_instalada.get("versao"))):
        return None
    if emb["usb"]:  # programa novo: auxiliares do mesmo build, juntos
        for nome in AUXILIARES:
            _copiar(embutida, pasta_instalada, nome)
    _copiar(embutida, pasta_instalada, ARQ_APP)
    return {"versao": emb["versao"], "sha256": emb["sha256"], "tamanho": emb["tamanho"], "origem": "embutido",
            "enviadoEm": (agora or datetime.now()).isoformat(timespec="seconds")}


def situacao(pasta_instalada, meta_instalada):
    """Para o painel: o firmware instalado (com "usb") e o que veio com o app."""
    emb = ler_pasta(pasta_embutida())
    inst = dict(meta_instalada) if meta_instalada else None
    if inst is not None:
        inst["usb"] = arquivos_usb(pasta_instalada) is not None
    return {"instalado": inst, "embutido": {k: emb[k] for k in ("versao", "usb")} if emb else None}
