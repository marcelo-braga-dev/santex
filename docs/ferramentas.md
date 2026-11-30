# Ferramentas (pasta `ferramentas/`)

Módulos e scripts Python e PowerShell: banco, leitura do ESP32 (Wi-Fi ou
Serial), servidor do painel, sincronização com a VPS e — na 2.0 — setores,
coletores de 1 por máquina, simulador e teste de volume.

## `banco_dados.py`

Banco de dados SQLite persistente (`dados/painel.db`) — **nunca é apagado
ou reescrito do zero** entre execuções, ao contrário do antigo
`banco_de_dados.csv` (que o `monitor_serial.py` recriava vazio toda vez que
era iniciado). Guarda, isolado por setor:

- **ciclos** — cada ciclo real gravado pela leitura serial (só cresce, via
  `INSERT`, nunca `TRUNCATE`);
- **maquinas** — nome e produção/min de cada máquina (antes só existia no
  `localStorage` do navegador);
- **config_setor** — outras configurações por setor (meta de rendimento).
- **turnos**, **config_extra**, **estado_ao_vivo**, **config_rev**,
  **alteracoes**, **segredos** — turnos, configurações do painel (JSON),
  estado atual das máquinas, revisões da sincronização com a VPS, auditoria
  e estados internos (nunca expostos pela API).

**2.0 (só tabelas e índices novos — nada existente muda):**

- **setores** — cadastro de setores (o slug, gravado em todas as outras
  tabelas, nunca muda). As Enfestadeiras entram sozinhas na primeira
  abertura.
- **resumo_dia** — ciclos e tempo ligado por setor, máquina e dia, mantido
  na mesma transação de cada ciclo gravado. É dado derivado:
  `recalcular_resumo()` refaz só ele (em SQL, segundos mesmo com milhões de
  ciclos). Ao abrir, o banco confere se o resumo conta os mesmos ciclos da
  tabela e recalcula se não (ex.: alguém voltou para a 1.7.x, que não mantém
  o resumo).
- **dispositivos** e **dispositivo_atribuicoes** — coletores ESP32
  (situação, setor, máquina, saúde) e o histórico de qual aparelho esteve
  em qual máquina.
- Índices `ciclos(setor, gravado_em)` (consultas por período — o
  `gravado_em` é a hora real do fim do ciclo) e
  `dispositivo_atribuicoes(dispositivo, ate)`.
- `csv_e_ultimo_id(setor, desde, ate, maquinas, apos)` monta o CSV do
  painel e diz o maior id coberto (atualização incremental); `resumo(setor,
  de, ate, agrupar)` soma o `resumo_dia`.

Usa `PRAGMA journal_mode=WAL` (mais resistente a fechamento abrupto do
programa) e é seguro de acessar de múltiplos processos/threads ao mesmo
tempo — é exatamente assim que `controle_leitura_server.py` e
`app/servidor.py` (thread, dentro do aplicativo desktop) o usam.

Se encontrar um `banco_de_dados.csv` antigo (do formato pré-SQLite) na
mesma pasta, importa os ciclos dele automaticamente na primeira execução e
renomeia o arquivo para `.migrado`, pra não reimportar de novo.

## `monitor_serial.py`

Lê a porta Serial em tempo real e grava cada ciclo real no banco de dados
(`banco_dados.py`), nunca apagando o que já foi gravado antes.

```
python monitor_serial.py [PORTA]
```

- Se a porta não for informada, tenta detectar automaticamente a placa
  conectada via USB — reconhece descrições contendo `arduino`, `ch340`,
  `usb-serial`, `cp210`, `silicon labs` ou `esp32`.
- Ignora linhas de log (começam com `#`) e a linha de cabeçalho vinda do
  firmware — só grava linhas de dado real (6 campos, `maquina`/`ciclo`
  numéricos).
- Cada linha grava é um **novo registro** no banco — reiniciar o script
  (ou o aplicativo desktop) nunca apaga os ciclos já gravados.
- Qualquer linha com `duracao_s` não-numérica é logada como aviso e
  ignorada, sem derrubar a leitura.
- O log de cada linha lida é protegido contra `UnicodeEncodeError` (bytes
  de lixo do boot da placa, que o console do Windows às vezes não consegue
  imprimir) — um erro de log nunca derruba a gravação do ciclo.
- Requer `pip install pyserial`.

Pare com `Ctrl+C`.

