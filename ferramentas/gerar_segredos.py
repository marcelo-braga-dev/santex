"""
Gera firmware/coletor_coletivo/segredos.h a partir do .env da
raiz do projeto - o .env e o lugar unico das senhas (fora do git).

O firmware do ESP32 e compilado pelo Arduino IDE e nao le o .env sozinho:
rode este script sempre que mudar uma senha no .env e grave o firmware
de novo.

Tambem gera app/segredos_app.json (fora do git, embutido no .exe) com a
API_CHAVE - a mesma chave que o firmware exige nas acoes que alteram o
ESP32 (/limpar, /hora, /acao). Sem API_CHAVE no .env, uma chave aleatoria
e criada e acrescentada ao .env automaticamente.

2.0: tambem cria a COLETOR_CHAVE_MESTRA (se faltar) e a poe so no
segredos_app.json - nunca no segredos.h (os coletores recebem uma chave
derivada, por aparelho).

Rede (2.0.0-alfa.8): nomes mDNS, IP da rede propria do ESP32 e servidores
de hora tambem vem do .env (CHAVES_REDE); o que faltar entra com o padrao.
Gera tambem firmware/coletor_individual/segredos.h (so o servidor padrao).

Depois de rodar: grave o firmware E gere o .exe de novo (os dois precisam
da mesma chave).

Uso (na raiz do projeto):
    python ferramentas/gerar_segredos.py
"""

import json
import os
import secrets
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQ_ENV = os.path.join(RAIZ, ".env")
ARQ_SAIDA = os.path.join(RAIZ, "firmware", "coletor_coletivo", "segredos.h")
ARQ_SAIDA_APP = os.path.join(RAIZ, "app", "segredos_app.json")
ARQ_SAIDA_COLETOR = os.path.join(RAIZ, "firmware", "coletor_individual", "segredos.h")

# chave do .env -> comentario no segredos.h
CHAVES = {
    "EMPRESA_SSID_PADRAO": "Rede da empresa (o ESP32 entra nela como mais um aparelho)",
    "EMPRESA_SENHA_PADRAO": "Senha da rede da empresa",
    "AP_SSID": "Rede propria criada pelo ESP32",
    "AP_SENHA": "Senha da rede propria e da pagina de configuracao (minimo 8 caracteres)",
    "API_CHAVE": "Chave exigida pelo ESP32 em /limpar, /hora e /acao (o app envia no cabecalho X-Chave)",
}

# Acesso remoto (firmware 3.0 / app 1.1.0) - opcionais: NUVEM_URL vazia =
# ESP32 e notebook nao enviam nada para a VPS.
CHAVES_NUVEM = {
    "NUVEM_URL": "Endereco da VPS (acesso de fora da rede), ex. https://painel.exemplo.com.br - vazio = desligado",
    "NUVEM_CHAVE": "Chave que o ESP32 e o notebook enviam para a VPS (cabecalho X-Chave-Nuvem)",
}

# Rede (2.0.0-alfa.8): nomes e enderecos que antes ficavam fixos no codigo.
# Se faltar no .env, entra com o valor padrao (e e acrescentado ao .env, que
# fica sendo o lugar unico para mudar).
CHAVES_REDE = {
    "PAINEL_NOME_REDE": ("painel", "Nome do painel na rede local (mDNS): http://<nome>.local - servidor padrao dos coletores"),
    "ESP32_NOME_REDE": ("horimetro", "Nome do Coletor Coletivo na rede local (mDNS): http://<nome>.local"),
    "ESP32_AP_IP": ("192.168.4.1", "IP do Coletor Coletivo na rede propria dele"),
    "NTP_SERVIDOR_1": ("a.st1.ntp.br", "Servidor de hora (NTP) principal do Coletor Coletivo"),
    "NTP_SERVIDOR_2": ("pool.ntp.org", "Servidor de hora (NTP) reserva do Coletor Coletivo"),
    # 2.0.0-alfa.27: o painel avisa a rede (UDP broadcast) onde esta; o Coletor
    # Individual escuta e acha o servidor sozinho quando o IP do computador muda
    "COLETOR_DESCOBERTA_PORTA": ("47808", "Porta UDP do aviso do painel para os Coletores Individuais (o painel avisa onde esta)"),
}
# fora da lista de textos do segredos.h do Coletor Coletivo: o nome do painel
# nao vai para ele e a porta do aviso vai como numero (#define)
CHAVES_REDE_SO_INDIVIDUAL = ("PAINEL_NOME_REDE", "COLETOR_DESCOBERTA_PORTA")


