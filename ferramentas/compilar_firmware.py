"""
Compila o firmware do Coletor Individual e deixa os 4 arquivos da gravacao
em firmware/coletor_individual/build/ (fora do git) - 2.0.0-alfa.13.

Essa pasta e o "firmware embutido": o app rodando pelo codigo-fonte usa ela
direto, e o gerar/exe_fabrica.py a coloca dentro do .exe. Ao abrir, o app
instala sozinho o firmware embutido quando ele e mais novo que o instalado
(ferramentas/firmware_coletor.py) - ninguem precisa enviar o .bin pelo painel.

Uso:
    python ferramentas/compilar_firmware.py            # compila se o .ino mudou
    python ferramentas/compilar_firmware.py --forcar   # compila sempre

Precisa do arduino-cli (o que vem dentro do Arduino IDE serve) com o nucleo
esp32 instalado. O segredos.h do sketch e gerado antes por
ferramentas/gerar_segredos.py (so leva o nome do painel na rede, nada secreto).
"""

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "ferramentas"))

import firmware_coletor  # noqa: E402

SKETCH = os.path.join(RAIZ, "firmware", "coletor_individual")
INO = os.path.join(SKETCH, "coletor_individual.ino")
BUILD = os.path.join(SKETCH, "build")
FQBN = "esp32:esp32:esp32"


def versao_do_ino():
    with open(INO, encoding="utf-8") as arq:
        achou = re.search(r'FIRMWARE_VERSAO = "([^"]+)"', arq.read())
    return achou.group(1) if achou else None


def achar_arduino_cli():
    achado = shutil.which("arduino-cli")
    if achado:
        return achado
    local = os.environ.get("LOCALAPPDATA", "")
    for padrao in (os.path.join(local, "Programs", "Arduino IDE", "resources", "app", "lib", "backend", "resources", "arduino-cli.exe"),
                   os.path.join(os.environ.get("ProgramFiles", ""), "Arduino IDE", "resources", "app", "lib", "backend",
                                "resources", "arduino-cli.exe")):
        if os.path.isfile(padrao):
            return padrao
    return None


def achar_boot_app0():
    local = os.environ.get("LOCALAPPDATA", "")
    candidatos = sorted(glob.glob(os.path.join(local, "Arduino15", "packages", "esp32", "hardware", "esp32", "*",
                                               "tools", "partitions", "boot_app0.bin")))
    return candidatos[-1] if candidatos else None


def em_dia():
    """O build/ ja tem os 4 arquivos e a mesma versao do .ino?"""
    meta = firmware_coletor.ler_pasta(BUILD)
    return bool(meta and meta["usb"] and meta["versao"] == versao_do_ino())


def compilar(forcar=False, log=print):
    """Compila (se precisar). Devolve a meta do firmware em build/."""
    if not forcar and em_dia():
        log(f"Firmware {versao_do_ino()} já compilado em {BUILD}")
        return firmware_coletor.ler_pasta(BUILD)
    cli = achar_arduino_cli()
    if not cli:
        raise SystemExit("ERRO: arduino-cli não encontrado (instale o Arduino IDE ou ponha o arduino-cli no PATH)")
    if not os.path.isfile(os.path.join(SKETCH, "segredos.h")):
        raise SystemExit("ERRO: falta firmware/coletor_individual/segredos.h - rode: python ferramentas/gerar_segredos.py")
    boot_app0 = achar_boot_app0()
    if not boot_app0:
        raise SystemExit("ERRO: boot_app0.bin não encontrado (núcleo esp32 instalado no Arduino IDE?)")
    os.makedirs(BUILD, exist_ok=True)
    log(f"Compilando o firmware {versao_do_ino()} (alguns minutos na primeira vez)…")
    r = subprocess.run([cli, "compile", "--fqbn", FQBN, "--output-dir", BUILD, SKETCH], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit("ERRO na compilação:\n" + (r.stderr or r.stdout)[-3000:])
    shutil.copyfile(boot_app0, os.path.join(BUILD, firmware_coletor.ARQ_APP0))
    for sobra in glob.glob(os.path.join(BUILD, "*.elf")) + glob.glob(os.path.join(BUILD, "*.map")) +             glob.glob(os.path.join(BUILD, "*.merged.bin")):
        os.remove(sobra)  # grandes e inuteis para gravar (a gravacao usa os 4 arquivos separados)
    meta = firmware_coletor.ler_pasta(BUILD)
    if not meta or not meta["usb"]:
        raise SystemExit("ERRO: a compilação terminou, mas faltam arquivos em " + BUILD)
    log((r.stdout.strip().splitlines() or [""])[0])
    log(f"Pronto: firmware {meta['versao']} em {BUILD}")
    return meta


SKETCH_COLETIVO = os.path.join(RAIZ, "firmware", "coletor_coletivo")
INO_COLETIVO = os.path.join(SKETCH_COLETIVO, "coletor_coletivo.ino")


def versao_do_ino_coletivo():
    with open(INO_COLETIVO, encoding="utf-8") as arq:
        achou = re.search(r'FIRMWARE_VERSAO = "([^"]+)"', arq.read())
    return achou.group(1) if achou else None


def compilar_coletivo(forcar=False, log=print):
    """2.0.0-alfa.27: o firmware do Coletor Coletivo, embutido no .exe para o
    painel atualizar pelo Wi-Fi com um clique. Devolve a meta ou None."""
    if versao_do_ino_coletivo() != firmware_coletor.VERSAO_COLETIVO:
        raise SystemExit(f"ERRO: VERSAO_COLETIVO ({firmware_coletor.VERSAO_COLETIVO}) em ferramentas/firmware_coletor.py "
                         f"não é a do coletor_coletivo.ino ({versao_do_ino_coletivo()})")
    meta_atual = firmware_coletor.coletivo_embutido()
    if not forcar and meta_atual and meta_atual["usb"]:  # 2.1.0: com os 4 arquivos (USB)
        log(f"Firmware do Coletor Coletivo {firmware_coletor.VERSAO_COLETIVO} já compilado")
        return firmware_coletor.coletivo_embutido()
    cli = achar_arduino_cli()
    if not cli:
        raise SystemExit("ERRO: arduino-cli não encontrado (instale o Arduino IDE ou ponha o arduino-cli no PATH)")
    if not os.path.isfile(os.path.join(SKETCH_COLETIVO, "segredos.h")):
        raise SystemExit("ERRO: falta firmware/coletor_coletivo/segredos.h - rode: python ferramentas/gerar_segredos.py")
    log(f"Compilando o firmware do Coletor Coletivo {firmware_coletor.VERSAO_COLETIVO}…")
    r = subprocess.run([cli, "compile", "--fqbn", FQBN, "--export-binaries", SKETCH_COLETIVO], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit("ERRO na compilação do Coletor Coletivo:\n" + (r.stderr or r.stdout)[-3000:])
    meta = firmware_coletor.coletivo_embutido()
    if not meta:
        raise SystemExit("ERRO: a compilação do Coletor Coletivo terminou, mas o .bin não tem a versão esperada")
    log(f"Pronto: firmware do Coletor Coletivo {meta['versao']}")
    return meta


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    p.add_argument("--forcar", action="store_true", help="compila mesmo se a versão não mudou")
    p.add_argument("--coletivo", action="store_true", help="2.0.0-alfa.27: compila também o firmware do Coletor Coletivo")
    args = p.parse_args(argv)
    compilar(args.forcar)
    if args.coletivo:
        compilar_coletivo(args.forcar)


if __name__ == "__main__":
    main()