A leitura em si vive na função `monitorar(porta, banco, setor,
parar_evento, log)`, separada de `main()` (que só cuida da linha de
comando) — isso permite que o aplicativo desktop (`app/servidor.py`, ver
`docs/aplicativo-desktop.md`) importe e rode a mesma lógica numa thread, em
vez de um processo `monitor_serial.py` separado (que não existiria dentro
de um `.exe` empacotado).

## `monitor_wifi.py`

Busca pela rede os ciclos que o ESP32 guardou na flash e grava no banco.
É o substituto do `monitor_serial.py` quando o ESP32 fica só na fonte, sem
cabo USB.

```
python monitor_wifi.py [ENDERECO ...]
```

- Procura o ESP32 sozinho, nos dois tipos de rede. A cada consulta tenta,
  em ordem: o último endereço que funcionou, os informados (linha de
  comando ou `dados/conexao.json`), o IP que o ESP32 informou ter na rede
  da empresa (aprendido automaticamente e guardado em
  `dados/esp32_ip_empresa.txt`), `192.168.4.1` (rede própria do ESP32) e
  `horimetro.local`. Na prática, basta `dados/conexao.json` com:
  ```json
  {"modo": "wifi"}
  ```
  Se quiser fixar um endereço: `{"modo": "wifi", "endereco": "192.168.15.50"}`
  (também aceita lista).
- A cada 5 s consulta `GET /info`. Se houver ciclos novos, baixa todos (em
  páginas de 200), grava com `INSERT OR IGNORE` (dispositivo + id do ESP32
  formam a chave única, então buscar de novo nunca duplica nada) e **só
  depois** zera o armazenamento do ESP32 (`POST /limpar`).
  `LIMPAR_APOS_EXTRAIR = False` desliga essa limpeza.
- Acerta o RTC do ESP32 com a hora do PC se a diferença passar de 3 s.
- Atualiza o estado ao vivo (`estado_ao_vivo`) com o que vem em `/info`.
- Sem resposta do ESP32 (fora da rede, desligado), só avisa uma vez e
  continua tentando. Nunca derruba a leitura.

Com `conexao.json` em modo `wifi`, tanto o `controle_leitura_server.py`
quanto o aplicativo desktop usam este monitor no lugar da Serial. Sem o
arquivo (ou com `"modo": "serial"`), tudo continua pela USB como antes.

## `controle_leitura_server.py`

O **mesmo servidor do aplicativo desktop** (`app/servidor.py`), só que sem
a janela — para desenvolvimento ou para um PC que só serve o painel. Não há
mais uma cópia separada do código: API, leitura (thread), backup e regra de
somente leitura são exatamente os do app. Dados em `dados/painel.db`.

```
python controle_leitura_server.py
```

Não rode junto com o app (os dois usam a porta 80). Endpoints principais:

| Rota | Método | Retorno |
|---|---|---|
| `/status` | GET | `{"rodando", "modo", "versao", "podeEditar", "pinConfigurado"}` |
| `/dados?setor=<id>` | GET | ciclos do setor em CSV. Envia `ETag`; com `If-None-Match` igual responde **304** sem corpo. Comprimido com gzip quando aceito. 2.0: `desde=AAAA-MM-DD` (só os ciclos que terminaram desse dia em diante), cabeçalho `X-Ultimo-Id` (maior id entregue) e `apos=<id>` (só os ciclos depois dele — atualização incremental) |
| `/sincronizacao` | GET | situação da leitura Wi-Fi + `backup` (último backup / erro) |
| `/ao-vivo?setor=<id>` | GET | estado atual (ligada/desligada) de cada máquina |
| `/config?setor=<id>` | GET | máquinas, meta, turnos e configurações extras |
| `/setores` | GET | 2.0: cadastro de setores, o padrão, e por setor quantas máquinas tem e se tem dados |
| `/api/v2/ciclos?setor=&de=&ate=&maquinas=&formato=csv\|json` | GET | 2.0: ciclos que terminaram no período (até 400 dias) |
| `/api/v2/resumo?setor=&de=&ate=&agrupar=dia\|maquina\|dia_maquina` | GET | 2.0: totais do `resumo_dia` (até ~10 anos; por turno ainda não) |
| `/dispositivos` | GET | 2.0: coletores (com "sem sinal" calculado) e os **alertas** de comunicação |
| `/config`, `/setores`, `/dispositivos`, `/iniciar`, `/parar`, `/conexao`, `/esp/acao` | POST | alterações — aceitas só **deste PC** ou com o cabeçalho `X-Pin` correto (`dados/seguranca.json`); senão `403 {"erro": "somente_leitura"}`. Na VPS: senha de edição (e `/dispositivos` nunca) |
| `/api/v2/coletor` | POST | 2.0: recebimento dos coletores (assinatura por aparelho, sem PIN); só no servidor local — na VPS, 404. Ver `receptor_push.py` abaixo |

