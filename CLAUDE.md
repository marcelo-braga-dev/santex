# Controle de Produção — Horímetro (instruções para o Claude Code)

Responda sempre em **português do Brasil**.

## Se você está na VPS (Linux, servidor do acesso remoto)

**Siga `vps/CLAUDE_VPS.md`** — ele tem o deploy (atualização por
`git pull`), as verificações e as regras de segurança da VPS de produção
(`https://santex.rexar.com.br`). Leia-o inteiro antes de qualquer comando.
(Até a 1.1.0 essa pasta se chamava `deploy/`.) O resto deste arquivo é sobre
o desenvolvimento no notebook (Windows).

## O projeto

| Parte | Onde | O que faz |
|---|---|---|
| Firmware 3.5.0 (ESP32) — **Coletor Coletivo** (CC) | `firmware/coletor_coletivo/` | Lê 4 relés, guarda ciclos na flash, responde ao notebook na rede local e envia para a VPS por HTTPS; avisa a rede onde está e se recupera sozinho quando o repetidor religa; gravado e preparado pelo painel pela USB (`STATUS`/`WIFI`), como o Individual (desde a 3.4.0); rede reserva (3.5.0) |
| Firmware 4.1.0 (ESP32) — **Coletor Individual** (CI) (entrada no GPIO 4; acha o painel sozinho se o IP mudar; envia ao notebook **e** direto à VPS) | `firmware/coletor_individual/` + `ferramentas/provisionar_coletor.py` | Um ESP32 por máquina: lê 1 relé e envia por push assinado (`/api/v2/coletor`) ao servidor local e também direto à VPS (caminho duplo, `docs/plano-comunicacao-redundante.md`); o firmware vai dentro do `.exe` (`ferramentas/compilar_firmware.py` → `build/`, fora do git) e o painel grava a placa pela USB, prepara e adota (Coletores → Gravar e cadastrar → "+ Gravar coletor pela USB"; `docs/coletores-dia-a-dia.md`); atualizado pelo Wi-Fi em ondas |
| App da fábrica (Windows) — **produção 2.2.1** (tag `v2.2.1`) | `app/` + `ferramentas/` + `painel/` | Servidor + painel web (abas Visão geral, Desempenho e Relatórios — Excel/PDF; página **Coletores** com tudo dos coletores); lê o ESP32; banco SQLite; backup diário; **mestre** (edita sem senha); sincroniza configuração (duas mãos, 15 s) e histórico com a VPS |
| Servidor da VPS | o mesmo código, `PAINEL_MODO=nuvem`; instalação em `vps/` | Recebe do ESP32 e do notebook; painel com senha de visualização ou de edição; auditoria |
| Programa remoto | `remoto/painel_remoto.py` + `remoto/icone.ico` | "Painel de Produção.exe": janela que só abre a VPS (sem chave); cópia publicada em `vps/app-remoto/` e baixada pelo painel da VPS |
| Geradores | `gerar/` → saída em `distribuir/` (fora do git) | `gerar.bat`: `.exe` da fábrica, `.exe` remoto, pacote da VPS |

Documentação: `README.md`, `docs/` (`nuvem-vps.md` = acesso remoto e edição remota), `CHANGELOG.md`.

## Versões e lançamentos

**Produção = 2.2.1** (tag `v2.2.1`; firmwares das tags `fw-individual-v4.1.0` e
`fw-coletivo-v3.5.0`, de 11/12/2026; 2.2.1 = Rede reserva sem mexer na principal): **rede reserva** dos coletores (só em
falha real da principal, volta sozinho) e tudo da 2.1.0 (os dois firmwares
com as mesmas funções no painel, janelas próprias, sigla CI/CC). A 2.1.0
(`v2.1.0`) não chegou a ser implantada; a anterior em uso é a `v2.0.0`.
- **`docs/versionamento.md`**: numeração (SemVer), tags, a lista de
  conferência de cada lançamento e a correção urgente (ramo a partir da
  tag).
- **`docs/lancamento-2.2.0.md`** (e os da 2.1.0 e 2.0.0): o que mudou, o roteiro de implantação
  (VPS → notebook → coletores em ondas, com canário) e as validações que
  seguem em produção.
- **Trabalho novo** sobe para a próxima versão (2.0.1 correção, 2.1.0
  função nova), com o número subido logo na primeira entrega. Pré-versões
  (`-alfa.N`) podem ir para a VPS e o notebook só com o OK do usuário.
