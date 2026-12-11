# Progresso da versão 2.0

> Diário de execução do [plano da 2.0](plano-2.0.md). Atualize ao fim de
> cada sessão: o que ficou pronto, o que falta e onde parou.
> **A 2.0 foi lançada: versão de produção 2.0.0 em 11/12/2026** (tags
> `v2.0.0`, `fw-individual-v4.0.0`, `fw-coletivo-v3.3.0`). Este diário fica
> como histórico da construção. O que mudou e o roteiro de implantação estão
> em `docs/lancamento-2.0.0.md` (§5 = o que ficou para acompanhar em
> produção e para a 2.1); as regras de versão, em `docs/versionamento.md`.
> As seções abaixo descrevem a época do desenvolvimento: avisos como "não
> instale a `main`" ou "produção = 1.7.5" não valem mais.

## Deploy de teste da `2.0.0-alfa.2` (pedido pelo usuário em 30/11/2026)

Feito no notebook em 30/11:
- 96 testes OK.
- `gerar_segredos.py` rodou: a `COLETOR_CHAVE_MESTRA` foi criada no `.env`
  (só acrescentada; as outras chaves continuam iguais) e entrou no
  `app/segredos_app.json`. O `segredos.h` do firmware foi regravado com os
  mesmos valores de antes (a mestra não vai para ele).
- `.exe` gerado: `distribuir/PainelProducaoSantex-2.0.0-alfa.2.exe`.
  Conferido por dentro (sem abrir): leva `setores.py`, `dispositivos.py`,
  `receptor_push.py`, `painel/js/setores.js`, `unicodedata.pyd` e as chaves
  (`coletor_chave_mestra` inclusive). **Não foi aberto** (regra: o `.exe`
  da fábrica não roda em testes) — a primeira abertura é a instalação.
- Commit + push da `main` (com a documentação pendente).

Falta (nessa ordem):
1. **VPS** — no Claude Code da VPS: "faça o deploy de teste da 2.0 alfa"
   (bloco "2.0 alfa" do `vps/CLAUDE_VPS.md`: cópia do banco, `git pull`,
   `sudo bash vps/instalar.sh`, verificações; `ping` →
   `versaoCompleta: 2.0.0-alfa.2`). O notebook 1.7.5 continua funcionando
   com ela.
2. **Notebook** — fechar o app 1.7.5, abrir o
   `PainelProducaoSantex-2.0.0-alfa.2.exe` (mesma pasta de dados; o banco
   ganha as tabelas novas sozinho). Conferir: rodapé `v2.0.0-alfa.2`,
   Enfestadeiras com os mesmos números, seletor de setor, leitura do ESP32
   e sincronização com a VPS. Voltar = abrir de novo o `-1.7.5.exe`.
3. Criar um setor de teste e conferir que ele aparece na VPS.

**Observação de 30/11**: o ESP32 das Enfestadeiras estava **sem
comunicação desde 27/11 ~16:00** (sem resposta no IP fixo, rede própria
`HORIMETRO_SANTEX` sumida, VPS sem envio direto) — desligado/travado, não
é problema de software. Sem ele, o passo 2 confere só a abertura e os dados
antigos; a leitura volta quando o aparelho for religado.

## ⚠ Antes de tudo

- **A `main` tem código da 2.0 em andamento.** A versão em produção é a
  **`v1.7.5`** (tag). Enquanto a 2.0 não for liberada:
  - **não faça deploy da `main` na VPS** (`sudo bash vps/instalar.sh` a
    partir da `main` instalaria a 2.0 pela metade);
  - **não gere o `.exe` da fábrica a partir da `main`**;
  - uma correção urgente na 1.7.x sai da tag:
    `git checkout -b correcao-1.7 v1.7.5` → corrige → tag `v1.7.6` → deploy
    a partir dessa tag. Depois, leve a correção para a `main`.
- O `APP_VERSAO` da `main` é **`"2.0.0-alfa.30"`** (o que cada alfa trouxe
  está no `CHANGELOG.md`). Deploy de teste feito em 03/12/2026 (alfa.9, VPS e notebook). Novos deploys: só com o OK do usuário, VPS primeiro
  (`vps/CLAUDE_VPS.md`). Cada entrega nova sobe o número da alfa.
- As regras do `CLAUDE.md` continuam valendo: banco de produção nunca
  apagado, testes só em pasta temporária, nunca ler o ESP32 real.

## Situação das fases

| Fase | Situação |
|---|---|
| 0. Rede e hardware | Decisões tomadas (plano §2 e §5); instalação e prova de alcance **pendentes** (com o usuário) |
| **1. Fundação multi-setor** | **Pronta** e em teste: deploy de teste da alfa.9 feito em 03/12 (VPS e notebook) |
| 2. Protocolo e servidor (push dos ESP32) | **Quase pronta**: 2.1, 2.2, 2.3, 2.5 (simulador: 50 aparelhos sem perda) e 2.6 (alertas, com média de RSSI de 10 min e "rede fora" desde a alfa.12) feitas; 2.4 (fila) adiada com base nas medições; falta a rodada de 24 h do simulador |
| 3. Firmware 4.0 | **Em andamento**: Coletor Individual `4.0.0-alfa.9` (entrada no GPIO 4; acha o painel sozinho se o IP mudar; rede própria aberta pelo painel e página de diagnóstico; troca de rede pelo painel com volta automática; preparado pelo painel; OTA pelo Wi-Fi com volta automática para a versão anterior e adiamento com a máquina ligada; atualização em ondas no servidor). Falta bancada longa (5 ESP32 por 7 dias, inclusive uma OTA de verdade que falhe e volte) e o perfil `multi` |
| 4. Painel 50 máquinas | **Quase pronta** (alfa.11/12): situação clara nos cartões, filtros, ordem pelo pior rendimento, grupos por linha/célula, visão Fábrica, TV paginado, relatório "Histórico rápido". Falta: Desempenho e os relatórios por turno ainda calculam no navegador a partir dos ciclos (períodos longos de 50 máquinas pesam) — levar o cálculo por turno para o servidor |
| 5. Piloto | Não iniciada |
| 6. Implantação | Não iniciada |

## Fase 1 — etapas

### ✅ 1.1 Cadastro de setores no banco e no servidor
- Tabela `setores` (`setor` = slug, `nome`, `tipo_coleta` multi/unitario,
  `ordem`, `ativo`, `criado_em`) em `ferramentas/banco_dados.py`. Na
  primeira abertura, o setor `enfestadeiras` (Enfestadeiras, multi) entra
  sozinho (`_semear_setores`, `SETOR_INICIAL`). Nada existente muda.
- Regras em **`ferramentas/setores.py`**: `criar`, `editar`, `apagar`,
  `resolver`, `setor_padrao`, `gerar_slug`, `aplicar_lista` (sync).
  - o slug é gerado do nome e nunca muda;
  - não há nomes repetidos;
  - setor com ciclos ou máquinas só pode ser desativado;
  - sempre fica ao menos um setor ativo.
- Rotas em `app/servidor.py`:
  - `GET /setores` → `{setores, padrao, tiposColeta}`;
  - `POST /setores` `{acao: criar|editar|apagar, ...}`, com a permissão de
    edição de sempre (na VPS: senha de edição + origem);
  - `/dados`, `/ao-vivo` e `/config` aceitam `?setor=` (ou `setor` no corpo
    do `POST /config`). Setor desconhecido → 404. Sem setor → o primeiro
    ativo;
  - o cache do CSV do `/dados` é por setor, e o ETag leva o setor.

### ✅ 1.2 Sincronização com a VPS por setor
Arquivo: `ferramentas/nuvem.py`.
- **Chaves de configuração com setor**: o setor legado (`SETOR_LEGADO` =
  `enfestadeiras`) fica **sem prefixo** (`maquina:1`, `turnos` — formato da
  1.x, a VPS 1.7.5 continua entendendo). Os outros setores levam o slug:
  `costura/maquina:1`, `costura/turnos`, `costura/extras:motivos`…
  Funções: `separar_chave`, `chave_do_setor`, `chave_item_valida`.
- **Itens globais sem prefixo**: `extras:visual`, `extras:logo`, senhas,
  `edicao_remota` e **`setores`** (o cadastro inteiro, aplicado por
  `setores.aplicar_lista`; o item vai primeiro em cada troca —
  `_ordem_sync`).
- `itens_atuais(banco)` percorre **todos os setores do cadastro**.
  `alterar_setores()` registra revisão e auditoria do item `setores`.