Setor desconhecido em `?setor=` → 404; sem setor → o primeiro ativo do
cadastro.

O servidor atende várias requisições ao mesmo tempo (`ThreadingHTTPServer`)
e manda o painel com `Cache-Control: no-cache` (atualizou o app, todos os
aparelhos pegam a versão nova).

## `nuvem.py` (acesso remoto)

`nuvem.py` reúne o acesso remoto: na VPS (`PAINEL_MODO=nuvem`) recebe os
envios do ESP32 (`POST /api/nuvem/enviar`) e a configuração do notebook
(`POST /api/nuvem/config`), ambos com a `NUVEM_CHAVE`, e confere o login das
pessoas pela **senha única** (definida no notebook, em ⚙ Configurações →
Acesso remoto; só o hash é guardado e enviado); no notebook,
`EnviadorConfig` manda a configuração e o hash da senha para a VPS quando
mudam. Ver
[nuvem-vps.md](nuvem-vps.md).

2.0: a configuração sincroniza **por setor** (chaves `costura/turnos`,
`costura/maquina:3`…; as Enfestadeiras continuam sem prefixo, no formato
da 1.x) mais o item global `setores` (o cadastro). Histórico e estado ao
vivo vão setor por setor. A VPS 2.0 e o notebook 1.7.5 convivem (e o
contrário), testado com o código da tag.

## `setores.py` (2.0)

Regras do cadastro de setores: criar (o slug sai do nome e nunca muda),
editar (nome, ordem, tipo de coleta, ativo), apagar (só setor sem ciclos,
máquinas nem aparelhos), sempre um setor ativo, limite de 50. Também
`aplicar_lista` — o cadastro recebido da VPS (um setor com dados nunca
some; se o lado que recebeu mantém um setor que faltava na lista, a lista
dele volta e os dois lados convergem).

## `dispositivos.py` (2.0)

Cadastro dos coletores ESP32: um aparelho **novo** aparece no primeiro
contato autenticado; **adotar** o liga a uma máquina de um setor (uma
máquina = um aparelho ativo); **trocar** (o reserva assume a máquina do
queimado), **liberar**, **bloquear**, **renomear**. O ESP32 multi das
Enfestadeiras se registra sozinho, já ativo, reconhecido pela série (a
parte do MAC no id já mudou entre versões do firmware). `alertas()`
calcula: repetidor fora, sem sinal, sinal fraco, memória do coletor
enchendo, relógio inválido, reinícios demais, aparelho novo.
Comandos para o Coletor Individual (`identificar`, `reiniciar`): ficam na
memória e vão na resposta do próximo envio do aparelho (expiram em 2 min).

## `receptor_push.py` (2.0)

O `POST /api/v2/coletor` dos coletores de 1 por máquina (protocolo em
`docs/plano-2.0.md`, seção 8). Chave **por aparelho** =
`HMAC-SHA256(COLETOR_CHAVE_MESTRA, id)` (texto hex); cada pedido leva
`X-Ts` e `X-Assinatura` = HMAC(chave do aparelho, `X-Ts` + "." + corpo).
`X-Ts` fora de ±120 s → 401 com a hora do servidor (o aparelho se acerta).
Não adotado → nada gravado (`ack_ate: 0`); adotado → grava com o setor e a
máquina do cadastro e confirma (`ack_ate`) depois de gravar. Reenvio não
duplica. A mestra vem do `app/segredos_app.json` (ou da variável de
ambiente `COLETOR_CHAVE_MESTRA`, usada nos testes); sem ela, 503.

## `provisionar_coletor.py` (2.0)

Prepara um **Coletor Individual** (firmware 4.0 já gravado) pela USB, a
115200: grava a rede Wi-Fi dedicada, o endereço do servidor local, a
**chave própria do aparelho** (`HMAC(COLETOR_CHAVE_MESTRA, id)` — a mestra
nunca vai para ele e a chave nunca aparece na tela), a senha da rede de
socorro (`AP_SENHA`) e a hora; confere o `STATUS`, reinicia o aparelho e
imprime a etiqueta `CI-xxxxxx`. Registro em
`distribuir/coletores_provisionados.csv` (sem chave nem senha).

```
python ferramentas/provisionar_coletor.py --listar           # portas USB
python ferramentas/provisionar_coletor.py --porta COM5 --ssid PRODUCAO-COLETORES
```

