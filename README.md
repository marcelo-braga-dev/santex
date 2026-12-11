# Controle de Produção — Horímetro Multi-Setor

Monitoramento de horímetro (tempo ligado/parado, rendimento e produção) de
máquinas a partir de um ESP32 lendo os contatos secos dos relés de
sinalização de cada uma. O ESP32 guarda os ciclos na própria flash (com
data/hora do RTC) e o **aplicativo desktop** busca tudo pelo Wi-Fi, grava
num banco SQLite e mostra o **painel de produção** — no próprio notebook e
em qualquer computador/celular da rede (`http://painel.local`).

**Em produção: versão 2.2.0** (tag `v2.2.0`, 11/12/2026):
- **vários setores**, cadastrados pelo painel;
- **Coletor Coletivo** (firmware CC 3.5.0): um ESP32 lendo até 4 máquinas;
- **Coletores Individuais** (firmware CI 4.1.0): um ESP32 por máquina, que
  envia ao servidor local e direto à VPS;
- **rede reserva**: cada coletor pode ter uma segunda rede Wi-Fi, usada só
  se a principal cair (volta sozinho quando ela voltar);
- os dois firmwares gravados, instalados, substituídos e atualizados pelo
  painel (página Coletores).

O que mudou e o roteiro de implantação estão em
[`docs/lancamento-2.2.0.md`](docs/lancamento-2.2.0.md) (e os da 2.1.0 e 2.0.0); a numeração, as tags
e a lista de conferência de cada lançamento, em
[`docs/versionamento.md`](docs/versionamento.md). Versão anterior: 1.7.5
(tag `v1.7.5`).

## Estrutura do projeto

```
controle_producao_horimetro/
├── README.md · CHANGELOG.md · CLAUDE.md
├── .env.exemplo                     # Modelo das senhas/chave (copiar para .env - fora do git)
│
├── firmware/                        # ESP32 (Arduino IDE)
│   ├── coletor_coletivo/            #   Coletor Coletivo (3.3.0): .ino + certificados.h (raiz da VPS, público)
│   └── coletor_individual/          #   Coletor Individual (4.0): um ESP32 por máquina
├── app/                             # Aplicativo da FÁBRICA (código): janela, servidor embutido
├── ferramentas/                     # Banco, sincronização com a VPS, leitura Wi-Fi/USB, setores,
│                                    #   coletores (2.0), simulador e teste de volume
├── painel/                          # Painel web (index.html + assets + js/) - o mesmo na fábrica e na VPS
├── remoto/                          # Programa REMOTO (código): janela que só abre a VPS
│
├── vps/                             # Tudo da VPS: instalar.sh, systemd, Caddyfile, CLAUDE_VPS.md
│   └── app-remoto/                  #   programa remoto oferecido para download no painel da VPS
├── gerar/                           # Geradores: gerar.bat (menu), exe_fabrica.py, exe_remoto.py, pacote_vps.ps1
├── distribuir/                      # SAÍDA dos geradores (fora do git):
│   ├── PainelProducaoSantex-<versão>.exe     #   computador da fábrica (leva a chave: NÃO distribuir)
│   ├── Painel de Produção.exe       #   computadores de fora (sem chave; também baixável no painel da VPS)
│   ├── painel-nuvem-<versão>.tar.gz #   pacote da VPS (alternativa ao git pull)
│   └── antigos/                     #   versões anteriores
│
├── docs/                            # Documentação completa (ver abaixo)
├── testes/                          # python -m unittest discover -s testes -v
├── dados/                           # Banco em desenvolvimento (fora do git)
└── backup/                          # Backups automáticos diários do banco (fora do git e do .exe)
```