- **Histórico**: `EnviadorConfig.enviar_historico` envia setor por setor
  (`_enviar_historico_setor`), com cursor próprio por setor no segredo
  `cursor_historico_nuvem` (`{"url", "ate" (legado), "setores": {slug: id}}`).
  A conferência de totais também é por setor.
- **Ao vivo**: `enviar_ao_vivo` manda cada setor com leitura recente. Nos
  setores que não são o legado, o notebook é a única fonte da VPS (laço
  rápido de 5 s; a VPS não compara com o envio direto do ESP32).
- A VPS recusa (400) histórico com slug de setor inválido.
- Ordem de implantação: **VPS primeiro**. Com a VPS 1.7.5, os itens dos
  setores novos ficam pendentes no notebook (sem perda), e as Enfestadeiras
  seguem normais.

### ✅ Revisão da fase 1 (26/11/2026, depois do pull)
Análise do que veio nas etapas 1.1 e 1.2. O que foi encontrado e o que foi
feito:

| # | Ponto | Situação |
|---|---|---|
| 1 | O painel pedia `/dados` sem setor: com outro setor em primeiro (ou as Enfestadeiras desativadas), mostraria o histórico errado | **Resolvido na 1.3** (`/dados?setor=` nos dois pontos) |
| 2 | Cadastro de setores sincroniza como lista inteira (a revisão mais nova vale): dois setores criados ao mesmo tempo, um em cada lado, na mesma janela de 15 s → o setor **sem dados** do lado perdedor some | **Limitação conhecida, aceita** (raro; o cadastro muda pouco). O setor com dados nunca some (ver 3). Se incomodar: trocar a lista por um item por setor (`setor:<slug>`), com exclusão explícita |
| 3 | Quem recebia a lista e mantinha um setor com dados fora dela ficava diferente do outro lado, sem aviso | **Resolvido**: o lado que manteve devolve a lista (notebook: `_setores_divergem` deixa o item pendente; a VPS dá revisão nova e o notebook junta na confirmação). Testes `test_setor_com_dados_mantido_*` |
| 4 | Apagar um setor deixa as revisões antigas das chaves dele em `config_rev` | **Aceito** (não causa erro; um setor recriado com o mesmo slug continua sobre elas). Itens de um setor que ainda não chegou ao cadastro do outro lado podem ficar gravados "sem dono" até a lista chegar; a convergência de 3 resolve quando o setor tem dados |
| 5 | Todo GET consultava o cadastro (até arquivos e `/status`) | **Resolvido**: só `/dados`, `/ao-vivo` e `/config` |
| 6 | Convivência notebook 2.0 × VPS 1.7.5 só descrita, sem teste | **Resolvido**: `TesteCompatibilidadeVps175` sobe a VPS do código da tag `v1.7.5` (extraído com `git archive` para a pasta temporária) |
| 7 | Cache do CSV por setor guarda o histórico inteiro de cada setor na memória | **Fica para a 1.4** (consultas por período + `resumo_dia`) |
| 8 | **Os geradores não levavam `setores.py`** (nem `unicodedata` no `.exe`): o `.exe` e a VPS gerados da `main` não abririam | **Resolvido** em `gerar/exe_fabrica.py` e `gerar/pacote_vps.ps1` (também `painel/js/`). `TesteGeradoresLevamOsModulos` confere a cada execução |

### ✅ 1.3 Painel: seletor de setor e cadastro
- **`index.html`** (mudanças pequenas, sem reescrever):
  - `SETORES` vem do servidor (`definirSetores`); até chegar (ou sem
    servidor), vale o setor legado com as 4 máquinas.
  - Máquinas do setor = as cadastradas no `/config` do setor (o legado
    sempre tem as 4). `sincronizarConfigComServidor` percebe quando a lista
    muda e refaz a tela (`selecionarSetor(id, maquinas)`).
  - `selecionarSetor` tira os cartões do setor anterior, zera o estado ao
    vivo e busca dados e ao vivo na hora. `/dados`, `/ao-vivo` e `/config`
    descartam respostas atrasadas do setor anterior.
  - `/dados?setor=` (atualização automática e backup; o nome do backup leva
    o setor, menos o das Enfestadeiras).
  - Cores: com mais de 6 máquinas a paleta se repete (a visão para 50
    máquinas é da fase 4).
  - Gravações em `/setores` contam como "deste painel" (sem o aviso de
    alteração feita por outro).
  - `window.PainelNucleo`: o que os módulos de `painel/js/` podem usar.
- **`painel/js/setores.js`** (novo):
  - seletor no cabeçalho (só os ativos). Setor inicial: `?setor=` no
    endereço (abre até desativado), senão o último escolhido no aparelho
    (`painel_setor`), senão o padrão do servidor; a troca atualiza os dois;
  - cartão **Configurações → Produção → Setores**: criar (nome, coleta,
    quantas máquinas), renomear, ↑/↓, desativar (com confirmação)/reativar,
    apagar (só sem dados, com confirmação) e "+ Máquina" (setores novos). Sem
    permissão: só a lista e a explicação.
- Servidor: `GET /setores` (e a resposta do POST) informa `maquinas` e
  `temDados` por setor.
- Conferido no navegador (Edge headless controlado por script, servidor com
  banco temporário e sem leitura do ESP32): troca de setor, cartões e dados
  certos, endereço e escolha lembrados, todas as ações do cartão, nome
  repetido recusado, sem erro no console.
- **Ainda não dá para remover uma máquina** de um setor (o servidor não tem
  essa operação). Fica para a fase 2/4 (dispositivos e máquinas `ativa`).

### ✅ 1.4 Histórico por período + resumo diário
- **`resumo_dia`** (`banco_dados.py`): ciclos e segundos ligada por setor,
  máquina e dia. Mantido na **mesma transação** de cada ciclo gravado
  (`gravar_ciclo`, `gravar_ciclo_remoto`, inclusive quando um ciclo sem hora
  ganha a hora real: tira a versão antiga e soma a nova). Mesmas regras do
  CSV: fora os simulados e os baixados sem relógio. Ciclo que passa da
  meia-noite divide o tempo entre os dias e conta no dia do fim
  (`partes_por_dia`). `recalcular_resumo` refaz tudo em SQL (só os que passam
  da meia-noite vão para o Python). Banco da 1.x: calculado na primeira
  abertura (`_garantir_resumo`, marca `resumo_dia_versao` em `segredos`).
- **Índice `ciclos(setor, gravado_em)`**, e não `(setor, maquina,
  inicio_ms)` como estava no plano: `inicio_ms` é texto e muitas vezes não
  tem hora real (plano §10 corrigido). O índice único `(dispositivo,
  origem_id)` já existia.
- **Rotas** (`servidor.py`, na VPS também, atrás do login):
  - `GET /api/v2/ciclos?setor=&de=&ate=&maquinas=&formato=csv|json`: CSV no
    formato do `/dados`, pelo fim do ciclo; até 400 dias por pedido;
  - `GET /api/v2/resumo?setor=&de=&ate=&agrupar=dia|maquina|dia_maquina&maquinas=`:
    até ~10 anos. **Por turno ainda não**: as regras de turno (pausas,
    calendário, turno que passa da meia-noite, horário por dia) estão só no
    painel; levar para o servidor é trabalho da fase 4;
  - `/dados?desde=AAAA-MM-DD` (ETag própria, cache por setor + janela).
- **Versão dos ciclos sem `COUNT(*)`** (maior id + somas do resumo).
- **Painel, setores novos** (`index.html`): janela de dados
  (`janelaDesde`, 14 dias + 2 de folga). `garantirJanela` amplia e rebaixa
  quando algo pede um período mais antigo; o gancho fica em
  `aplicarFiltroPeriodo` (cobre barra de período, `comPeriodo`, séries do
  Desempenho e histórico de paradas). Relatórios esperam a janela (período
  e o anterior) antes de gerar; períodos "sem produção" pedem desde o
  início deles (até ~13 meses). Respostas de uma janela antiga são
  descartadas. **As Enfestadeiras continuam com o histórico inteiro**
  (`janelaDesde = null`), sem mudança de comportamento.
- Conferido no navegador: Enfestadeiras pedem `/dados?setor=enfestadeiras`;
  Costura abre com `desde=` de 14 dias e, na visão de mês e no mês anterior,
  a janela cresceu sozinha com os números certos.