- O histórico da construção da 2.0 está em `docs/progresso-2.0.md` e
  `docs/plano-2.0.md` (o que ficou para depois está no fim do progresso).
  Ao fim de cada sessão, registre lá o que foi feito.
- **Próxima: 2.3.0** (`docs/plano-dois-firmwares.md`, etapas 2 e 3) — vários
  Coletores Coletivos lidos ao mesmo tempo, canal → máquina, ondas para os
  Coletivos e avisos de "caminho único".

## Regras do projeto

- **Commits direto na `main`**, sem branches (exceção: correção urgente
  de uma versão em produção, `docs/versionamento.md` §5); versões por tag
  anotada — **tag publicada nunca se move nem se recria** (`v1.0.0`,
  `v1.7.5`, `v2.0.0`, `v2.1.0`, `v2.2.0`, `v2.2.1`...). Commit e push só quando o
  usuário pedir.
- **O repositório no GitHub é PÚBLICO.** Nunca versione `.env`, `segredos.h`,
  `app/segredos_app.json`, `app/build_info.json`, bancos (`*.db`), `backup/`,
  `distribuir/`, `gerar/_trabalho/` nem `dados/`. Antes de um push, confira
  que nenhum valor do `.env` aparece nos arquivos.
- O `PainelProducaoSantex-<versão>.exe` leva a chave da fábrica: nunca o distribua
  para fora — fora usa-se o `PainelSantexRemoto.exe`.
- **O banco de produção nunca é apagado nem reescrito**
  (`%APPDATA%\PainelProducaoSantex\dados\painel.db` no notebook,
  `/var/lib/painel-nuvem` na VPS). Teste em cópias (API de backup do SQLite,
  original aberto com `?mode=ro`). Nos testes, nunca inicie a leitura Wi-Fi
  do ESP32 real (ela baixa e limpa ciclos do controlador) — por isso o
  `.exe` da fábrica não é aberto em testes.
- Mudanças no banco só aditivas (coluna, índice, tabela nova).
- Senhas e chaves nunca aparecem em respostas, logs ou comandos com `echo`.
- **Valores de rede e endereços ficam no `.env`, nunca fixos no código**: URL
  da VPS (`NUVEM_URL`), nomes das redes Wi-Fi, nomes mDNS
  (`PAINEL_NOME_REDE`, `ESP32_NOME_REDE`), IP da rede própria do ESP32
  (`ESP32_AP_IP`), servidores de hora (`NTP_SERVIDOR_1/2`). Chave nova: põe
  no `.env.exemplo` e no `ferramentas/gerar_segredos.py` (que gera o
  `segredos.h` dos firmwares e o `app/segredos_app.json`; o app lê a rede
  por `monitor_wifi.rede_app()`). O `vps/Caddyfile` tem `DOMINIO_DA_VPS`,
  preenchido pelo `gerar/pacote_vps.ps1`.
- **Ver o painel da VPS (Claude Code)**: `python ferramentas/acesso_vps.py /status`
  (ou `/dados?setor=enfestadeiras`, `/config`; `--edicao` para a senha de
  edição; `--saida arquivo` para gravar). Usa a senha de acesso remoto
  guardada no notebook (banco aberto só para leitura), só faz GET e nunca
  imprime a senha. Senha não guardada: o usuário guarda no painel do notebook
  (Configurações → Acesso remoto → Senhas guardadas neste computador).

## Testes e build

```
python -m unittest discover -s testes -v      # 285 testes, pasta temporária
python ferramentas/simulador_coletores.py     # 2.0: 50 coletores virtuais, banco temporário (--aparelhos, --minutos)
python ferramentas/teste_volume.py            # 2.0: 1 ano de 50 máquinas em banco temporário (~5 min)
python ferramentas/gerar_segredos.py          # .env -> segredos.h (Coletivo e Individual) + app/segredos_app.json
python ferramentas/compilar_firmware.py --coletivo  # firmwares do Coletor Individual (build/) e do Coletivo (embutidos no .exe)
gerar\gerar.bat                               # menu: .exe da fábrica / .exe remoto / pacote VPS -> distribuir\
python gerar/exe_fabrica.py                   # (ou cada um direto)
python gerar/exe_remoto.py
.\gerar\pacote_vps.ps1
```

Firmware: Arduino IDE ou `arduino-cli compile --fqbn esp32:esp32:esp32` (núcleo 3.3.x).