def ler_env(caminho):
    valores = {}
    with open(caminho, encoding="utf-8") as arquivo:
        for n, linha in enumerate(arquivo, 1):
            linha = linha.strip()
            if not linha or linha.startswith("#"):
                continue
            if "=" not in linha:
                sys.exit(f"ERRO: .env linha {n} sem '=': {linha}")
            chave, valor = linha.split("=", 1)
            valor = valor.strip()
            if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
                valor = valor[1:-1]  # aceita VALOR="com aspas"
            valores[chave.strip()] = valor
    return valores


def literal_c(texto):
    return '"' + texto.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main():
    if not os.path.isfile(ARQ_ENV):
        sys.exit("ERRO: .env nao encontrado na raiz do projeto - copie .env.exemplo para .env e preencha.")
    valores = ler_env(ARQ_ENV)
    if not valores.get("API_CHAVE"):
        valores["API_CHAVE"] = secrets.token_hex(12)
        with open(ARQ_ENV, "a", encoding="utf-8") as arquivo:
            arquivo.write("\n# Chave das acoes que alteram o ESP32 (limpar, acertar hora, reiniciar).\n"
                          "# Gerada automaticamente - o firmware e o .exe precisam da mesma.\n"
                          f"API_CHAVE={valores['API_CHAVE']}\n")
        print("API_CHAVE criada e acrescentada ao .env.")
    if not valores.get("NUVEM_CHAVE"):
        valores["NUVEM_CHAVE"] = secrets.token_hex(24)
        with open(ARQ_ENV, "a", encoding="utf-8") as arquivo:
            arquivo.write("\n# Chave do acesso remoto: ESP32 e notebook -> VPS. Gerada automaticamente;\n"
                          "# a VPS precisa da mesma (NUVEM_CHAVE em /etc/painel-nuvem.env).\n"
                          f"NUVEM_CHAVE={valores['NUVEM_CHAVE']}\n")
        print("NUVEM_CHAVE criada e acrescentada ao .env.")
    if not valores.get("COLETOR_CHAVE_MESTRA"):
        # 2.0 (fase 2): coletores de 1 por maquina. Cada aparelho tem a SUA
        # chave = HMAC(mestra, id do aparelho), gravada nele no
        # provisionamento; a mestra fica so aqui e no servidor local (nunca no
        # firmware, nunca na VPS). Perder um aparelho nao expoe os outros.
        valores["COLETOR_CHAVE_MESTRA"] = secrets.token_hex(32)
        with open(ARQ_ENV, "a", encoding="utf-8") as arquivo:
            arquivo.write("\n# 2.0: chave-mestra dos coletores (1 ESP32 por maquina). Gerada automaticamente.\n"
                          "# Fica so no servidor local: cada aparelho recebe uma chave derivada dela.\n"
                          "# TROCAR invalida a chave de TODOS os coletores ja provisionados.\n"
                          f"COLETOR_CHAVE_MESTRA={valores['COLETOR_CHAVE_MESTRA']}\n")
        print("COLETOR_CHAVE_MESTRA criada e acrescentada ao .env.")
    faltando_rede = [c for c in CHAVES_REDE if not valores.get(c)]
    if faltando_rede:
        with open(ARQ_ENV, "a", encoding="utf-8") as arquivo:
            arquivo.write("\n# Rede: nomes e enderecos usados pelo painel e pelos ESP32 (valores padrao;\n"
                          "# mude aqui e rode gerar_segredos.py de novo - depois grave o firmware e gere o .exe).\n")
            for chave in faltando_rede:
                valores[chave] = CHAVES_REDE[chave][0]
                arquivo.write(f"# {CHAVES_REDE[chave][1]}\n{chave}={valores[chave]}\n")
        print("Acrescentado ao .env (valores padrao de rede): " + ", ".join(faltando_rede))
    partes_ip = valores["ESP32_AP_IP"].split(".")
    if len(partes_ip) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in partes_ip):
        sys.exit("ERRO: ESP32_AP_IP invalido (use o formato 192.168.4.1).")
    porta_desc = valores["COLETOR_DESCOBERTA_PORTA"]
    if not porta_desc.isdigit() or not 1024 <= int(porta_desc) <= 65535:
        sys.exit("ERRO: COLETOR_DESCOBERTA_PORTA invalida (numero de 1024 a 65535).")
    url = valores.get("NUVEM_URL", "").strip().rstrip("/")
    if url and not url.startswith("https://"):
        sys.exit("ERRO: NUVEM_URL precisa comecar com https:// (o ESP32 so envia por HTTPS).")
    valores["NUVEM_URL"] = url
    faltando = [c for c in CHAVES if not valores.get(c)]
    if faltando:
        sys.exit("ERRO: faltam no .env: " + ", ".join(faltando))
    if len(valores["AP_SENHA"]) < 8:
        sys.exit("ERRO: AP_SENHA precisa ter pelo menos 8 caracteres (exigencia do Wi-Fi do ESP32).")

    linhas = [
        "// GERADO por ferramentas/gerar_segredos.py a partir do .env - NAO EDITE",
        "// (altere o .env e rode o script de novo). Fora do git (.gitignore).",
        "",
    ]
    comentarios_rede = {chave: comentario for chave, (_, comentario) in CHAVES_REDE.items()
                        if chave not in CHAVES_REDE_SO_INDIVIDUAL}
    for chave, comentario in {**CHAVES, **CHAVES_NUVEM, **comentarios_rede}.items():
        linhas += [f"// {comentario}", f"const char *{chave} = {literal_c(valores[chave])};", ""]
    # 2.0.0-alfa.27 (firmware 3.3.0): o Coletor Coletivo avisa a rede onde esta e ouve o aviso do painel
    linhas += [f"// {CHAVES_REDE['COLETOR_DESCOBERTA_PORTA'][1]}",
               f"#define DESCOBERTA_PORTA {int(valores['COLETOR_DESCOBERTA_PORTA'])}", ""]
    with open(ARQ_SAIDA, "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write("\n".join(linhas))
    # Coletor Individual: nao leva senha nem chave (recebe tudo no
    # provisionamento) - so o servidor padrao, usado antes de ser preparado.
    with open(ARQ_SAIDA_COLETOR, "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write("\n".join([
            "// GERADO por ferramentas/gerar_segredos.py a partir do .env - NAO EDITE",
            "// (altere o .env e rode o script de novo). Fora do git (.gitignore).",
            "",
            "// Servidor padrao (PAINEL_NOME_REDE do .env) - o painel grava o certo ao preparar o coletor",
            f"const char *SERVIDOR_PADRAO = {literal_c('http://' + valores['PAINEL_NOME_REDE'] + '.local')};",
            "",
            "// Porta UDP do aviso do painel (COLETOR_DESCOBERTA_PORTA do .env) - acha o servidor sozinho",
            f"#define DESCOBERTA_PORTA {int(valores['COLETOR_DESCOBERTA_PORTA'])}",
            "",
            "// 4.0.0-alfa.10 (caminho duplo): VPS para o envio direto (NUVEM_URL do .env; vazia = so o servidor local).",
            "// Sem chave da VPS: o coletor se identifica pela chave do aparelho, que a VPS recebe do computador da fabrica.",
            "#define SEGREDOS_NUVEM 1",
            f"const char *NUVEM_URL = {literal_c(valores['NUVEM_URL'])};",
            ""]))
    with open(ARQ_SAIDA_APP, "w", encoding="utf-8") as arquivo:
        # ap_senha (1.7.4): o notebook atualiza o firmware do ESP32 pelo painel
        # sem pedir a senha do equipamento (POST /atualizar exige X-Senha)
        json.dump({"api_chave": valores["API_CHAVE"], "nuvem_url": valores["NUVEM_URL"],
                   "nuvem_chave": valores["NUVEM_CHAVE"], "ap_senha": valores["AP_SENHA"],
                   "coletor_chave_mestra": valores["COLETOR_CHAVE_MESTRA"],
                   "rede": {"painel_nome_rede": valores["PAINEL_NOME_REDE"],
                            "esp32_nome_rede": valores["ESP32_NOME_REDE"],
                            "esp32_ap_ip": valores["ESP32_AP_IP"],
                            "coletor_descoberta_porta": valores["COLETOR_DESCOBERTA_PORTA"]}}, arquivo)
    print(f"OK: {os.path.relpath(ARQ_SAIDA, RAIZ)}, {os.path.relpath(ARQ_SAIDA_COLETOR, RAIZ)} e "
          f"{os.path.relpath(ARQ_SAIDA_APP, RAIZ)} atualizados a partir do .env.")
    print("Grave o firmware E gere o .exe de novo (gerar/gerar.bat) - os dois usam as mesmas chaves.")
    print(f"Acesso remoto: {'ligado -> ' + valores['NUVEM_URL'] if valores['NUVEM_URL'] else 'desligado (NUVEM_URL vazia)'}")


if __name__ == "__main__":
    main()