- **Teste de volume** (`ferramentas/teste_volume.py`, 1.825.000 ciclos =
  50 máquinas × 365 dias × 100; duas rodadas, a 2ª com o PC mais carregado):

  | Medição | Tempo |
  |---|---|
  | Calcular o `resumo_dia` do ano inteiro (uma vez) | 19–39 s (antes, em Python: 162 s) |
  | Gravar um ciclo (com o resumo junto) | 1,4–2,5 ms |
  | Resumo do ano por dia / por máquina | 0,02–0,16 s |
  | CSV de 1 dia (`/api/v2/ciclos`) | 0,07–0,4 s (179 KB) |
  | CSV da janela de 16 dias (`/dados?desde=`) | ~5 s (2,9 MB) |
  | CSV da janela de 35 dias | 2,2–7 s (6,2 MB) |
  | Versão dos ciclos (ETag) | 0,01–0,02 s (antes: 1,7 s) |
  | CSV do histórico inteiro (`/dados` antigo) | 18–60 s (64 MB) — inviável |
  | Tamanho do banco | 334 MB |

- **Conclusões para as próximas fases** (não bloqueiam o alfa, mas sim o
  piloto com 50 máquinas):
  1. **Atualização incremental**: com 50 máquinas chega ciclo a cada poucos
     segundos, e cada ciclo novo muda a versão e obriga a remontar (segundos
     de CPU) e rebaixar (MB) a janela inteira, em cada aparelho. Fazer
     `/dados?desde=&apos_id=` (só os ciclos novos) e o painel acrescentar
     sem reprocessar tudo. **Fase 2** (junto com o recebimento por push).
  2. **Séries e períodos longos pelo resumo**: a série do Desempenho busca
     6 meses (visão mês) ou 4 anos (visão ano) de ciclos brutos. Na fase 4,
     calcular essas séries e os relatórios longos com `/api/v2/resumo`.
  3. O backup do painel (CSV) de um setor grande baixa o histórico inteiro:
     na fase 4, trocar por exportação por período.

### ✅ 1.5 Fechamento da fase 1 (falta só o deploy, com o OK do usuário)
- `APP_VERSAO = "2.0.0-alfa.1"`; CHANGELOG; `vps/CLAUDE_VPS.md` com o bloco
  do deploy de teste (cópia do banco antes, VPS primeiro, verificações, como
  voltar); `docs/nuvem-vps.md` (seção 2.0) e `docs/painel.md` (setores,
  cadastro, janela de dados, limites).
- **Versão com sufixo**: o `ping` passou a responder `"versao": "2.0.0"` (só
  números) + `"versaoCompleta"`, porque o notebook 1.7.x lê a versão com
  `int()` e acharia que a VPS `2.0.0-alfa.1` é antiga (deixaria de
  reenviar a hora dos ciclos `SEM_HORA`). O notebook 2.0 aceita sufixo. O
  gerador do `.exe` aceita sufixo no nome.
- **Convivência testada nos dois sentidos**, com o código da tag `v1.7.5`
  extraído para a pasta temporária e rodando em processo separado:
  `TesteCompatibilidadeVps175` (notebook 2.0 × VPS 1.7.5) e
  `TesteCompatibilidadeNotebook175` (VPS 2.0 × notebook 1.7.5 — o caso
  real do deploy "VPS primeiro" — e a **volta para a 1.7.5** abrindo um
  banco que já passou pela 2.0).
- O teste da volta mostrou um problema e ele foi corrigido: ciclos gravados
  pela 1.7.5 depois de uma volta não entravam no `resumo_dia` quando a 2.0
  subia de novo. Agora, ao abrir, o banco confere a contagem
  (`_resumo_confere`) e recalcula se não bater. Custo: uma contagem ao
  abrir (≈1–2 s com 1,8 milhão de ciclos; hoje, instantânea).
- **Deploy de teste: em andamento em 30/11 com a `2.0.0-alfa.2`** (ver
  o topo). Ordem: (1) cópia do banco da VPS, (2) VPS
  com a `main`, verificações do `vps/CLAUDE_VPS.md`, (3) gerar o `.exe`
  `PainelProducaoSantex-2.0.0-alfa.1.exe` e instalar no notebook,
  (4) conferir as Enfestadeiras idênticas e criar um setor de teste.

## Fase 2 — etapas

### ✅ 2.1 Atualização incremental do `/dados` (versão `2.0.0-alfa.2`)
- `banco.csv_e_ultimo_id(setor, desde, apos)`: CSV + maior id coberto. Com
  `apos`, só `id > apos` pelo índice `(setor, id)`; o `desde` é aplicado
  depois, para o id avançar também sobre um ciclo antigo que chegou
  atrasado (fora da janela). `csv_do_setor` continua igual (usa o novo).
- `/dados` manda `X-Ultimo-Id` (também no 304) e aceita `apos=`; com `apos`
  não há cache nem ETag (a consulta é instantânea). `X-Ultimo-Id` entra no
  `Access-Control-Expose-Headers`.
- Painel (`autoAtualizarDados`): depois de uma carga completa, pede
  `&apos=<último id>` e acrescenta as linhas novas ao texto que já tem
  (`loadFromText` do texto acumulado — o reprocessamento no navegador
  continua; trocar por um acréscimo de verdade é da fase 4). Carga completa
  a cada 10 min (`CARGA_COMPLETA_MS`), na troca de setor e quando a janela
  cresce. Servidor sem o cabeçalho: só cargas completas.
- **Limite conhecido**: um ciclo que já existe e muda (o caso 1.7.1: ganha
  a hora real) não é "novo" — aparece na próxima carga completa (até
  10 min). Acontece quase só na VPS, quando o notebook completa a hora.
- Teste: `test_dados_incrementais_somam_o_mesmo_que_a_carga_completa`
  (carga completa + incrementais == carga completa nova, com e sem
  `desde`, inclusive com ciclo atrasado). No navegador, com um ciclo novo a
  cada 4 s: os pedidos passam a `apos=6557`, `6558`, `6559`…
- Volume (1,8 milhão de ciclos): só os novos em **0,001 s** (50 ciclos,
  1,9 KB), contra ~1 s e 2,9 MB da janela de 16 dias.

### ✅ 2.2 Cadastro de dispositivos (versão `2.0.0-alfa.2`)
- Tabelas `dispositivos` e `dispositivo_atribuicoes` (plano §10; mais
  `criado_em` e o índice `idx_atribuicoes_disp`). Métodos de banco em
  `banco_dados.py` (`obter/listar/salvar_dispositivo`,
  `dispositivo_da_maquina`, `abrir/fechar_atribuicao`, `atribuicoes`).
- Regras em **`ferramentas/dispositivos.py`**:
  - ids: unitário `esp-<MAC 12 hex>`; multi (firmware 3.x)
    `<MAC 12 hex>-<série 8 hex>`. Outro formato = ignorado;
  - `registrar_contato` (cria "novo" no 1º contato — **só chamar depois
    de conferir a assinatura**, na 2.3; até 200 novos de uma vez);
  - `adotar` (unitário novo/reserva → máquina livre de um setor), `trocar`
    (o reserva assume a máquina do antigo), `liberar`, `bloquear` (libera a
    máquina), `desbloquear`, `renomear`; `executar` para a rota;
  - `registrar_multi`: o ESP32 das Enfestadeiras entra **ativo** no setor
    dele (era assim antes da 2.0), reconhecido pela **série** — o mesmo
    controlador já apareceu com 3 MACs diferentes. Nunca levanta exceção.
- Ganchos no caminho de produção (protegidos por `registrar_multi_seguro`,
  em `monitor_wifi.py`, que engole até erro de importação): leitura pelo
  Wi-Fi no notebook (`_baixar_ciclos`) e envio direto do ESP32 à VPS
  (`nuvem.receber_do_esp`).
- Rotas: `GET /dispositivos` (lista + `semSinal`, sem contato há mais de
  30 s; na VPS também, atrás do login) e `POST /dispositivos`
  `{acao, ...}` (só no computador da fábrica: na VPS, 403). Adotar numa
  máquina que o setor ainda não tem cadastra a máquina via
  `nuvem.aplicar_config` (com o apelido do aparelho como nome) — entra na
  auditoria e sincroniza com a VPS.
- `setor_tem_dados` conta aparelhos e atribuições: setor que já teve
  aparelho só pode ser desativado.
- Ainda **sem tela no painel** (Configurações → Sistema → Dispositivos é da
  fase 4) e o cadastro **não sobe para a VPS** (plano §11: só leitura,
  depois). `config_rev` do aparelho fica para a 2.3 (configuração enviada
  na resposta do coletor).
- `testes/test_dispositivos.py` (10 testes).