No `.exe`, os dados ficam em `%APPDATA%\PainelProducaoSantex\dados\`
(`painel.db`, `conexao.json`...) — trocar o `.exe` nunca apaga nada. Os
**backups automáticos** (um por dia) ficam em `backup\` na raiz do projeto,
fora do git e do `.exe`.

## Documentação completa

| Documento | Conteúdo |
|---|---|
| [`docs/plano-2.0.md`](docs/plano-2.0.md) | **Versão 2.0**: arquitetura (rede dedicada, mini-PC, coletores de 1 por máquina), protocolo, banco, fases, riscos e decisões |
| [`docs/progresso-2.0.md`](docs/progresso-2.0.md) | **Andamento da 2.0**: o que está pronto, medições, o que falta e onde parou |
| [`docs/nuvem-vps.md`](docs/nuvem-vps.md) | **Acesso remoto** pela VPS (https://santex.rexar.com.br): instalação, senhas de visualização e de **edição remota**, programa remoto, firmware 3.0 |
| [`docs/aplicativo-desktop.md`](docs/aplicativo-desktop.md) | Gerar e instalar o `.exe`, acesso pela rede, **somente leitura/PIN**, **backup automático**, **produção permanente**, como atualizar |
| [`docs/firmware.md`](docs/firmware.md) | Pinagem, lógica, flash/NVS, RTC, Wi-Fi e API, **chave da API**, recomendações de hardware |
| [`docs/painel.md`](docs/painel.md) | Todas as seções e funcionalidades do painel (2.0: seletor e cadastro de setores) |
| [`docs/ferramentas.md`](docs/ferramentas.md) | Cada módulo e script de `ferramentas/` e as rotas do servidor (2.0: setores, coletores, consultas por período) |
| [`docs/instalacao.md`](docs/instalacao.md) | Arduino IDE + núcleo ESP32, driver USB, Python — do zero |
| [`docs/solucao-de-problemas.md`](docs/solucao-de-problemas.md) | Problemas reais já enfrentados, com causa e correção |

## Colocar em produção (resumo)

1. **Senhas**: copie `.env.exemplo` para `.env` e preencha. Rode
   `python ferramentas/gerar_segredos.py` (cria a `API_CHAVE`, a
   `NUVEM_CHAVE` e — 2.0 — a `COLETOR_CHAVE_MESTRA` se faltarem).
2. **Firmware**: abra o `.ino` na Arduino IDE (placa **ESP32 Dev Module**) e
   grave. Detalhes em [`docs/firmware.md`](docs/firmware.md).
3. **Aplicativo**: duplo clique em `gerar\gerar.bat` → copie
   `distribuir\PainelProducaoSantex-<versão>.exe` para o notebook do painel. Firmware
   e `.exe` precisam vir do **mesmo `.env`** (mesma `API_CHAVE`). Para quem
   está fora da empresa: o **Painel de Produção.exe** (sem chave), que eles
   mesmos baixam pelo painel da VPS, e as senhas definidas em
   ⚙ Configurações → Acesso remoto.
4. **Notebook do painel**: firewall só em rede Privada/Domínio, abrir com o
   Windows (`ferramentas/instalar_inicio_automatico.ps1`), sem suspensão na
   tomada, hora automática do Windows ligada, e de preferência uma cópia
   extra do backup no OneDrive/rede — tudo em
   [`docs/aplicativo-desktop.md`](docs/aplicativo-desktop.md#deixar-em-produção-permanente).

## Desenvolvimento

```
cd app
pip install -r requirements.txt
python main.py                      # app com janela, lendo painel/ e ferramentas/ do código-fonte
python ../ferramentas/controle_leitura_server.py   # ou: só o servidor, painel em http://localhost
python -m unittest discover -s ../testes -v        # 96 testes (pasta temporária, nunca o banco real)
python ../ferramentas/teste_volume.py              # 2.0: 1 ano de 50 máquinas em banco temporário
python ../ferramentas/simulador_coletores.py       # 2.0: 50 coletores virtuais em banco temporário
```

Os testes nunca abrem o banco de produção nem leem o ESP32 de verdade. Dois
deles extraem o código da tag `v1.7.5` (com `git archive`, para a pasta
temporária) e conferem a convivência da 2.0 com a 1.7.5 nos dois sentidos.

Em desenvolvimento os dados ficam em `dados/painel.db` do projeto. Dados de
exemplo: menu **⚙ Configurações → Dados de exemplo**, ou
`python ferramentas/gerar_dados_historico.py`.

Antes de regravar o firmware pela USB com o app aberto lendo a porta:
`ferramentas\controlar_porta_serial.ps1 parar` (e `iniciar` depois).

## Requisitos

- Arduino IDE com o núcleo ESP32 (3.3.x).
- Python 3 com `app/requirements.txt` (só para gerar o `.exe` ou desenvolver;
  quem usa o `.exe` não precisa de Python).
- No PC que usa o `.exe`: Windows 10/11 com WebView2 (já vem instalado).