A rede pode ficar no `.env` (`COLETOR_WIFI_SSID`, `COLETOR_WIFI_SENHA`,
`COLETOR_SERVIDOR`, padrão `http://10.20.0.1`); sem senha, ela é perguntada.
Depois: instalar na máquina e **adotar** em Configurações → Máquinas →
Coletores.

## `simulador_coletores.py` (2.0)

N coletores virtuais com o protocolo real contra o servidor num banco
**temporário** (sem leitura do ESP32 nem envio à VPS), com queda de metade
da rede, reinícios e um relógio errado; no fim confere que nenhum ciclo se
perdeu nem duplicou e mostra os tempos de resposta.

```
python ferramentas/simulador_coletores.py                         # 50 aparelhos, 5 min
python ferramentas/simulador_coletores.py --aparelhos 200 --minutos 30
```

## `teste_volume.py` (2.0)

1 ano sintético de 50 máquinas (~1,8 milhão de ciclos) num banco
**temporário**: tempos de carga, cálculo do `resumo_dia`, gravação ciclo a
ciclo e de cada consulta (resumo, CSV por período, só os novos, histórico
inteiro). Resultados em `docs/progresso-2.0.md`.

```
python ferramentas/teste_volume.py                    # ~5 min
python ferramentas/teste_volume.py --maquinas 10 --dias 30
```

## `gerar_segredos.py`

Lê o `.env` (fora do git) e gera `firmware/.../segredos.h` e
`app/segredos_app.json` (também fora do git). Cria sozinho, se faltarem,
a `API_CHAVE`, a `NUVEM_CHAVE` e (2.0) a `COLETOR_CHAVE_MESTRA` — esta vai
**só** para o `segredos_app.json` (nunca para o firmware nem para a VPS).
Nunca imprime os valores.

## `backup_banco.py`

Backup diário do `painel.db` pela API de backup do SQLite (seguro com o app
gravando). Usado pelo app — ver
[aplicativo-desktop.md](aplicativo-desktop.md#backup-automático-do-banco).

## `instalar_inicio_automatico.ps1`

Cria (ou remove, com `-Remover`) o atalho do `.exe` na pasta "Inicializar"
do Windows, para o painel abrir sozinho com o notebook.

## `controlar_porta_serial.ps1`

Atalho para parar a leitura antes de regravar o firmware (a porta COM só
pode estar aberta por um programa de cada vez) e retomar depois.

```powershell
.\controlar_porta_serial.ps1 parar       # libera a porta antes do upload
.\controlar_porta_serial.ps1 iniciar     # retoma a leitura depois do upload
.\controlar_porta_serial.ps1 reiniciar   # para e inicia de novo
.\controlar_porta_serial.ps1 status      # mostra se esta rodando
```

Primeiro pede ao app/servidor aberto neste PC para pausar/retomar a leitura
(`POST http://localhost/parar` e `/iniciar`). Se nenhum estiver aberto, age
sobre um `monitor_serial.py` avulso (encerra o processo / inicia oculto,
com saída em `monitor_serial.log`).

Se o PowerShell bloquear a execução por política de segurança:

```powershell
powershell -ExecutionPolicy Bypass -File .\controlar_porta_serial.ps1 parar
```

## `gerar_dados_historico.py`

Gera um CSV de histórico sintético, grande e realista, para testar o
painel (filtros de período, comparativos, exportação) sem precisar de
semanas de operação real.

```
python gerar_dados_historico.py
```

Gera `dados/exemplo_historico_completo.csv` cobrindo **~400 dias** (pouco
mais de um ano — o suficiente pros filtros Dia/Semana/Mês/Ano), com data e
hora reais (formato `maquina,ciclo,data,hora_inicio,hora_fim,duracao_min,obs`
— o formato que o firmware vai produzir quando o RTC entrar em produção,
diferente do formato atual baseado em `millis()`).

Quatro perfis de uso bem diferentes, de propósito, para o comparativo
entre máquinas ficar interessante:

| Máquina | Perfil |
|---|---|
| 1 | Roda quase todo dia útil, ciclos longos (30–120 min) — alto rendimento |
| 2 | Só dia útil comum, ciclos médios (15–90 min) |
| 3 | Só 3 dias por semana, ciclos longos (20–150 min) — baixo rendimento |
| 4 | Roda todo santo dia, ciclos curtos e rápidos (5–40 min), mais anomalias `CICLO_CURTO` |

A semente aleatória é fixa (`random.seed(42)`), então rodar de novo sempre
gera os mesmos dados — útil para comparar antes/depois de uma mudança no
painel.