### ✅ 2.3 `/api/v2/coletor` (versão `2.0.0-alfa.2`)
- **Chave-mestra** `COLETOR_CHAVE_MESTRA`: o `gerar_segredos.py` cria uma
  aleatória no `.env` quando falta (como já fazia com `API_CHAVE` e
  `NUVEM_CHAVE`) e a põe **só** no `app/segredos_app.json` (nunca no
  `segredos.h` do firmware, nunca na VPS). `.env.exemplo` documenta. O
  `.env` real **ainda não foi tocado**: a chave é criada na próxima vez que
  o `gerar_segredos.py` rodar (antes de gerar o `.exe`). Sem a mestra, a
  rota responde 503 ("coletores desligados").
- **`ferramentas/receptor_push.py`**:
  - `chave_do_aparelho(mestra, id)` = HMAC-SHA256 em hex — é essa string
    (texto hex) que o provisionamento grava no aparelho e que o firmware usa
    como chave do HMAC;
  - `autenticar`: corpo ≤ 64 KB, `v: 2`, id válido, `X-Assinatura` =
    HMAC(chave do aparelho, `X-Ts` + "." + corpo) comparada em tempo
    constante; `X-Ts` fora de ±120 s → 401 `"relogio"` **com a hora do
    servidor** (um aparelho com o RTC errado consegue se acertar e tentar de
    novo; a hora não é segredo);
  - `processar`: registra o contato; bloqueado → 403; não adotado →
    `adotado: false, ack_ate: 0` (nada gravado); adotado → cada ciclo
    gravado com **setor e máquina do cadastro** (o canal só vale no perfil
    multi), `gravado_em` = fim do ciclo (com `SEM_HORA`: sem hora real, fica
    fora do resumo), estado ao vivo, e `ack_ate` = maior id do lote ou o
    maior já guardado (batimento sem ciclos também libera a flash). Ciclo
    inválido é confirmado assim mesmo (nunca ficaria válido e travaria a
    flash). No máximo 200 ciclos por pedido. Vírgula no `obs` vira `;` (CSV).
- Rota no `servidor.py`, **antes** do login/PIN (a assinatura é a
  autenticação); na VPS → 404. Assinatura errada conta por IP
  (`limite_coletor`, 10 em 10 min → 429). Resposta só depois do COMMIT de
  cada ciclo.
- **Não feito (de propósito)**: conferência do `seq` contra reenvio dentro
  dos 120 s (um reenvio só repete dados idempotentes); comandos
  (`identificar`, `reiniciar`, `ota`) — `comando` vai sempre `null` até a
  fase 3; `config.rev` vai o do cadastro (0).
- `testes/test_coletor.py` (9 testes) + a VPS recusando a rota (404).

### ✅ 2.5 Simulador de coletores (feito antes da 2.4, para medir primeiro)
- **`ferramentas/simulador_coletores.py`**: N ESP32 virtuais com o
  protocolo real contra o servidor num banco **temporário** (sem `main()`:
  sem leitura do ESP32 nem envio à VPS). Cada um liga/desliga a máquina,
  guarda os ciclos numa "flash" e só apaga até o `ack_ate`, batimento a cada
  `--intervalo` s, envio na mudança (atraso 0–2 s), espera dobrando na
  falha. Caos: reinícios (reenvio imediato), **metade cai junta** (repetidor
  fora) entre 40 % e 60 % do tempo, aparelho nº 1 com o **relógio 10 min
  errado** (o servidor recusa e devolve a hora). No fim confere cada ciclo
  no banco (`banco.ciclos_por_origem`). Mais de 50 aparelhos: um setor a
  cada 50 (limite de 64 máquinas por setor).
- Resultados (3 min, com a queda e o relógio errado):

  | Aparelhos | Pedidos/s | Ciclos | Perdidos / duplicados | Resposta mediana / p95 / máx |
  |---|---|---|---|---|
  | **50** (o previsto) | 7,2 | 544 | **0 / 0** | 5,6 / 34 / 537 ms |
  | 200 (4×) | 28,3 | 2.163 | **0 / 0** | 11 / 613 / 2.065 ms |

  (Com 200, parte da demora é o próprio simulador: 200 threads Python no
  mesmo processo do servidor.)
- Versão curta na suíte (`test_simulador_curto_sem_perda_nem_duplicacao`:
  6 aparelhos, 12 s, com a queda e o relógio errado).
- **Falta**: a rodada de 24 h do critério da fase 2 (`--minutos 1440`),
  de preferência no mini-PC.

### ⏸ 2.4 Fila com gravador único — adiada (com base na 2.5)
Com 50 aparelhos a gravação direta responde em 34 ms (p95) sem perder nada,
então a fila não é necessária agora. O que mais escreve no disco é o
**estado ao vivo** (um UPSERT por batimento). Gravar só na mudança não
serve: o painel calcula "sem sinal" pelo `atualizado_em`
(`obter_estado_ao_vivo`). O certo é manter o estado ao vivo em memória e
juntá-lo na leitura (plano §9.3). Fazer quando: o piloto mostrar demora,
ou antes de passar de ~100 aparelhos.

### ✅ 2.6 Alertas de comunicação
- `dispositivos.alertas(banco)` (plano §9.4), devolvido em
  `GET /dispositivos` → `"alertas"`: `[{tipo, nivel, dispositivo?, setor?,
  maquina?, texto}]`. Só aparelhos **ativos** contam para comunicação.
  - `repetidor` (crítico): todos os ativos de um mesmo AP (`bssid`, 2 ou
    mais) sem sinal juntos → **um** alerta, no lugar dos "sem sinal" deles;
  - `sem_sinal`: sem contato há mais de 30 s;
  - `sinal_fraco`: último RSSI < −75 dBm (o plano pede a **média de 10
    min**: falta guardar histórico de saúde);
  - `flash`: `flash_uso_pct` > 50 %;
  - `relogio`: `hora_valida: false` (o receptor passou a guardar esse campo
    na saúde);
  - `reinicios`: `resets_1h` > 3 — **o firmware 4.0 precisa mandar esse
    campo** na saúde (anotar no protocolo da fase 3);
  - `novo`: aparelhos esperando adoção.
- Ainda **sem tela** (fase 4: cartão cinza "sem sinal", lista de
  Dispositivos) e sem aviso no rodapé do painel.
- Teste `test_alertas_de_comunicacao`.

### Fase 2 — o que falta
- **Rodada de 24 h** do simulador (critério da fase 2), de preferência no
  mini-PC: `python ferramentas/simulador_coletores.py --minutos 1440`.
- 2.4 (estado ao vivo em memória), se o piloto pedir.
- ~~Média de RSSI de 10 min~~ (feita na alfa.12, só na memória do app).
- Depois: **fase 3 (firmware 4.0)** — o protocolo do servidor já está
  pronto e testado pelo simulador.

## Pontos de atenção para quem continuar
- `SETOR_PADRAO` (`ferramentas/monitor_serial.py`) ainda existe e é usado
  em: recebimento do ESP32 multi na VPS (`/api/nuvem/enviar`), leitura serial
  e Wi-Fi do notebook, logo da empresa (global, tanto faz) e
  `EnviadorConfig` (setor legado). Está certo: o ESP32 multi pertence às
  Enfestadeiras. Na fase 2, o setor do ESP32 multi passa a vir do cadastro
  de dispositivos.
- `apagar_setor` apaga a configuração (turnos, extras, metas, ao vivo) do
  setor **vazio** apagado. Ciclos e máquinas nunca são apagados.
- Os testes `test_backend` que usavam um setor fictício `"s"` em itens
  sincronizados passaram a usar `enfestadeiras`: na 2.0, só setores do
  cadastro entram na sincronização.
- **Arquivo novo em `ferramentas/` ou `painel/`** precisa entrar nos dois
  geradores (`gerar/exe_fabrica.py` e `gerar/pacote_vps.ps1`). O
  `vps/instalar.sh` copia as pastas inteiras. O teste dos geradores pega
  módulo esquecido que o servidor importa.
- Ao abrir um setor novo pela primeira vez, o painel grava nele os turnos e
  os extras padrão (comportamento de sempre do painel). Isso não conta como
  "dados": o setor continua podendo ser apagado.

- O `resumo_dia` é **dado derivado**: `recalcular_resumo` apaga e refaz só
  ele (os ciclos nunca mudam). Mudou a regra do resumo → suba
  `VERSAO_RESUMO` (`banco_dados.py`) e ele se recalcula sozinho na próxima
  abertura (com 1,8 milhão de ciclos leva ~20 s, uma vez).
- A "versão dos ciclos" (ETag do `/dados`) usa o maior id do setor e as
  somas do `resumo_dia`. Apagar ciclos direto no SQLite (só em teste) não
  muda a versão: em produção nunca se apaga ciclo.

## Como testar
```
python -m unittest discover -s testes -v     # 96 testes (45 da 1.7.5 + 51 da 2.0), pasta temporária
python ferramentas/simulador_coletores.py    # 50 coletores virtuais por 5 min, banco temporário (--aparelhos, --minutos)
python ferramentas/teste_volume.py           # volume: 1 ano de 50 máquinas, banco temporário (~5 min)
```
Testes da 2.0: `testes/test_setores.py` (regras, banco, rotas, sincronização
de configuração e convergência do cadastro, histórico/ao vivo contra uma VPS
de teste em processo separado, notebook 2.0 contra a VPS 1.7.5 da tag e
conferência dos geradores) e `testes/test_resumo.py` (divisão por dia,
quem entra no resumo, incremental = recálculo, hora completada depois,
banco da 1.x, agrupamentos e as rotas `/api/v2/*` e `/dados?desde=`). O
teste da VPS 1.7.5 é pulado se o `git` ou a tag não estiverem disponíveis.

Painel no navegador sem tocar em nada real: um script que aponta
`caminhos.dir_dados_usuario` para uma pasta temporária (como o
`test_backend`), grava dados de exemplo e sobe `servidor.Handler` em
`[::1]` sem chamar `main()` (então sem leitura do ESP32 nem envio à VPS).

## Fase 3 e 4 — o que já foi feito (30/11/2026, versão `2.0.0-alfa.3`)

- **Nomes** combinados com o usuário: *Coletor Coletivo* (multi, 3.2) e
  *Coletor Individual* (unitário, 4.0) — no painel e na documentação.
- **Firmware 4.0** em `firmware/coletor_individual/` (sketch próprio, e não a
  modularização do 3.2 prevista no plano §7.1: o 3.2 fica congelado e o
  coletor de 1 máquina é bem mais simples; juntar os dois perfis numa base só
  fica para quando o Coletor Coletivo migrar, se migrar). Detalhes em
  `docs/firmware.md`. Compila; **não testado em hardware**.
- **`ferramentas/provisionar_coletor.py`** + `testes/test_provisionamento.py`
  (aparelho falso que imita a Serial do firmware; confere que a chave
  gravada é aceita pelo servidor e que a mestra nunca vai para o aparelho).
- **Comandos** `identificar`/`reiniciar` (`dispositivos.pedir_comando`, na
  resposta do coletor).
- **Painel**: aba **Máquinas** nas Configurações, com tudo o que é de
  máquina (pedido do usuário): cartão Setores e máquinas
  (`painel/js/setores.js`: máquinas do setor ao clicar, meta, + Máquina,
  Remover), cartão Coletores (`painel/js/dispositivos.js`) e o cartão do
  Coletor Coletivo (ESP32). A aba Sistema ficou só com "Sobre". Conferidos no navegador
  (Edge sem janela por CDP, com Node 24, contra servidor de teste em banco
  temporário): adoção, identificar entregue no batimento, edição, remoção e
  recusas, sem erro no console.
- **Remover máquina** = `maquinas.ativa = 0` (coluna nova, aditiva); sincroniza
  como `maquina:N` com `"ativa": false`. O `/config` passa a devolver
  `maquinasRemovidas` e, no POST com `removerMaquinas`, a confirmação.
- **Correção**: contato do Coletor Coletivo registrado a cada leitura (o
  cadastro mostrava "sem sinal" com ele no ar).

**alfa.4 (30/11)**: o `/ao-vivo` dos setores de Coletores Individuais não
depende mais da leitura do Coletor Coletivo (os cartões ficavam "Pausada").
Conferido com 3 coletores simulados no navegador.

**Primeira bancada com hardware real (01/12/2026)** — ESP32-D0WD-V3 rev 3.1,
USB CH9102 (COM11; o Windows instalou o driver sozinho, mas o cabo tinha mau
contato), MAC 20:50:0D:D9:D2:BC → `esp-20500DD9D2BC` / **CI-D9D2BC**, sem RTC,
flash de 4 MB. Servidor de **teste** (banco temporário, porta 8095, chave-mestra
real), Wi-Fi da fábrica:
- firmware 4.0 gravado pelo `arduino-cli` e iniciando certo (rede de socorro
  sem configuração, `ID`/`STATUS` pela serial, ciclo com `SIM 1/0` gravado);
- provisionamento pelo `provisionar_coletor.py` OK (o usuário digitou a senha);
- apareceu como "novo" em segundos (IP 192.168.15.7, −74 dBm), assinatura
  aceita; adotado pelo painel (Bancada · Máquina 1) → o ciclo guardado chegou
  8 s depois, o aparelho recebeu a hora do servidor e liberou a memória
  (`apagado_ate` = 1); "Identificar" entregue (LED piscou);
- o ciclo feito antes do provisionamento chegou sem hora (`SEM_HORA`) — certo:
  o provisionamento reinicia a placa e, sem RTC, a hora de um ciclo de boot
  anterior não tem como ser calculada;
- 25 envios OK e 2 falhas no começo (antes do Wi-Fi/servidor) — observar;
- corrigido depois: o IP aparecia como `::ffff:192.168.15.7`.

**alfa.6 (01/12/2026)**: preparo do Coletor Individual pelo painel (sem
terminal) e firmware pelo Wi-Fi com conferência de SHA-256. `.bin` real
reconhecido pelo servidor (versão lida de dentro). Placa 2 (CI-C4C01C,
COM12) gravada com o 4.0.0-alfa.3; falta conferir na bancada o preparo pelo
painel e a atualização para `distribuir/coletor_individual-4.0.0-teste.1.bin`
(mesmo código, só a versão muda). Placa 1 ainda no alfa.2 (sem OTA).

**Próximo passo (precisa de hardware)**: teste de bancada com 1 ESP32 livre
(não o das Enfestadeiras) + RTC + um relé ou botão no GPIO 4 (D4): gravar o
firmware 4.0, provisionar com `--servidor` apontando para um **servidor de
teste** (banco temporário, como o `servidor_teste` das sessões de 30/11) ou,
com o OK do usuário, para o notebook; ver aparecer em Máquinas → Coletores,
adotar, ligar/desligar e conferir os ciclos.

**Falta para a fase 3**: bancada com ESP32 reais (o primeiro teste deve ser
um aparelho na bancada, provisionado, contra o servidor de teste — nunca o
banco de produção), OTA em campanha, comando `ota`, histórico de saúde
(média de RSSI de 10 min).

**Falta para a fase 4**: visão geral compacta para 50 máquinas, grupos e
filtros, modo TV paginado, relatórios longos pelo `/api/v2/resumo`.

## Revisão de robustez (02/12/2026, alfa.8)

Feito (ver CHANGELOG da alfa.8): numeração reiniciada do Coletor Individual
sem perda (`receptor_push._base_dos_ids`, coluna `dispositivos.base_origem`),
ciclo gravado na máquina da atribuição da hora dele (`_lugar_na_hora`),
contato que só atualiza o contato (`banco.atualizar_contato`) + trava única
no cadastro (`dispositivos._em_fila`), as duas chaves aceitas, backup
conferido por `quick_check` e feito por conexão própria, contador do firmware
recuperado da flash no boot. `testes/test_robustez.py`. Firmware compilado
(83 % da flash), **não testado em placa**.

Ficou anotado para depois (não feito nesta sessão):
- ~~**Cadastro pelo celular sem autenticação**~~ — **decidido em 03/12/2026:
  não será feito** (rede da empresa considerada segura pelo usuário). Era:
  (`/api/v2/coletor/cadastro`):
  qualquer um na rede pode criar até 200 aparelhos "novo" (limite
  `MAX_NOVOS`) e travar a chegada de um coletor de verdade. Sugestão: limitar
  pedidos por IP também no sucesso e expirar "novo" sem chave aprovada depois
  de alguns dias.
- ✅ **Resolvido na alfa.9** (identificação por banco, `banco_dados.origem_usb`).
  Era: **Ciclos da USB (`NOTEBOOK-SERIAL`) na VPS** usam o id local do notebook
  como `origem_id`: se o banco do notebook recomeçar do zero (reinstalação sem
  o banco antigo), os ciclos novos da USB colidem com os antigos na VPS e são
  ignorados lá. Só afeta a leitura pela USB (legado).
- **Coletor Coletivo (3.2)**: linha malformada vinda do ESP32 é pulada e a
  limpeza da flash passa por cima dela (o ciclo some). Nunca visto; se
  aparecer no log ("linha ignorada"), guardar a linha crua num arquivo antes.
- Ciclos feitos **antes da primeira adoção** (bancada, testes com SIM)
  continuam indo para a máquina adotada. Avaliar descartar os de antes do
  provisionamento.
- ✅ **Resolvido na alfa.9**: falha de backup/integridade/atraso aparece numa
  faixa em todas as telas; "Fazer backup agora" e pasta da cópia extra pelo
  cartão Backup. (A integridade continua conferida pelo backup diário.)

## Registro das sessões
| Data | O que foi feito |
|---|---|
| 26/11/2026 | Tag `v1.7.5` (fim da série 1.x). Plano da 2.0 (`docs/plano-2.0.md`) com as decisões do usuário. Fase 1: etapas 1.1 (cadastro de setores) e 1.2 (sincronização por setor), 59 testes passando |
| 26/11/2026 | Revisão das etapas 1.1/1.2 (tabela acima): convergência do cadastro, GET mais leve, geradores corrigidos, testes de compatibilidade com a VPS 1.7.5 e dos geradores. Etapa 1.3 (seletor de setor e cartão Setores, `painel/js/setores.js`), conferida no navegador. 63 testes passando |
| 26/11/2026 | Etapa 1.4: `resumo_dia`, índice por `gravado_em`, `/api/v2/ciclos`, `/api/v2/resumo`, `/dados?desde=`, janela de dados no painel (só setores novos), ETag sem `COUNT(*)`, teste de volume (tabela na 1.4). 72 testes passando |
| 27/11/2026 | Etapa 1.5: versão `2.0.0-alfa.1` (ping só com números + `versaoCompleta`; `.exe` com sufixo), testes da convivência com a 1.7.5 nos dois sentidos e da volta para a 1.7.5 (corrigido: resumo recalculado ao abrir se não bater), docs do deploy de teste. 74 testes passando. Deploy de teste pendente (OK do usuário) |
| 27/11/2026 | Fase 2, etapa 2.1: atualização incremental do `/dados` (`X-Ultimo-Id`, `apos=`), conferida no navegador e no volume. Etapa 2.2: cadastro de dispositivos (adoção, troca, ESP32 multi registrado pela série). Etapa 2.3: `/api/v2/coletor` (HMAC por aparelho, chave-mestra gerada pelo `gerar_segredos.py`). Etapa 2.5: simulador (50 e 200 aparelhos por 3 min, com queda de rede e relógio errado: nenhum ciclo perdido nem duplicado); 2.4 adiada. Etapa 2.6: alertas de comunicação. Versão `2.0.0-alfa.2`. 96 testes passando |
| 30/11/2026 | ESP32 das Enfestadeiras sem comunicação desde 27/11 (TP-Link isolado da rede da Vivo); voltou ~13:20. Deploy de teste da `2.0.0-alfa.2` (VPS pelo Claude da VPS, `.exe` no notebook) funcionando. Fases 3/4 iniciadas: firmware 4.0, provisionamento, comandos, cartão Coletores, aba Setores e máquinas com remover máquina, correção do "sem sinal". Correção da sincronização (revisão da VPS nunca guardada, desde a alfa.1) e remoção protegida contra a VPS alfa.2. Versão `2.0.0-alfa.3`. 104 testes passando |
| 02/12/2026 | Revisão de robustez (alfa.8): perda de ciclos com a NVS do Coletor Individual apagada, ciclo na máquina da hora dele, contato sem desfazer adoção, trava no cadastro, backup conferido, contador do firmware recuperado. 121 testes passando |
| 02/12/2026 | Painel (alfa.8): seletor de setor em destaque e fora do cabeçalho; cartões da Visão geral compactos (~150 px, rendimento na barra com o traço da meta); Configurações → Máquinas em lista + detalhe (busca, tabela com rolagem, barra de salvar), Coletores com menu "Mais"; corrigido o cartão Coletores preso em "Carregando…"; cartão "Coletor Coletivo (ESP32)" removido (diagnóstico pelo botão em Coletores); abas Aparência e Dados viram cartões da aba Sistema, que ganhou Sobre, Backup, Sincronização, Banco de dados e Coletores (`GET /sistema`, `painel/js/sistema.js`). Conferido no Chrome com banco temporário (claro, escuro, tela estreita). 123 testes passando |
| 03/12/2026 | Fechamento da alfa.8: análise final (segredos, rotas, testes, simulador de 50 coletores sem perda nem duplicado). Rede toda no `.env` (`PAINEL_NOME_REDE`, `ESP32_NOME_REDE`, `ESP32_AP_IP`, `NTP_SERVIDOR_1/2`; `NUVEM_URL` também no programa remoto 1.2.1 e no `Caddyfile` via `DOMINIO_DA_VPS`); firmware do Coletor Coletivo 3.2.1 e Coletor Individual leem do `segredos.h`; app por `monitor_wifi.rede_app()`. Teste do Wi-Fi sem o nome/BSSID reais; `firmware/*/build/` no .gitignore. **Rodar `gerar_segredos.py` antes de compilar/gerar.** 125 testes passando |
| 03/12/2026 | alfa.9: backup em destaque (faixa em todas as telas: falhou, integridade, atrasado, cópia extra; cartão com "Fazer backup agora" e pasta da cópia extra, `POST /backup` só neste computador) e ciclos da USB com identificação por banco na VPS (`NOTEBOOK-SERIAL-U…`, troca ao voltar no tempo; banco existente mantém a de sempre). Cadastro pelo celular: decidido não fazer. Conferido no Chrome com banco temporário. 131 testes passando |
| 03/12/2026 | **Deploy de teste da `2.0.0-alfa.9` feito** (pelo usuário): VPS na alfa.9 (no ar 08:30, recebendo do ESP32 e do notebook, backup ok) e notebook com o `.exe` alfa.9 (no ar 08:37; leitura Wi-Fi do Coletor Coletivo conectada; histórico na nuvem em dia, 0 pendentes; backup ok, integridade ok). Falta configurar a cópia extra do backup |
| 03/12/2026 | **alfa.10 + alfa.11 + alfa.12 (sem commit)**. alfa.10: firmware 4.0.0-alfa.5 (`verifyRollbackLater`; confirma a imagem no 1º envio aceito, volta sozinho em 10 min sem confirmar ou se travar; adia a OTA com a máquina ligada até 1 h; `ota_pendente`/`ota_voltou` na saúde; compilado: 83% da partição) e `ferramentas/campanha_ota.py` (canário de 2, ondas de 10, para sozinha; estado no segredo `campanha_ota`; rotas `POST /coletores/campanha`, `campanha` no `GET /dispositivos`; firmware não troca no meio). alfa.11: aro de situação nos cartões (pedido do usuário: ligada verde, parada cinza, sem sinal âmbar, alerta vermelho), filtros/ordem/grupos (coluna `grupo` em `maquinas`, item `maquina:n` leva `grupo`), visão Fábrica (`GET /fabrica`). alfa.12: TV paginado (12 por página, 15 s, setas), relatório "Histórico rápido" (`/api/v2/resumo`, sem baixar ciclos), média de RSSI 10 min, "Repetidor fora?" com as máquinas e "Rede fora", faixa na Visão geral (`rede` no `/ao-vivo`). Conferido no Chrome com banco temporário. 152 testes passando. **Antes de usar a OTA em ondas: gravar a 4.0.0-alfa.5 pela USB nos coletores que estão na alfa.4** |
| 09/12/2026 | **alfa.13 (commit `cc080b7`)**: revisão profunda (xhigh) das alfa.10–12, 12 achados corrigidos. Campanha: referência tirada na **entrega** do "ota" (`entregue_contato`), erros/reinícios só em envios depois dela (texto antigo "voltou para esta versao" e reinício comum não param mais); parada congela prazos; "falha" nos erros; novos entram na campanha; cópia profunda no `situacao`. Firmware 4.0.0-alfa.6: ignora "ota" depois de gravar (`otaGravada`), adiamento esquecido após 5 min sem pedido. 409 do firmware lê o corpo; "rede fora" só com quem tem bssid; filtro da grade só com a barra. **Renome pedido pelo usuário: "Coletor Central" → "Coletor Coletivo"** em tudo (pasta `firmware/coletor_coletivo/`, sketch `coletor_coletivo.ino`, firmware 3.2.2 só pelo nome do `.bin`; `centrais` → `coletivos` no `/sistema`). A raiz do repositório continua `controle_producao_horimetro`. **Firmware no próprio app** (pedido do usuário: deixar prático inserir/trocar/manter 50 ESP32): `ferramentas/firmware_coletor.py` (embutido → instalado ao iniciar, se mais novo, nunca em campanha), `ferramentas/compilar_firmware.py` (arduino-cli → `build/`), `exe_fabrica.py` embute os 4 arquivos e o esptool 5.x; "+ Novo coletor (USB)" grava o firmware (placa de fábrica: apaga; Coletor Individual: sem apagar), reconhece o Coletor Coletivo só escutando a 9600 e recusa, substitui o coletor da máquina; selo de versão em cada coletor. **Testado na ESP32 de bancada (COM14, CI-5A53A8, nova de fábrica): apagada + gravada + preparada (rede e servidor de TESTE) em 32 s; regravada sem apagar manteve a configuração.** Guia: `docs/coletores-dia-a-dia.md`. Próximo: conferir a tela no navegador com banco temporário; gravar o `.exe` e testar o firmware embutido |
| 10/12/2026 | A pedido do usuário: gerados `distribuir/PainelProducaoSantex-2.0.0-alfa.13.exe` (36 MB; conferido por dentro, sem abrir: firmware 4.0.0-alfa.6 nos 4 arquivos, esptool com os stubs, `firmware_coletor`, `campanha_ota`, `provisionar_coletor`) e o `.exe` remoto. Próximo: instalar no notebook e preparar um coletor pelo painel (USB) para validar o firmware embutido |
| 10/12/2026 | **alfa.14 (sem commit)**, pedidos do usuário: cartão "Firmware dos coletores" na aba Máquinas (versão deste computador, em dia/desatualizados/falhas/sem sinal, versões em uso, para atualizar, última atualização de cada coletor, Coletor Coletivo, ondas e envio de .bin saíram da barra dos Coletores); lista de coletores com busca, filtros com contagem, agrupada por setor (ou situação), grupos recolhíveis, linhas em colunas com detalhes na seta; formulários USB/Wi-Fi em 4 etapas numeradas e grade de 12 colunas. Conferido no navegador (Chrome headless) com banco temporário e 33 coletores fictícios. **A ESP32 da bancada (agora COM16, CH9102) não manda nenhum byte, nem ao reiniciar**: o esptool falha com "No serial data received" (também pelo código-fonte, então não é o `.exe`). Hardware: recolocar o cabo, BOOT, outro cabo/porta. O app agora avisa a placa "muda" ao ler e traduz os erros do esptool. **alfa.15** (o `.exe` da alfa.14 já estava aberto no notebook), pedidos do usuário: spinner nos botões da USB, formulários compactos (3 linhas), cartão Firmware resumido (faixa + listas recolhidas) e **avisos que não sumiam**: o cartão Coletores agora tem áreas que se atualizam sozinhas (antes, com o formulário aberto, nada era redesenhado), "Atualizar agora", ações nos avisos (Ver na lista, Liberar da máquina), "Remover da lista" (situação `arquivado`, volta como novo ao dar sinal) e o formulário USB vigia as portas a cada 2,5 s (placa tirada limpa; placa nova é lida sozinha). 179 testes |
| 10/12/2026 | **alfa.16 (sem commit)**: **causa da placa "muda"**: na 1ª vez que uma placa (série nova do CH9102) é ligada, o Windows instala o driver e remove/reinicia o dispositivo (~1 s; `setupapi.dev.log`, evento 430). Abrir a porta nesse instante deixa a conexão presa até religar o cabo (no app.log: `GetOverlappedResult failed (Acesso negado)`). A COM16 (`5CE4040493`) **não tinha defeito**. Correção: a porta só é usada 4 s depois de aparecer (`aguardarS`), placa muda tenta de novo e reinicia o USB (`pnputil /restart-device`, precisa de admin), falha da Serial vira mensagem clara. 182 testes |
| 10/12/2026 | **alfa.17 (sem commit)**: pedido do usuário: ícone de barrinhas de sinal com cores (4 verde, 3 verde-claro, 2 âmbar, 1 vermelha) e ícone "sem sinal" (barras apagadas com corte vermelho) na lista de coletores e no cadastro pelo Wi-Fi; dBm ao lado, detalhe no title |
| 10/12/2026 | **alfa.18 (sem commit)**: botão "↻ Reiniciar porta USB" no formulário USB (`acao: reiniciar`): `pnputil /restart-device`; sem administrador, pede o UAC via `Start-Process -Verb RunAs` (o reinício automático da alfa.16 era pulado em silêncio porque o painel não roda como admin). Testado na COM20 (normal e elevado). 185 testes |
| 10/12/2026 | **alfa.19 (sem commit, .exe não gerado a pedido)**: sinal só com as barrinhas (sem o dBm/%; o número fica no title). **Placa "muda" falsa**: o app contava com o reinício ao abrir a porta, e a placa da COM20 (firmware de teste de fábrica, calado) não reinicia: "Ler placa" dizia muda em ~36 s, embora o esptool conectasse em 1,8 s. Agora `_abrir_reiniciando` dá pulso no RTS (DTR solto). Na COM20: "desconhecida, muda False" em 18,6 s. 186 testes |
| 10/12/2026 | **alfa.20 (sem commit)**: a COM20 foi preparada com a alfa.19 (CI-E6E680). A placa da COM16 (`5CE4040493`) é **defeituosa**: zero bytes em todas as velocidades, mesmo após reiniciar o USB; esptool falha em todos os modos. O painel agora diz "placa provavelmente com defeito" quando continua muda depois de reiniciar a porta |
| 10/12/2026 | **alfa.21 (sem commit, .exe não gerado)**: coletor chamado pelo **Nome** (campo `apelido`); etiqueta CI só sem nome, na dica e na busca. Os avisos do servidor (`onde(d)` em `ferramentas/dispositivos.py`) também começam pelo nome. Commit `51ecfe4` (alfa.14 a alfa.21) |
| 10/12/2026 | **alfa.22 (sem commit)**: código do coletor com 3 dígitos só no painel (CI-XXX; 6 se dois coincidirem); firmware, banco, CSV e rede de socorro continuam com 6 |
| 10/12/2026 | **alfa.23 (sem commit)**: "Setores e máquinas" acompanha os coletores (`PainelSetores.atualizarColetores`, chamado no `render` de `dispositivos.js`; com edição não salva troca só a coluna); coluna **Código** na tabela de coletores; card novo **"Gravar e cadastrar coletores"** (`#cfg-coletor-novo`, oculto na VPS) separado de **"Coletores registrados"** |
| 10/12/2026 | **alfa.24 + firmware 4.0.0-alfa.7 (sem commit)**: troca da rede Wi-Fi pelo painel, um coletor por vez (Mais → Trocar a rede Wi-Fi; só no notebook). Senha só na memória, cifrada e assinada com a chave do coletor (`montar_troca_rede`/`chave_que_assinou`). O firmware testa 3 min sem gravar, grava só depois de um envio aceito pela rede nova, senão volta. Rede de socorro em 3 min (era 10), não abre durante o teste. **Falta testar na placa de verdade** (atualizar 1 coletor para a alfa.7 e trocar para a rede do repetidor; depois uma troca com senha errada para ver a volta) |
| 10/12/2026 | Commit `4b6c2ce` (alfa.22–24). **alfa.25 (sem commit)**: card "Redes Wi-Fi dos coletores" (`ferramentas/redes_wifi.py`, só neste PC, senhas nunca vão ao painel; migra a rede "lembrada"), escolha da rede numa lista na USB, no Wi-Fi e na troca de rede; coluna "Rede Wi-Fi" em "Coletores registrados". Rotas `/redes-wifi` (403 fora do notebook). `.exe` gerado |
| 10/12/2026 | **alfa.26 + firmware 4.0.0-alfa.8 (sem commit)**: abrir/fechar a rede própria do coletor pelo painel (comandos `ap_abrir`/`ap_fechar`, 30 min, não fecha com alguém conectado; faixa na linha com nome, senha só no notebook e endereço), link "Abrir a página do coletor" pelo IP, seção Diagnóstico na página interna; Configuração e Ações na página (senha do equipamento pelo IP da fábrica, 5 erros = 1 min parado; troca de rede pela página com o mesmo teste de 3 min). `.exe` gerado. **Falta testar na placa** |
| 11/12/2026 | **alfa.27 + Coletor Individual 4.0.0-alfa.9 + Coletor Coletivo 3.3.0 (sem commit)**. **Causa**: o notebook mudou de IP (`.4` → `.19`, DHCP) e os 8 coletores, gravados com `http://192.168.15.4`, ficaram calados desde 10/12 16:45. Pedido do usuário: resolver de forma automática e duradoura, sem reservar IP. Feito: farol UDP do painel (`ferramentas/descoberta.py`, porta `COLETOR_DESCOBERTA_PORTA`), firmware que procura o servidor (farol → mDNS → configurado) e só aceita endereço achado com `srv_assinatura`, reapontar automático dos 4.0.0-alfa.8 pelo `POST /config` (só com o servidor antigo morto), `painel.local` recomendado ao gravar. **Coletor Coletivo**: com o repetidor religado, continuava "conectado" (VPS em dia), mas o notebook não chegava; agora avisa a rede a cada 5 s e, se o painel avisa que está lendo (" L") e não chega por 3 min, reconecta → reinicia o rádio → reinicia. Notebook experimenta primeiro o IP do aviso do Coletivo. Visto em 11/12: link do Coletivo com o repetidor instável (53% de perda no ping, envio à VPS caindo e voltando). Compilados: Individual 85%, Coletivo **95%** da partição (atenção ao espaço). 217 testes. `.exe` alfa.27 gerado a pedido (35,8 MB; conferido por dentro: `descoberta.py`, firmware 4.0.0-alfa.9, porta 47808). **Falta**: abrir no notebook e conferir que os 8 coletores voltam sozinhos (app.log: "Coletor … reapontado"); campanha para a 4.0.0-alfa.9; gravar o Coletivo 3.3.0 pelo Wi-Fi; teste de bancada desligando o repetidor. Sugestão: tirar o IP fixo do Coletivo (`.200` pode estar dentro da faixa do DHCP da Vivo) agora que o notebook o acha pelo aviso |
| 11/12/2026 | **alfa.28 (sem commit)**: no 1º uso da alfa.27 só COLETOR 4 e 5 foram reapontados (varredura com 0,8 s; os outros 6 tinham IP novo `.9`–`.18` e respondem em mais tempo) — agora 2,5 s, sem bloqueio de 10 min para quem não foi achado, varredura a cada 3 min. Pedidos do usuário: Coletor Coletivo com as mesmas informações e ações dos individuais (versão real, selo, rede, IP, memória, tempo ligado, reinício, autocorreções; Atualizar com um clique com o firmware 3.3.0 embutido no `.exe`; Reconectar Wi-Fi, Reiniciar, Abrir a página, Diagnóstico) e coluna Sinal · contato só com o ícone. Conferido no Chrome headless com banco temporário (sem erros de JS). 221 testes. `.exe` alfa.28 gerado (36,6 MB; leva os firmwares 4.0.0-alfa.9 e Coletivo 3.3.0). **Falta**: abrir no notebook, conferir os 8 coletores e atualizar o Coletivo pelo botão |
| 11/12/2026 | **alfa.29 (sem commit)**: pedido do usuário — o painel estava montado em volta do Coletor Coletivo; plano em `docs/plano-painel-coletores.md` (etapas 1 e 2 feitas). Página **Coletores** (`view-coletores`, menu ⚙ → Coletores): resumo da fábrica que filtra a lista, saúde por setor, abas Coletores / Coletor Coletivo (a antiga `view-esp`, mapeada) / Gravar / Firmware / Redes Wi-Fi (`renderAbasCol`, `abrirColetores` no `PainelNucleo`). Saíram os 4 cartões de Máquinas, o cartão Coletores do Sistema e a leitura do Coletivo da Sincronização (virou "Envio para a VPS"). Rodapé: classe `body.setor-individual` (`marcarTipoSetor`), chip `#coleta-setor` e destaque "N coletores sem sinal" (`PainelDispositivos.semSinalNoSetor/verSetor/renderRodape`); `dispositivos.js` consulta a cada 60 s fora da página. Conferido no Chrome headless (claro, escuro, 420 px; sem erros de JS). 227 testes. **Próximo**: etapa 3 (Notificações com eventos de todos os coletores) e etapa 4 (polimento: modo TV, VPS, textos "controlador" restantes) |
| 11/12/2026 | **alfa.30 (sem commit)**: pedido do usuário — comunicação redundante ("nunca os painéis e a VPS sem dados dos coletores"). Análise: o Coletor Coletivo já tinha caminho duplo; os Coletores Individuais dependiam só do notebook. Feito: `coletores_nuvem.py` (cadastro notebook→VPS com chaves por aparelho, nunca a mestra), VPS aceita `/api/v2/coletor` (`receptor_push.processar(nuvem=True)`, limite por aparelho, "desconhecido"), `banco.substituir_atribuicoes`, enviador no `EnviadorConfig`; firmware **4.0.0-alfa.10** (tarefa `tarefaNuvem`, cursor NVS `nuvem`, HTTPS com `certificados.h`, 92%). 239 testes. **Falta**: deploy da 2.0 na VPS (regra), campanha OTA para alfa.10, avisos de "caminho único" (alfa.32 do plano) |
| 11/12/2026 | **Lançamento 2.0.0** (pedido do usuário: "crie os versionamentos de produção completo e profissional"). App `2.0.0`, Coletor Individual `4.0.0` (= alfa.10), Coletor Coletivo `3.3.0`. Novos `docs/versionamento.md` (SemVer, tags anotadas, lista de conferência, correção urgente por ramo a partir da tag, volta) e `docs/lancamento-2.0.0.md` (notas, roteiro VPS → notebook → canário 24 h → ondas, limitações). `CLAUDE.md`, `vps/CLAUDE_VPS.md` (bloco 2.0.0; VPS instala só versões com tag), README e docs sem os avisos de "em desenvolvimento". Testes de coerência das versões. **Pendente com o usuário**: push das tags, deploy na VPS, `.exe` no notebook e canário do 4.0.0 |
| 11/12/2026 | **2.1.0-alfa.1 (sem commit)**: pedido do usuário — os dois firmwares com as mesmas funções no painel, e a aba Coletor Coletivo ligada a um coletor. Plano `docs/plano-dois-firmwares.md`; etapa 1 feita (Coletivo 3.4.0 com STATUS/WIFI, gravar pela USB escolhendo o firmware, instalar/substituir Coletivo, setor do Coletivo pelo cadastro no notebook e na VPS, leitor ignora placa reserva, cartão Firmware por tipo, aviso de coletor em outra rede). Diagnóstico do CI-AB8 (COLETOR 8): está na a rede do repetidor (192.168.0.x), rede separada da rede principal (192.168.15.x) do notebook; e sem contato com a VPS desde 11:14 (energia ou internet da TP-LINK). **Próximo**: etapa 2 (vários Coletivos ao mesmo tempo, canal → máquina) |
| 11/12/2026 | CI-AB8 resolvido: o repetidor TP-LINK TL-WR840N estava com o DHCP ligado e dava 192.168.0.x a quem pedia endereço automático (o Coletivo, em 192.168.15.200, não era afetado). DHCP desligado pelo usuário às ~12:58; o CI-AB8 voltou em segundos (192.168.15.19) ao notebook e à VPS. Registrado em `docs/coletores-dia-a-dia.md`. |
| 11/12/2026 | **2.1.0 lançada** (pedido do usuário: fechar para a produção): etapa 1 do plano dos dois firmwares + janelas próprias (`painel/js/dialogo.js`, 40 alert/confirm/prompt trocados) + sigla CI/CC junto das versões. Tags `v2.1.0` e `fw-coletivo-v3.4.0`. Roteiro em `docs/lancamento-2.1.0.md`. Próxima: 2.2.0 (etapas 2 e 3) |
| 11/12/2026 | **2.2.0 lançada** (pedido do usuário: rede reserva, intervalos curtos): Coletor Individual 4.1.0 e Coletivo 3.5.0 com rede principal + reserva (1 min sem a principal ou 2 min sem painel e VPS -> reserva; procura a principal a cada 1 min, volta após 3 vistas seguidas, volta testada por 1 min, recuo 5/10/20 min). Painel: campo Rede reserva na USB e na troca de rede, coluna e aviso de 10 min. 2.1.0 recriada com os 3 ajustes da tela antes (não publicada), substituída pela 2.2.0. **Falta**: teste em bancada (desligar a principal, voltar) antes das ondas |
| 11/12/2026 | **2.2.1**: Mais → Rede reserva (principal não muda) e Redes Wi-Fi → Usar como reserva (todos de uma vez). Deploy da 2.2.0 na VPS conferido (ping 2.2.0). Coletores 1-3 em 4.1.0 (rede do roteador principal) e Coletivo em 3.5.0; coletores 4-7 (TP-LINK, 4.0.0) sem contato: o repetidor TL-WR840N traduz os MACs (todos atrás dele aparecem com o MAC dele) e se embaralha - pedido ao usuário reiniciar o repetidor; recomendado principal = rede do roteador e reserva = rede do repetidor, ou o TP-LINK por cabo em modo Access Point |
| 11/12/2026 | 2.2.1 (cont.): número da máquina na linha (coluna `maquinas.numero`, só visual, sincronizada; id fixo intocado), cartões de setor com quadradinhos por máquina, sem o seletor Ordem |
