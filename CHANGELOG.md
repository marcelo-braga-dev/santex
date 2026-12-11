# Histórico de versões

## 2.2.1 — número da máquina na linha, rede reserva sem mexer na principal e cartões de setor (11/12/2026 · app 2.2.1 · firmwares sem mudança: CI 4.1.0, CC 3.5.0)

- **Número da máquina na linha de produção** (ex.: a máquina 1 do cadastro é
  a 38 da linha): editável em Configurações → Máquinas (coluna "Nº na
  linha"; vazio = o número do cadastro). Aparece nos cartões das máquinas,
  em "Ligadas agora", nos quadradinhos dos setores e na configuração. É só
  visual: o banco continua usando o id fixo da máquina (ciclos, coletores e
  relatórios não mudam). Coluna nova `maquinas.numero` (só acrescentada) e
  sincronizada com a VPS: **atualize a VPS antes do notebook**.
- **Mais → Rede reserva** em cada Coletor Individual (firmware 4.1.0):
  escolhe ou apaga a reserva e mantém a rede principal como está (o
  painel manda a mesma principal e o coletor grava só a reserva, sem testar
  nem trocar de rede). Precisa da principal no cadastro de Redes Wi-Fi.
- **Redes Wi-Fi → "Usar como reserva"**: a mesma reserva em todos os
  Coletores Individuais de uma vez. Ficam de fora, com o motivo na tela, os
  que estão com firmware anterior ao 4.1.0, sem sinal, com essa rede como
  principal ou com a principal fora do cadastro.
- **Visão geral, cartões de setor**: no lugar da barra e da porcentagem, um
  quadradinho numerado por máquina com a cor da situação (verde = ligada,
  cinza = parada, tracejado = sem sinal), como em "Ligadas agora"; os cartões
  ocupam a largura toda. O seletor "Ordem" saiu (cartões sempre pelo número
  da máquina).

## 2.2.0 — rede reserva dos coletores (11/12/2026 · app 2.2.0 · Coletor Individual 4.1.0 · Coletor Coletivo 3.5.0)

Versão de produção (tags `v2.2.0`, `fw-individual-v4.1.0` e
`fw-coletivo-v3.5.0`). Notas e roteiro de implantação:
`docs/lancamento-2.2.0.md`. Inclui tudo da 2.1.0 (que não chegou a ser
implantada).

- **Duas redes Wi-Fi por coletor**: uma principal e uma reserva. A reserva é
  só para socorro:
  - **vai para a reserva** se a principal não conecta por **1 min**, ou se
    conecta mas o painel **e** a VPS ficam sem resposta por **2 min** (só o
    painel calado = computador desligado: não troca); sinal fraco nunca
    troca de rede;
  - **volta sozinho**: na reserva, procura a principal a cada **1 min**, sem
    desconectar; ao vê-la com sinal bom **3 vezes seguidas** (~3 min),
    volta; a volta é testada (**1 min** para enviar por ela) e, se falhar,
    retorna à reserva e espera **5, 10, 20 min** antes de tentar de novo;
  - as duas fora: alterna entre elas a cada 1 min (a rede própria
    COLETOR-xxxx abre depois de 3 min sem nenhuma, como antes);
  - todo reinício começa na principal; nenhum ciclo se perde nas trocas.
- **Pelo painel**:
  - "Gravar coletor pela USB" tem o campo **Rede reserva** (Individual e
    Coletivo, das redes do cadastro);
  - "Trocar a rede Wi-Fi" também troca ou apaga a reserva (firmware 4.1.0);
    a reserva só é gravada com a principal confirmada;
  - a coluna Rede Wi-Fi mostra "+ reserva" e, com o coletor nela,
    "⚠ <rede> reserva" (há quanto tempo e por quê);
  - aviso quando um coletor fica mais de 10 min na reserva.
- Firmware CI 4.1.0 (93% da memória) e CC 3.5.0 (96%). A senha da reserva vai
  cifrada e assinada com a chave do coletor e nunca aparece no painel.

Testes: 278 (novo `test_rede_reserva.py`).

## 2.1.0 — os dois firmwares (Individual e Coletivo) com as mesmas funções no painel (11/12/2026 · app 2.1.0 · Coletor Coletivo 3.4.0 · Coletor Individual 4.0.0 sem mudança)

Versão de produção (tags `v2.1.0` e `fw-coletivo-v3.4.0`). Notas e roteiro
de implantação: `docs/lancamento-2.1.0.md`.

Plano em `docs/plano-dois-firmwares.md` (etapa 1; as etapas 2 e 3 vão para
a 2.2.0). Antes, o painel
recusava gravar uma placa Coletiva, e trocar um Coletivo danificado exigia o
Arduino IDE.

- **Gravar pela USB escolhendo o firmware**:
  - novo passo **Firmware** no formulário: Coletor Individual ou Coletor
    Coletivo; o painel sugere pelo que leu da placa;
  - placa nova é apagada; a mesma placa com o mesmo tipo é atualizada sem
    perder ciclos;
  - trocar o tipo apaga a placa, só com confirmação.
- **Coletor Coletivo preparado e instalado pelo painel**:
  - firmware 3.4.0 com `STATUS` e `WIFI` pela Serial;
  - o painel grava o firmware, a hora e a rede Wi-Fi (do cadastro de
    redes) e instala no setor;
  - substituir: o Coletivo em uso vira **reserva** e o histórico fica.
- **O setor do Coletivo vem do cadastro** (antes: sempre as Enfestadeiras),
  na leitura do notebook e no envio direto à VPS. O cadastro dos Coletivos
  vai à VPS numa lista separada, sem chave; a VPS 2.0.0 ignora a lista.
- **Placa antiga não "rouba" a leitura**: o notebook só lê o Coletivo em
  uso. Um Coletivo reserva, bloqueado ou novo (com outro em uso) aparece no
  cadastro, mas não é lido. Por enquanto o painel lê **um** Coletivo por vez
  (vários: etapa 2).
- **Coletivo com o mesmo ciclo de vida na lista**: "Instalar num setor",
  "Retirar do setor (reserva)", "Remover da lista".
- **Aba do Coletor Coletivo ligada a um coletor**:
  - com vários, escolhe-se qual;
  - a aba se chama sempre "Coletor Coletivo" (vale para qualquer setor); o
    coletor escolhido aparece dentro dela;
  - "Diagnóstico completo" na linha do coletor abre a aba já nele.
- **Cartão Firmware**: um bloco por tipo, cada um com versão, quantos em dia,
  atualizar e "Enviar .bin". O `.bin` do Coletivo agora também é enviado ali.
- **Visão geral: setores no topo do "Rendimento por máquina"**:
  - os cartões dos setores (antes na seção "Fábrica", mais abaixo) ficam no
    lugar das etiquetas Todas/Rodando/Parada/Sem sinal, que saíram;
  - clicar num cartão abre as máquinas do setor, junto com o seletor de
    setores: trocar o setor por um ou pelo outro destaca o mesmo cartão;
  - "Por linha" e "Ordem" continuam à direita.
- **Sigla do firmware junto da versão**: **CI** (Coletor Individual) ou **CC**
  (Coletor Coletivo) em todas as tabelas e cartões (lista de coletores,
  firmware, gravação pela USB, diagnóstico do Coletivo). Só o número
  confundia (4.0.0 e 3.4.0 são de firmwares diferentes).
- **Janelas próprias do painel no lugar das do navegador**: os 40
  `alert`/`confirm`/`prompt` viraram a janela do painel (`painel/js/dialogo.js`):
  - mesmo visual nos temas claro e escuro;
  - ações perigosas (apagar, remover, bloquear, trocar o tipo) em vermelho, com
    o foco começando em "Cancelar";
  - o botão diz a ação ("Apagar", "Gravar", "Reiniciar");
  - Esc cancela e Enter confirma;
  - o PIN é pedido num campo de senha.
- **Aviso "coletor em outra rede"**: um coletor sem sinal com IP numa faixa
  que este computador não alcança diz o que fazer. É o caso de um roteador
  separado, como o repetidor TP-LINK em 192.168.0.x.

Testes: 259 (novo `test_dois_firmwares.py`).

## 2.0.0 — vários setores e um coletor por máquina (11/12/2026 · app 2.0.0 · Coletor Individual 4.0.0 · Coletor Coletivo 3.3.0 · programa remoto 1.2.1)

**Versão de produção.** Junta as pré-versões 2.0.0-alfa.1 a alfa.30
(detalhadas abaixo) e substitui a 1.7.5. Notas de lançamento, roteiro de
implantação (VPS → notebook → coletores em ondas, com canário) e limitações
conhecidas: **`docs/lancamento-2.0.0.md`**. Regras de versão e tags:
**`docs/versionamento.md`**.

- **Vários setores**:
  - cadastro pelo painel, seletor de setor e configuração, histórico,
    relatórios e sincronização com a VPS por setor;
  - Visão geral para muitas máquinas, visão Fábrica e modo TV.
- **Coletor Individual (firmware 4.0.0)**, um ESP32 por máquina:
  - push assinado com chave por aparelho e adoção pelo painel;
  - gravação, preparo e cadastro pela USB no próprio painel;
  - atualização pelo Wi-Fi em ondas, com volta automática;
  - acha o painel sozinho se o IP mudar;
  - troca de rede pelo painel e rede de socorro;
  - **caminho duplo**: envia ao notebook e direto à VPS.
- **Coletor Coletivo (firmware 3.3.0)**:
  - volta sozinho quando o repetidor religa ou o IP muda;
  - tem as mesmas informações e ações dos individuais, e o firmware vem
    dentro do app.
- **Página Coletores**: tudo dos coletores num lugar só, com alertas de
  comunicação.
- **Banco**: só tabelas, colunas e índices novos; a 1.7.5 abre o banco da
  2.0.0.
- **Mudanças desde a alfa.30**: só os números de versão (app `2.0.0`,
  firmware `4.0.0`) e os documentos de lançamento. O código é o mesmo da
  alfa.30.

Testes: 242. Tags: `v2.0.0`, `fw-individual-v4.0.0`, `fw-coletivo-v3.3.0`.

## 2.0.0-alfa.30 — caminho duplo: os Coletores Individuais enviam ao notebook e direto à VPS (app 2.0.0-alfa.30 · firmware Individual 4.0.0-alfa.10)

Antes, se o computador da fábrica desligasse, a VPS e quem acessa de fora
ficavam sem os dados dos Coletores Individuais. Nada se perdia (os ciclos
esperavam na memória do coletor), mas não havia dado na VPS. Agora eles têm
dois caminhos, como o Coletor Coletivo já tinha. Plano em
`docs/plano-comunicacao-redundante.md`.

- **Notebook → VPS: cadastro dos coletores** (`ferramentas/coletores_nuvem.py`,
  `POST /api/nuvem/coletores`):
  - leva situação, setor, máquina, nome, atribuições, base dos ids e o último
    contato ("há N s"; fusos diferentes não atrapalham);
  - leva a **chave de cada aparelho ativo**, nunca a chave mestra;
  - vai a cada 60 s quando muda e a cada 10 min mesmo sem mudança; com VPS
    antiga (404), tenta de novo em 30 min.
- **A VPS recebe `/api/v2/coletor`:**
  - só de coletores desse cadastro; desconhecido → "desconhecido", e nada é
    gravado;
  - sem adoção, sem comando, sem troca de rede, sem campanha de
    atualização;
  - resposta assinada;
  - bloqueio por tentativas conta **por aparelho**, porque todos os
    coletores da fábrica chegam pelo mesmo IP público.
- **Sem duplicar:** a VPS usa a base dos ids do notebook. O mesmo ciclo tem a
  mesma chave nos dois lados, e o histórico que o notebook repassa não
  duplica o que chegou direto.
- **Firmware 4.0.0-alfa.10:**
  - envio direto à VPS por HTTPS, conferido pelo certificado raiz, numa
    tarefa própria;
  - cursor próprio da VPS; o ack da VPS só vale com a resposta assinada;
  - `NUVEM_URL` vai no `segredos.h` do Individual (`gerar_segredos.py`);
  - o certificado raiz foi copiado para `firmware/coletor_individual/`;
  - ocupa 92% da partição.
- **Painel:** detalhes de cada coletor mostram "VPS direto: ok há N s · N na
  fila" (ou o erro).
- **Atenção:** a VPS só recebe direto depois do deploy da 2.0 (regra do
  projeto). Até lá os coletores na alfa.10 recebem "404" da VPS e seguem
  normalmente pelo notebook.

Testes: 239 (novo `test_coletores_nuvem.py` e o teste da VPS de verdade em
`test_setores.py`).

## 2.0.0-alfa.29 — página Coletores: tudo dos coletores num lugar só (app 2.0.0-alfa.29 · firmwares sem mudança)

O painel ainda estava montado em volta do Coletor Coletivo das
Enfestadeiras. Agora ele trata vários setores e vários coletores. Plano em
`docs/plano-painel-coletores.md`.

- **Página nova "Coletores"** (menu ⚙ → Coletores):
  - **topo** com o resumo da fábrica (coletores, com sinal, sem sinal,
    desatualizados, novos…; cada número filtra a lista) e a saúde por setor;
  - **abas**: Coletores (lista), Coletor Coletivo, Gravar e cadastrar,
    Firmware e Redes Wi-Fi, com contadores nas abas e no menu;
  - a antiga tela **"Diagnóstico do controlador" virou a aba Coletor
    Coletivo** (links e a última tela gravada levam para ela).
- **Sem repetição:**
  - saíram das Configurações os 4 cartões de coletores (aba Máquinas) e o
    cartão Coletores da aba Sistema;
  - o cartão Sincronização virou **"Envio para a VPS"**, sem a leitura do
    Coletor Coletivo (está na aba dele);
  - a fileira de filtros da lista saiu (o resumo do topo é o filtro);
  - os avisos de "sem sinal" viram **uma linha só**, com "Mostrar só eles";
  - o atalho "Diagnóstico do Coletor Coletivo" e o resumo do firmware saíram
    da barra da lista (são abas).
- **Rodapé por setor:**
  - no setor do Coletor Coletivo, continua a leitura (Ao vivo/Pausado e o
    balão, agora chamado "Coletor Coletivo");
  - num setor de Coletores Individuais, mostra **quantos coletores do setor
    estão com sinal** (clique = lista do setor);
  - o destaque avisa **"N coletores sem sinal"** em vez de "Leitura pausada".
- O Coletor Coletivo sem nome aparece como **"Coletor Coletivo"**, e os textos
  da aba dele deixam de dizer "controlador".
- Em tela estreita, os botões de cada coletor ficam dentro da linha.
- O filtro "Controlador" das Notificações virou "Coletor Coletivo".

Testes: 227 (novo `test_painel_coletores.py`: seções da página, nada de
coletor sobrando nas Configurações, ids usados pelo JS existem).

## 2.0.0-alfa.28 — Coletor Coletivo com as mesmas informações e ações dos individuais (app 2.0.0-alfa.28 · firmwares sem mudança)

- **Reapontar mais robusto.** No 1º uso da alfa.27, só 2 dos 8 coletores
  foram reapontados. O roteador também tinha trocado o IP deles, e na
  varredura da rede o painel esperava só 0,8 s pela resposta. Atrás do
  repetidor eles demoram mais.
  - Agora espera 2,5 s, com 64 consultas ao mesmo tempo.
  - Quem não é achado entra na próxima volta; antes esperava 10 min.
  - A varredura pode rodar a cada 3 min (era 10).
- **Coletor Coletivo em "Coletores registrados", igual aos individuais:**
  - mostra versão de verdade (`3.3.0`, do campo `versao`), selo em dia ✓ ou
    desatualizado ⚠, rede Wi-Fi, IP, memória, tempo ligado, motivo do último
    reinício, quedas do Wi-Fi, autocorreções e data de compilação;
  - **Atualizar** com um clique. O firmware do Coletor Coletivo vem dentro do
    app (`firmware_coletor.VERSAO_COLETIVO`, `coletivo_embutido`,
    `POST /esp/firmware/embutido`) e grava pelo Wi-Fi;
  - Mais → **Reconectar o Wi-Fi**, **Reiniciar**, **Abrir a página do
    coletor ↗**, **Diagnóstico completo** e **Dar um nome**;
  - o card "Firmware dos coletores" mostra o Coletor Coletivo à vista, com
    selo e "Atualizar para 3.3.0";
  - o card "Redes Wi-Fi" passa a contar o Coletor Coletivo na rede dele.
- **Sinal · contato:** sem o texto "sem sinal". Só o ícone e há quanto tempo.
- `compilar_firmware.py --coletivo` compila também o firmware do Coletor
  Coletivo. O `exe_fabrica.py` embute os dois.
- **Não foram para o Coletor Coletivo:**
  - trocar a rede pelo painel: o firmware 3.x não testa a rede nova nem volta
    sozinho; continua pela página do controlador;
  - identificar pelo LED, trocar, liberar e bloquear: não se aplicam a um
    aparelho de 4 máquinas.

Testes: 221.

## 2.0.0-alfa.27 — coletores voltam sozinhos quando o IP muda ou o repetidor religa (app 2.0.0-alfa.27 · Coletor Individual 4.0.0-alfa.9 · Coletor Coletivo 3.3.0 · programa remoto sem mudança)

**Por quê:** em 11/12/2026 o roteador deu outro IP ao notebook (era
`192.168.15.4`, virou `192.168.15.19`). Os 8 Coletores Individuais tinham sido
gravados com `http://192.168.15.4` e pararam de chegar ao painel às 16:45 de
10/12. Ninguém precisa mais reservar IP no roteador.

- **Farol do painel** (`ferramentas/descoberta.py`): a cada 5 s o computador da
  fábrica avisa a rede por UDP broadcast (`PAINEL-COLETORES 1 <porta>`, porta
  `COLETOR_DESCOBERTA_PORTA` do `.env`, padrão 47808).
  - Só o painel de produção, na porta 80. Nunca a VPS nem um servidor de teste.
- **Coletor Individual 4.0.0-alfa.9 acha o servidor sozinho:** depois de 3
  envios sem resposta, experimenta, um por vez: o IP do farol, o
  `painel.local` perguntado de novo pelo mDNS e o servidor configurado.
  - Um endereço que ninguém configurou só vale se a resposta trouxer
    `srv_assinatura` (HMAC com a chave do coletor). Sem ela, nada da resposta
    é usado: nem ack, nem hora, nem comando. Um aviso falso não leva os ciclos.
  - O endereço achado fica gravado e vale até falhar. Preparar o coletor de novo
    ou trocar o servidor descarta esse endereço.
  - A saúde informa `servidor`, `servidor_origem` (configurado, farol, mdns),
    `servidor_trocas` e `farol_s`. A linha do coletor mostra quando o servidor
    foi achado sozinho.
- **Respostas assinadas:** `POST /api/v2/coletor` devolve `srv_assinatura`,
  também no 401 "relogio".
- **Reapontar automático** dos coletores 4.0.0-alfa.8, que ainda não ouvem o
  farol, e rede de segurança para os mais novos. A cada minuto, o painel procura
  os coletores adotados calados há mais de 3 min. Acha cada um pelo último IP
  ou varrendo a rede /24, no máximo a cada 10 min, e confere pelo `GET /info`
  que é ele mesmo. Se o servidor configurado nele não responde, troca pelo IP
  deste computador (`POST /config` com a senha do equipamento).
  - Nunca mexe num coletor que aponta para um servidor vivo (outro computador
    ou teste).
  - Espera 2 min depois de abrir o app e tenta no máximo uma vez a cada 10 min
    por coletor. Fica na auditoria e no app.log.
- **Gravar coletor:** `http://painel.local` vem primeiro na lista de
  servidores, marcado "recomendado: nome na rede". Os IPs aparecem como "IP
  deste computador".
- **Coletor Coletivo 3.3.0 se recupera sozinho quando o repetidor religa.**
  Antes ele continuava "conectado" e enviando para a VPS, mas o notebook não
  chegava mais até ele. A reconexão preventiva não disparava porque a VPS
  estava em dia, e só o botão EN resolvia.
  - A cada 5 s ele avisa a rede (`HORIMETRO-COLETIVO 1 <id>`). O repetidor e o
    roteador voltam a saber onde ele está, e o notebook passa a experimentar
    primeiro o IP do aviso (`OuvinteColetivo` → `monitor_wifi.anuncio_coletivo`).
  - Ele ouve o farol do painel. O `" L"` no fim significa "painel lendo o
    Coletor Coletivo pelo Wi-Fi". Se o painel lê e não chega até ele por 3 min,
    ele recupera em degraus, a cada 3 min: reconecta o Wi-Fi, reinicia o rádio
    e reinicia com segurança (como o EN, sem perder ciclo).
  - Painel fechado, desligado ou lendo pela USB não dispara nada.
  - `/info`: `recuperacoes_caminho`, `aviso_painel_s`. A página mostra "Aviso do
    painel" e as recuperações.
- `.env`: chave nova `COLETOR_DESCOBERTA_PORTA`, que o `gerar_segredos.py`
  acrescenta sozinho. Ela vai para os dois `segredos.h` (`#define
  DESCOBERTA_PORTA`) e para o `segredos_app.json`.

**Para os coletores que já estão na fábrica:**
- Os 4.0.0-alfa.8 são reapontados sozinhos pelo app alfa.27, uns 2 a 3 min
  depois de abri-lo. Depois, a campanha de atualização leva todos para a
  4.0.0-alfa.9.
- O Coletor Coletivo precisa receber o 3.3.0 uma vez, pelo Wi-Fi, no painel.

Testes: 217.

## 2.0.0-alfa.26 — abrir a rede do coletor e a página de diagnóstico (app 2.0.0-alfa.26 · Coletor Individual 4.0.0-alfa.8 · programa remoto sem mudança)

- **Abrir a rede do coletor pelo painel:** Mais → **Abrir a rede do coletor
  (30 min)** / **Fechar a rede do coletor**.
  - Comandos `ap_abrir` e `ap_fechar`, entregues no próximo contato.
  - A rede `COLETOR-xxxxxx` fica ligada 30 min e não fecha enquanto alguém
    estiver conectado nela.
  - "Fechar" só desliga com a rede da fábrica ok. Sem ela, a rede própria é a
    de socorro e continua ligada.
  - Precisa do firmware 4.0.0-alfa.8.
- **Na linha do coletor:** com a rede própria ligada, uma faixa mostra o
  nome, a senha (só no computador da fábrica), o endereço da página, quando
  ela fecha e quantos estão conectados.
- **Abrir a página do coletor ↗** (Mais): abre a página interna pelo IP do
  coletor na rede da fábrica, sem precisar da rede própria. Vale para todo
  firmware 4.0.
- **Firmware 4.0.0-alfa.8:** a página interna ganha a seção
  **Diagnóstico**:
  - sinal (dBm, qualidade, canal), MAC e estado da rede própria;
  - tempo ligado, motivo do último reinício e reinícios na última hora e no
    total;
  - quedas do Wi-Fi, envios aceitos e falhos, ciclos contados, memória dos
    ciclos e memória livre;
  - intervalo de envio, filtro e entrada, e resultados da troca de rede e da
    atualização.

  A página se atualiza a cada 10 s, menos na rede de socorro, para não apagar
  o formulário.
- **Configuração na página do coletor**, como no Coletor Coletivo: rede,
  senha e servidor, e as ações piscar o LED, reiniciar e fechar a rede
  própria (`POST /config` e `/acao`).
  - Pela rede própria basta estar conectado. Pelo IP na rede da fábrica é
    preciso a **senha do equipamento** (a mesma da rede `COLETOR-…`);
    5 senhas erradas bloqueiam por 1 min.
  - **Trocar a rede pela página usa o mesmo teste** de 3 min com volta
    automática da troca pelo painel.
  - Trocar o servidor (ou configurar uma placa sem rede) grava e reinicia,
    como antes. A saúde passa a informar `ap`, `ap_nome`, `ap_ip`,
  `ap_conectados`, `ap_painel` e `ap_resta_s`.

Testes: 199.

## 2.0.0-alfa.25 — cadastro de redes Wi-Fi e coluna da rede (app 2.0.0-alfa.25 · firmware sem mudança · programa remoto sem mudança)

- **Novo card "Redes Wi-Fi dos coletores"** (Configurações → Máquinas):
  cadastrar, editar e remover redes (nome e senha) e ver quantos coletores
  usam cada uma.
- As redes ficam só neste computador (`ferramentas/redes_wifi.py`, tabela de
  segredos do banco) e nunca vão para a VPS. O painel nunca recebe as senhas,
  só o nome e se a rede tem senha.
- A rede guardada pelas versões anteriores ("lembrar a rede") entra no
  cadastro sozinha.
- **Escolha numa lista** ao gravar pela USB, ao cadastrar pelo Wi-Fi e em
  "Trocar a rede Wi-Fi". A senha guardada é lida no servidor
  (`_senha_da_rede`). "Outra rede (digitar)…" continua disponível e pode
  guardar a rede digitada no cadastro.
- **Coluna "Rede Wi-Fi"** em "Coletores registrados": a rede que cada coletor
  informa (firmware 4.0.0-alfa.7 ou mais nova; "—" nos anteriores e no
  Coletor Coletivo). Durante uma troca aparece "→ rede nova".
- Rotas `GET/POST /redes-wifi`, só no computador da fábrica (403 na VPS e
  em outros computadores).

Testes: 198.

## 2.0.0-alfa.24 — trocar a rede Wi-Fi do coletor pelo painel (app 2.0.0-alfa.24 · Coletor Individual 4.0.0-alfa.7 · programa remoto sem mudança)

**Pelo painel do notebook, um coletor por vez:** Mais → **Trocar a rede
Wi-Fi** → rede e senha novas → **Enviar a rede nova**.
- Só no computador da fábrica. Na VPS e em outros computadores a rota
  devolve 403.
- A senha fica só na memória do servidor até o próximo envio do coletor.
- Ela vai **cifrada** (XOR com HMAC-SHA256 da chave do coletor) e **assinada**
  (`receptor_push.montar_troca_rede`), com a chave que assinou o envio
  (`chave_que_assinou`). Sem essa chave, nada é enviado.
- A senha nunca vai para o banco, para a lista do painel nem para a VPS.

**Firmware 4.0.0-alfa.7:**
- confere a assinatura e decifra a senha;
- testa a rede nova por **3 min sem gravá-la**;
- só grava depois de um envio aceito pelo servidor por ela;
- se não conseguir, **volta sozinho para a rede antiga**, informando
  `falhou:rede` (não conectou) ou `falhou:servidor` (conectou, mas não
  alcançou este computador);
- um reinício no meio do teste também volta para a antiga, porque nada foi
  gravado;
- a saúde do coletor passa a informar a rede em uso (`rede`) e o resultado
  (`rede_troca`).

**No painel:** a linha do coletor mostra "Enviando…", "Testando a rede X
(até 3 min)…", "✓ Rede trocada" ou "✗ Não trocou: motivo". O detalhe mostra
a rede em uso. Coletor com firmware anterior: a opção aparece desabilitada,
pedindo a atualização.

**Rede de socorro em 3 min:** o coletor abre a rede de socorro
(`COLETOR-…`) depois de **3 min** sem a rede, em vez de 10. Durante o teste
de uma rede nova ela não abre; voltando para a antiga, a antiga ganha os 3 min
dela antes.

Testes: 193.

## 2.0.0-alfa.23 — tabela de setores em tempo real, coluna Código e card de gravação separado (app 2.0.0-alfa.23 · firmwares sem mudança · programa remoto sem mudança)

**"Setores e máquinas" acompanha os coletores.**
- Antes, a coluna "Coletor" só mudava ao reabrir o setor: ao adotar, trocar,
  renomear ou perder o sinal, a mesma tela mostrava informações diferentes.
- Agora a lista do card Coletores (atualizada a cada 10 s e a cada ação)
  chega à tabela na hora, por `PainelSetores.atualizarColetores`.
- Se há algo digitado e ainda não salvo, só a coluna do coletor é trocada; os
  campos ficam intactos.
- Um coletor adotado numa máquina que não estava na tabela faz as máquinas do
  setor serem recarregadas.
- A atualização automática também roda quando só o card de setores está
  visível.

**Tabela de coletores:** nova coluna **Código** (CI-XXX). A coluna "Coletor"
mostra só o nome ("sem nome" quando falta).

**Cards separados:**
- Novo card **"Gravar e cadastrar coletores"**, acima da lista, com
  "+ Gravar coletor pela USB" (antes "+ Novo coletor (USB)"), "Cadastrar pelo
  Wi-Fi (sem USB)" e os formulários.
- O card **"Coletores registrados"** fica com a lista, os avisos, a
  atualização e o diagnóstico do Coletor Coletivo.
- Na VPS, o card de gravação não aparece: a placa vai na USB do computador
  da fábrica.

## 2.0.0-alfa.22 — código do coletor com 3 dígitos no painel (app 2.0.0-alfa.22 · firmwares sem mudança · programa remoto sem mudança)

- No painel e nos avisos, o código do coletor tem **3 dígitos**: CI-XXX
  (Coletor Individual) e CC-XXX (Coletor Coletivo).
- **Internamente nada muda:** o firmware, o banco, o registro
  `coletores_provisionados.csv` e a rede de socorro (`COLETOR-XXXXXX`)
  continuam com 6 dígitos.
- **Coletores que coincidem:** com 3 dígitos, dois coletores podem acabar
  iguais (há 4.096 combinações; entre 50 coletores a chance é de ~26%).
  Quando isso acontece, esses dois aparecem com os 6 dígitos.
- O código da placa lida pela USB e da lista do cadastro pelo Wi-Fi também
  aparece com 3 dígitos.
- Testes: 188.

## 2.0.0-alfa.21 — coletor chamado pelo Nome (app 2.0.0-alfa.21 · firmwares sem mudança · programa remoto sem mudança)

- No painel, "Apelido" virou **Nome** (no banco o campo continua `apelido`).
- O nome é o que identifica o coletor em toda parte:
  - Setores e máquinas;
  - a lista de coletores;
  - os formulários;
  - as mensagens e confirmações;
  - o card de firmware e a campanha.
- A etiqueta (CI-xxxxxx) só aparece quando o coletor ainda não tem nome
  ("sem nome · CI-…"). Fora isso, fica na dica do mouse e na busca.
- A conferência da chave nova continua mostrando a etiqueta impressa na placa.
- Os formulários de cadastro trazem "Nome do coletor (recomendado)".
- No menu "Mais", a opção virou "Dar um nome" ou "Mudar o nome".
- Os avisos do servidor (sem sinal, sinal fraco, memória, relógio, reinícios
  e repetidor) começam pelo nome: "Sinal fraco (…): Reta 12 (Costura ·
  máquina 6)". Antes, o "sem sinal" mostrava o id bruto (`esp-…`).

## 2.0.0-alfa.20 — placa com defeito identificada (app 2.0.0-alfa.20 · firmwares sem mudança · programa remoto sem mudança)

**Investigação da placa da COM16** (série USB `5CE4040493`), que falha desde
as 07:11:
- zero bytes em 115200, 74880 e 9600, com e sem pulso de reinício;
- continua assim depois de reiniciar o dispositivo USB (`pnputil`);
- o esptool falha com `default-reset`, `usb-reset` e 115200;
- no mesmo computador, cabo, porta e driver, as placas das COM18, COM19 e
  COM20 responderam e foram preparadas.

Conclusão: o chip USB funciona, mas o ESP32 não fala com ele (sem 3,3 V, EN
preso, GPIO1 interrompido ou ESP32 danificado). É defeito da placa.

O que mudou no app:
- Se a placa continua muda **depois** de a porta USB ser reiniciada (pelo
  automático ou pelo botão), o painel diz "Esta placa provavelmente está com
  defeito".
- A mensagem explica o que foi descartado e lista o que conferir: LED de
  energia, fios nos pinos, BOOT+EN.
- O aviso "a porta estava travada e foi reiniciada" só aparece quando a placa
  voltou a responder.

## 2.0.0-alfa.19 — placa "muda" que não era muda; sinal só com as barrinhas (app 2.0.0-alfa.19 · firmwares sem mudança · programa remoto sem mudança)

**Placa saudável aparecia como "muda".**
- Para ler a placa, o app contava com ela reiniciar sozinha ao abrir a porta.
  Algumas placas não fazem isso.
- Com o firmware de teste de fábrica, que não escreve nada enquanto roda,
  nada chegava pela USB.
- Resultado: "Ler placa" dizia que a placa estava muda e demorava ~36 s,
  embora o gravador conectasse nela em 1,8 s (testado na COM20).
- O mesmo risco valia para a checagem do Coletor Coletivo: sem reiniciar, ele
  não se apresenta.

A correção:
- `_abrir_reiniciando` reinicia a placa de propósito: pulso no RTS (EN), com
  DTR solto (IO0 alto = partida normal, nunca modo de gravação).
- Vale para a leitura do Coletor Individual, a escuta do Coletor Coletivo e o
  modo terminal.
- Na mesma placa, a leitura passou a dar "sem o firmware, pode gravar" em
  18,6 s.
- Testes: 186.

- O formulário USB não mostra mais "grava 4.0.0-alfa.x" ao lado dos botões. A
  versão fica no card de firmware; só aparece um aviso se faltar o firmware.

- O sinal dos coletores mostra só o ícone de barrinhas, sem o número
  (−56 dBm, ou % no cadastro pelo Wi-Fi).
- O número continua no detalhe, ao passar o mouse.

## 2.0.0-alfa.18 — botão "Reiniciar porta USB" (app 2.0.0-alfa.18 · firmwares sem mudança · programa remoto sem mudança)

- **Botão "↻ Reiniciar porta USB"** no passo 1 do formulário USB:
  - desativa e reativa o dispositivo USB da placa (`pnputil /restart-device`),
    o mesmo que tirar e recolocar o cabo;
  - depois, a placa é lida sozinha;
  - fica destacado quando a placa está muda.
- **Pede a permissão do Windows.** O reinício precisa de administrador. Sem
  isso, o reinício automático da alfa.16 era pulado em silêncio. Agora o botão
  pede a permissão (janela "Sim/Não" do UAC) e reinicia. O automático continua
  sem pedir nada.
- Rota: `POST /coletores/usb {acao: "reiniciar", porta}`. Testes: 185.

## 2.0.0-alfa.17 — barrinhas de sinal nos coletores (app 2.0.0-alfa.17 · firmwares sem mudança · programa remoto sem mudança)

- O sinal Wi-Fi de cada coletor virou um **ícone de barrinhas** com cor:
  - 4 barras verdes: bom (≥ −60 dBm);
  - 3 barras verde-claro: razoável (≥ −70);
  - 2 barras âmbar: fraco (≥ −75);
  - 1 barra vermelha: ruim.
- **Sem sinal** tem um ícone próprio: barras apagadas com um corte vermelho.
- O dBm fica ao lado, menor. Com histórico, a cor segue a média de 10 min, e
  o detalhe (agora, média, leituras) aparece ao passar o mouse.
- A coluna da lista virou "Sinal · contato", com o ícone primeiro.
- A lista de placas do "Cadastrar pelo Wi-Fi" usa o mesmo ícone, a partir do
  % de sinal.

## 2.0.0-alfa.16 — placa recém-ligada não trava mais a porta USB (app 2.0.0-alfa.16 · firmwares sem mudança · programa remoto sem mudança)

**Causa da placa "muda".** O usuário via o erro sempre que ligava uma placa
pela primeira vez, e religar o cabo resolvia. Pelo log do Windows
(`setupapi.dev.log` e evento 430 do Kernel-PnP):
- cada placa tem um número de série no CH9102, e na primeira vez o Windows
  instala o driver para ela;
- no meio dessa instalação (~1 s), o Windows remove e reinicia o dispositivo;
- se o painel abre a porta nesse instante (o vigia da alfa.15 lia a placa
  assim que ela aparecia), a conexão fica presa: a porta abre, mas não passa
  nenhum dado até religar o cabo;
- no log do app aparecia `GetOverlappedResult failed (Acesso negado)` como
  "Erro interno".

O que mudou:
- **A porta só é usada depois de estabilizar.** `listar_portas` anota quando
  cada porta (porta + série) apareceu, e o campo `aguardarS` diz quanto falta
  para os 4 s (`PORTA_ESTAVEL_S`). Ler, preparar e gravar esperam esse tempo
  (`_esperar_porta_estavel`). O formulário USB mostra "Placa nova na COMx:
  aguardando o Windows terminar de instalar a porta…" e só então lê sozinho.
- **Placa muda: tenta de novo antes de desistir.** Espera 3 s
  (`PAUSA_MUDA_S`) e lê outra vez. Se continuar muda, reinicia o dispositivo
  USB daquela porta (`pnputil /restart-device`, o mesmo que religar o cabo;
  precisa de administrador, senão é pulado) e lê mais uma vez. O painel avisa
  quando a porta foi reiniciada.
- **Gravação:** com "não respondeu nada", reinicia a porta USB e tenta gravar
  mais uma vez.
- **Falha da Serial no meio** (cabo mexido, porta caiu) virou mensagem clara
  em ler, preparar e gravar, em vez de "Erro interno".
- O aviso de placa muda começa pelo que resolve quase sempre: tirar e
  recolocar o cabo.
- Testes: 182.

## 2.0.0-alfa.15 — avisos que se atualizam, formulário USB que acompanha as placas, cartão Firmware resumido (app 2.0.0-alfa.15 · firmwares sem mudança · programa remoto sem mudança)

Pedidos do usuário depois de testar a alfa.14:

- **Avisos e lista sempre atualizados.**
  - Antes, com o formulário USB ou Wi-Fi aberto, nada mais era redesenhado e
    os avisos ficavam velhos. Agora o cartão tem áreas separadas: barra,
    formulário, avisos, filtros e lista. Avisos e lista se atualizam a cada
    10 s mesmo com o formulário aberto.
  - Na barra há "atualizado às HH:MM:SS" e um botão "Atualizar agora".
  - Cada aviso de um coletor tem "Ver na lista" e, no "sem sinal",
    "Liberar da máquina": placa retirada de vez, o aviso some.
  - Ação nova **"Remover da lista"** (`arquivar`, no menu "Mais"): para
    Coletor Individual novo ou reserva que está sem sinal. Nada é apagado, nem
    o registro nem a numeração dos ciclos. Se a placa der sinal de novo,
    volta sozinha em "Novos".
- **Formulário USB acompanha as placas.**
  - Com o formulário aberto, as portas são conferidas a cada 2,5 s. Placa
    tirada: a leitura e as mensagens somem. Placa nova (outra porta, ou outra
    placa na mesma porta, pela série do adaptador, campo `serie` em
    `listar_portas`): é selecionada e lida sozinha.
  - "Procurar portas", "Ler placa" e "Procurar de novo" (Wi-Fi) mostram um
    spinner e o que está acontecendo.
  - As mensagens têm "×" para fechar.
  - A senha digitada não se perde quando o formulário é redesenhado.
- **Mais compacto e com retorno visual.**
  - Cartão Firmware resumido numa faixa, com listas recolhidas.
  - Formulários USB e Wi-Fi em 3 linhas.
  - Spinner em "Procurar portas", "Ler placa" e "Procurar de novo".
- Testes: 179.

## 2.0.0-alfa.14 — cartão "Firmware dos coletores", lista de coletores organizada e formulários em etapas (app 2.0.0-alfa.14 · firmwares sem mudança: Coletor Individual 4.0.0-alfa.6, Coletor Coletivo 3.2.2 · programa remoto sem mudança)

- **Cartão novo "Firmware dos coletores"** (Configurações → Máquinas), resumido
  numa faixa, com os mesmos dados do `GET /dispositivos`:
  - a faixa mostra a versão deste computador (detalhes no balão: data,
    tamanho, SHA-256), "X de Y em dia" com barra, pílulas de desatualizados,
    com falha e sem sinal, e os botões "Atualizar N em ondas" e "Enviar .bin";
  - três listas recolhidas: "Desatualizados e falhas" (com "Atualizar" por
    coletor e a última tentativa que falhou), "Versões em uso" (o resumo das
    versões aparece no próprio título) e "Como atualizar";
  - campo novo `firmwareEmbutido` no `/dispositivos`: avisa quando o
    aplicativo traz uma versão mais nova;
  - as ondas e o envio do `.bin` saíram da barra dos Coletores, onde ficou
    um resumo com "Ver firmware".
- **Lista de coletores organizada para dezenas de aparelhos:**
  - busca por etiqueta, apelido, máquina, setor, IP ou versão;
  - filtros com contagem: Precisam de atenção, Sem sinal, Desatualizados,
    Novos, Em uso, Reservas e Bloqueados;
  - agrupar por setor (padrão) ou por situação;
  - grupos que abrem e fecham, com selos de "sem sinal", "desatualizados" e
    "tudo certo". Ficam abertos os grupos com até 12 coletores ou com
    problema; Reservas e Bloqueados começam fechados; "Abrir todos" e
    "Fechar todos";
  - linhas em colunas (Coletor, Onde, Firmware, Contato · sinal, ações),
    ordenadas pela máquina;
  - os detalhes (IP, ponto de acesso, memória, última atualização, id) abrem
    na seta da linha; "Identificar" foi para o menu "Mais";
  - com mais de 3 avisos, o resto fica em "mais N aviso(s)".
- **Formulários reorganizados.**
  - "Novo coletor, troca ou manutenção pela USB" e "Cadastrar pelo Wi-Fi"
    ficaram compactos: 3 linhas (Placa, Rede e servidor, Onde instalar), com
    o título à esquerda e os campos à direita, numa grade de 12 colunas. A
    máquina é estreita e centralizada; o botão principal fica à direita, no
    rodapé.
  - Adotar, trocar e apelido ganharam título, dica e botões alinhados.
- **Gravação pela USB mais clara quando a placa não responde.**
  - "Ler placa" avisa quando a placa não mandou **nenhum** byte, nem a
    mensagem de partida que toda ESP32 escreve ao reiniciar (`muda` no
    `POST /coletores/usb` "ler").
  - Os erros do esptool viraram passos em português: "No serial data
    received", modo de gravação errado e porta ocupada.
- Testes: 179.

## 2.0.0-alfa.13 — firmware no próprio app, gravação pela USB, revisão das ondas e "Coletor Coletivo" (app 2.0.0-alfa.13 · firmware do Coletor Individual 4.0.0-alfa.6 · firmware do Coletor Coletivo 3.2.2 · programa remoto sem mudança)

Este pacote reúne quatro coisas:
- **firmware dos coletores no próprio app**, gravado na placa pelo painel;
- correções de uma revisão profunda das alfa.10–12;
- a troca de nome pedida pelo usuário;
- o guia do dia a dia, em `docs/coletores-dia-a-dia.md`.

A 3.2.2 do Coletor Coletivo só muda o nome do `.bin` na página de
atualização: não precisa regravar.

- **O firmware do Coletor Individual vem dentro do `.exe`.** Ao abrir, o app
  instala sozinho a versão embutida quando ela é mais nova que a guardada
  (nunca durante uma atualização em ondas). Não é mais preciso enviar o `.bin`;
  o botão virou "Enviar outro firmware (.bin)", para casos especiais.
  - `ferramentas/compilar_firmware.py` compila (com o `arduino-cli` do Arduino
    IDE) e deixa os 4 arquivos da gravação em `firmware/coletor_individual/build/`,
    fora do git.
  - O `gerar/exe_fabrica.py` compila se o `.ino` mudou e recusa gerar sem o
    firmware da mesma versão.
  - Módulo novo: `ferramentas/firmware_coletor.py`.
- **"+ Novo coletor (USB)" grava o firmware.** Placa nova de fábrica, troca ou
  manutenção: um clique confere a placa, grava o firmware se faltar ou estiver
  desatualizado, prepara e adota na máquina.
  - A placa de fábrica é apagada antes, com confirmação.
  - Um Coletor Individual é regravado **sem apagar**: ciclos e configuração
    ficam.
  - A barra de progresso acompanha a gravação (`GET /coletores/usb?progresso=1`).
  - Gravador: `esptool` 5.x (novo em `app/requirements.txt`, empacotado no `.exe`).
  - Testado numa ESP32 nova: 32 s da placa de fábrica até o coletor preparado.
- **O Coletor Coletivo nunca é gravado por aqui.** O painel o reconhece só
  escutando a Serial a 9600, sem mandar comando (`reconhecer_placa`: individual,
  coletivo ou desconhecida), e recusa apagá-lo.
- **Substituição no preparo.** Se a máquina escolhida já tem coletor, o painel
  pergunta e troca: o antigo vira reserva e o histórico fica.
- **Versão do firmware em cada coletor.** O selo mostra "✓" (em dia) ou
  "desatualizado". A barra mostra o firmware do computador, de onde veio e
  quantos coletores estão desatualizados.

- **"Coletor Central" passa a se chamar "Coletor Coletivo"** em todo o painel,
  código, documentação e histórico. A pasta do firmware
  `firmware/controle_producao_horimetro/` virou `firmware/coletor_coletivo/`
  (sketch `coletor_coletivo.ino`; o `.bin` exportado agora é
  `coletor_coletivo.ino.bin`). O `gerar_segredos.py` grava o `segredos.h`
  na pasta nova. O campo `centrais` do `GET /sistema` virou `coletivos`. O
  perfil interno continua `multi`.
- **Atualização em ondas** (`ferramentas/campanha_ota.py`):
  - um texto antigo na saúde do aparelho ("voltou para esta versao (a nova
    falhou)", que o firmware repete em todo boot, ou o erro de uma tentativa
    anterior) não para mais a campanha: a referência é tirada quando o
    "ota" é **entregue**, e erros e reinícios só contam em envios depois
    disso;
  - um reinício comum antes da entrega, ou enquanto o aparelho espera a
    máquina parar, não para mais a campanha;
  - "Parar" congela os prazos: quem estava atualizando não falha durante a
    pausa e o "Continuar" não o pula mais;
  - "falha ao ativar o firmware" é reconhecido como erro (antes o aparelho
    baixava o arquivo de novo a cada envio por 15 min);
  - coletores **novos** (ainda não adotados) entram na campanha, primeiro,
    com os de reserva; o botão "Atualizar todos em ondas (N)" conta só quem
    a campanha atualiza (com sinal);
  - o `GET /dispositivos` não dá mais erro 500 de vez em quando (cópia do
    estado da campanha).
- **Firmware do Coletor Individual 4.0.0-alfa.6**: depois de gravar a imagem
  nova, ignora outro "ota" até reiniciar (antes, um segundo pedido logo em
  seguida apagava a imagem recém-gravada e o aparelho voltava para a versão
  antiga); a espera da máquina parar (até 1 h) recomeça se os pedidos
  pararam por mais de 5 min.
- **Enviar firmware durante uma campanha** mostra a mensagem certa (antes:
  "Servidor indisponível.").
- **"Rede fora"**: um coletor sem ponto de acesso conhecido (ex.: o Coletor
  Coletivo no cabo) não gera mais um "sem sinal" à parte nem impede o alerta.
- **Visão geral**: num setor pequeno (sem a barra de filtros), o filtro
  escolhido em outro setor ("Rodando" etc.) não esconde mais cartões.

## 2.0.0-alfa.12 — TV paginado, histórico rápido e saúde da rede (app 2.0.0-alfa.12 · firmware do Coletor Individual 4.0.0-alfa.5 · Coletor Coletivo e programa remoto sem mudança)

As três versões (alfa.10, alfa.11 e alfa.12) foram feitas juntas: para usar,
basta o `.exe` / o `git pull` desta. O firmware 4.0.0-alfa.5 (da alfa.10)
precisa ser gravado uma vez pela USB em cada coletor que ainda está na
4.0.0-alfa.4: a volta automática para a versão anterior só existe a partir
dele. Daí em diante, as atualizações vão pelo Wi-Fi, em ondas.

- **Modo TV paginado**: com mais de 12 máquinas, a TV mostra 12 por página
  (3 linhas de 4; 18 numa tela bem larga) e troca sozinha a cada 15 s. O
  rodapé mostra "Página X de Y", um ponto por página (vermelho = página com
  máquina em alerta) e uma barrinha do tempo até a próxima; ← / → (ou Page
  Up / Page Down) trocam na hora. Até 12 máquinas, nada muda.
- **Relatório "Histórico rápido"** (Relatórios): tempo ligado, ciclos e
  produção estimada por máquina (com a linha / célula) e por dia (por mês no
  ano), com gráfico — direto do resumo diário do servidor
  (`/api/v2/resumo`), sem baixar os ciclos. Um ano de 50 máquinas abre em
  segundos; Excel e PDF como os outros. É o dia inteiro, todos os turnos:
  rendimento, paradas e turnos continuam nos outros relatórios (eles ainda
  precisam dos ciclos do período).
- **Saúde da rede dos coletores**:
  - **Média do sinal de 10 min** de cada coletor (guardada só na memória do
    app): aparece ao lado do último valor no cartão Coletores, e o aviso
    "sinal fraco" passa a usar a média (um pico ruim não avisa; um sinal
    ruim constante avisa mesmo que a última leitura tenha sido boa).
  - **"Repetidor fora?"**: quando todos os coletores de um mesmo ponto de
    acesso param de responder juntos (e os outros continuam), um alerta só
    com as máquinas atingidas, também numa **faixa vermelha acima dos
    cartões da Visão geral** do setor.
  - **"Rede fora"**: quando nenhum coletor de nenhum ponto de acesso
    responde, um alerta só (o problema é a rede, o roteador ou este
    computador) em vez de um por coletor.
- 152 testes (novos: média do sinal, sinal fraco pela média, rede fora ×
  repetidor fora).

## 2.0.0-alfa.11 — Visão geral para muitas máquinas (app 2.0.0-alfa.11 · firmwares e programa remoto sem mudança)

- **Situação da máquina visível de longe** nos cartões da Visão geral: aro
  verde e etiqueta verde sólida quando está **ligada**; aro cinza quando está
  **parada**; aro âmbar **sem sinal**; aro vermelho com pulso suave e
  etiqueta vermelha quando está **parada em alerta**. O fundo do cartão
  ganha um tom suave da mesma cor. O aro fica por dentro
  do cartão (o tamanho não muda) e o pulso respeita "reduzir movimento" do
  sistema.
- **Filtro pela situação agora**: Todas · Rodando · Parada · Sem sinal, com
  a contagem em cada botão (só com a leitura ao vivo funcionando).
- **Ordem**: nº da máquina, **pior rendimento primeiro** ou nome.
- **Linha / célula de cada máquina** (Configurações → Setores → máquinas,
  coluna nova, com sugestões das linhas já usadas): a Visão geral agrupa os
  cartões por linha ("Por linha" liga e desliga), com quantas estão rodando
  em cada uma. Sincroniza com a VPS junto da máquina e entra na auditoria.
  Banco: coluna nova `grupo` em `maquinas` (aditiva). Painel antigo que salva
  a máquina sem a linha não apaga a linha.
- **Visão Fábrica** (na Visão geral, abaixo da linha do tempo, com 2 ou
  mais setores ativos): uma linha compacta por setor com rodando / total, a
  barra rodando / parada / sem sinal, o uso dos turnos até agora
  (aproximado: sem refeição e calendário — o rendimento exato continua no
  setor) e o aviso de coletores sem sinal; o tempo ligado hoje por máquina
  aparece ao passar o mouse. Clicar abre o setor; dá para recolher. Nova
  rota `GET /fabrica`.
- As escolhas de filtro, ordem e agrupamento ficam guardadas no navegador.
- Testes novos: linha da máquina salva / mantida / limpa e na
  sincronização, tempo de turno decorrido — inclusive turno da noite e
  horário diferente no dia — e o resumo da Fábrica.

## 2.0.0-alfa.10 — atualização dos coletores pelo Wi-Fi com segurança (app 2.0.0-alfa.10 · firmware do Coletor Individual 4.0.0-alfa.5 · Coletor Coletivo e programa remoto sem mudança)

- **O coletor volta sozinho para a versão anterior** se a nova não funcionar:
  depois de atualizar pelo Wi-Fi, a versão nova só é confirmada no primeiro
  envio aceito pelo servidor. Se ela travar, reiniciar sem parar ou ficar
  10 min sem conseguir enviar, o ESP32 volta para a versão anterior (que
  ficou guardada na outra metade da flash) e avisa o painel no próximo
  envio. Nenhum ciclo se perde: o estado da máquina é salvo antes.
- **Não atualiza com a máquina rodando**: com a entrada ligada, o coletor
  adia a atualização até a máquina parar (no máximo 1 h; passou disso,
  salva o estado e atualiza).
- **Atualização em ondas** (Configurações → Sistema → Coletores → "Atualizar
  todos em ondas"): primeiro 2 coletores (reserva primeiro); só segue se os
  dois voltarem na versão nova e enviarem normalmente por 10 min. Depois,
  de 10 em 10. **Para sozinha** se algum falhar: erro informado pelo
  firmware (download, SHA-256), voltou para a versão anterior, reiniciou sem
  atualizar, não atualizou no prazo (15 min; 75 min com a máquina ligada)
  ou ficou sem sinal. O painel mostra a onda, a etapa de cada coletor, a
  barra de progresso e o motivo da parada; "Continuar" pula os que falharam,
  "Encerrar" deixa os restantes na versão atual. Coletores sem sinal no
  início ficam de fora (listados). O estado fica no banco (sobrevive a
  reiniciar o app). Enquanto há uma campanha, o firmware enviado não pode
  ser trocado.
- Novas rotas: `GET /dispositivos` traz `campanha`; `POST
  /coletores/campanha` (`iniciar`, `parar`, `continuar`, `encerrar`; só no
  app da fábrica, com edição). Banco: nada novo (estado em `segredos`,
  chave `campanha_ota`).
- Testes novos: ondas, parada automática, prazos, referência de
  reinício, estado após reiniciar o app.

## 2.0.0-alfa.9 — backup em destaque e ciclos da USB sem colisão na VPS (app 2.0.0-alfa.9 · firmwares e programa remoto sem mudança)

- **Backup do banco em destaque** (o backup é o que garante os dados): uma
  faixa no topo de todas as telas avisa quando o backup falha, quando o banco
  não passa na verificação de integridade (vermelha: "não apague nem
  substitua nada — chame o suporte"), quando o backup está atrasado (mais de
  26 h sem cópia nova com o app aberto) ou quando a cópia extra falha. Antes
  isso só aparecia na barra de sincronização recolhida. A faixa some sozinha
  quando o backup volta ao normal; "Ver backup" abre o cartão.
- **Cartão Backup (Configurações → Sistema)**: situação (em dia, atrasado,
  falhou, integridade falhou), quando a integridade foi conferida, tentativas
  seguidas com falha e, no próprio computador da fábrica, **"Fazer backup
  agora"** e a **pasta da cópia extra** (outro disco, OneDrive ou rede),
  antes só pelo `dados/backup.json`. A pasta é conferida (caminho completo,
  diferente da pasta de dados, gravável) e a primeira cópia é feita na hora.
  Sem cópia extra, o cartão recomenda configurar. Nova rota `POST /backup`
  (só no próprio computador, como as senhas guardadas). O backup automático
  e o manual nunca rodam juntos.
- **Ciclos lidos pela USB sem colisão na VPS**: na VPS eles eram
  identificados por "NOTEBOOK-SERIAL" + id local do notebook; se o banco do
  notebook recomeçasse do zero (reinstalação) ou voltasse no tempo
  (restaurado de um backup), os ciclos novos repetiam ids já usados e a VPS
  os ignorava. Agora cada banco tem a sua identificação
  (`NOTEBOOK-SERIAL-U…`), e um banco que voltou no tempo troca a identificação
  a partir dali (registrado na auditoria). O banco que já existe continua com
  a identificação de sempre: nada do que já está na VPS é reenviado como
  novo. A VPS não precisa de atualização.
- 131 testes (novos: aviso do backup, pasta extra, identificação da USB em
  banco novo, banco antigo e banco restaurado).

## 2.0.0-alfa.8 — revisão de robustez e integridade dos dados (em preparo; app 2.0.0-alfa.8 · firmware do Coletor Individual 4.0.0-alfa.4 · firmware do Coletor Coletivo 3.2.1 · programa remoto 1.2.1)

- **Rede toda no `.env`** (nada de endereço fixo no código): além das
  redes Wi-Fi, senhas e `NUVEM_URL`, entram `PAINEL_NOME_REDE` (painel.local),
  `ESP32_NOME_REDE` (horimetro.local), `ESP32_AP_IP` (rede própria do Coletor
  Coletivo) e `NTP_SERVIDOR_1/2`. O `gerar_segredos.py` acrescenta ao `.env`
  as que faltarem (com o valor de hoje) e gera também o
  `firmware/coletor_individual/segredos.h` (servidor padrão). Usam o `.env`:
  o firmware 3.2.1 (nome mDNS, IP da rede própria, servidores de hora e o
  nome da rede nas páginas), o Coletor Individual (servidor padrão), o app
  (anúncio mDNS e busca do Coletor Coletivo, por `monitor_wifi.rede_app()`),
  o programa remoto 1.2.1 (sem URL embutida: só a do `.env`, gravada pelo
  gerador; sem ela, avisa) e o `vps/Caddyfile` (`DOMINIO_DA_VPS`, preenchido
  pelo `gerar/pacote_vps.ps1` com o domínio do `NUVEM_URL`). Mesmo
  comportamento, só a origem dos valores muda. **Depois de atualizar: rode
  `python ferramentas/gerar_segredos.py` antes de compilar os firmwares e de
  gerar os `.exe`.**
- **Segurança do repositório público**: o teste do cadastro pelo Wi-Fi e a
  documentação não levam mais o nome nem o endereço físico (BSSID) da rede
  Wi-Fi da fábrica; `firmware/*/build/` (saída do compilador) fora do git.
- **Seletor de setor em destaque** (barra de filtros): o setor selecionado
  aparece numa "pílula" na cor da marca (borda, fundo e nome em destaque;
  preenchida ao passar o mouse), e no celular ocupa a linha inteira. O nome
  do setor saiu do cabeçalho (ao lado do logo): fica só no seletor, que
  agora aparece também no celular quando há um setor só.
- **Cartões das máquinas compactos (Visão geral)**, para setores com 20+
  máquinas: de ~240 px para ~150 px de altura e mais cartões por linha
  (mínimo de 212 px de largura). Linha 1 só com o número e o nome; linha 2
  com o tempo ligado (horímetro) e a barra do rendimento com o % (o traço
  na barra marca a meta; o % fica verde quando bate a meta); linha 3 com o
  estado ao vivo e as ações (Com/Sem produção virou ícone; histórico e
  engrenagem discretos até passar o mouse); linha 4 com Parado e Produção
  numa linha só, sem caixas. Saíram o anel com o % da meta, o rótulo
  "Horímetro · tempo ligado" e a nota de tempo sem produção (que já fica
  na dica do horímetro). O rendimento saiu das caixas de baixo porque agora
  está na barra.
- **Configurações → Máquinas reorganizada.** "Setores e máquinas" virou
  lista + detalhe: os setores numa coluna à esquerda (tipo, nº de máquinas,
  ponto verde no setor da tela, "+ Novo setor") e o setor escolhido à
  direita, sempre aberto. No detalhe:
  - cabeçalho com nome, tipo e ações (ordem ↑↓, Renomear, Desativar, Apagar);
  - resumo (máquinas, com coletor, sem coletor, sem sinal) e a meta de
    rendimento;
  - busca de máquina (nome, nº ou coletor) e tabela com cabeçalho fixo e
    rolagem própria; cada linha tem nº, nome, produção (m/h), coletor com
    ponto de estado e lixeira discreta;
  - barra de salvar que avisa "Alterações não salvas", fica presa no rodapé
    e oferece "Descartar".
  O formulário de novo setor só aparece em "+ Novo setor". No celular, os
  setores viram uma faixa rolável e a coluna do coletor some.
- **Coletores:** cada aparelho numa linha, com ponto de estado e só as ações
  principais à vista (Adotar, Aprovar, Atualizar, Identificar). Trocar,
  Liberar, Reiniciar, Apelido e Bloquear foram para o menu "Mais". Os grupos
  viraram blocos com cabeçalho. Cabeçalho da página Configurações mais baixo.
  O cartão "Coletor Coletivo (ESP32)" saiu e Coletores ocupa a largura toda;
  o diagnóstico do Coletor Coletivo abre pelo botão na barra do cartão
  Coletores (só no computador da fábrica).
- **Configurações: abas Aparência e Dados saíram; a aba Sistema ficou
  completa.** Os cartões Dados (importar, backup em CSV, relatórios) e
  Aparência (identidade visual, modo TV, tema) foram para a aba Sistema.
  Cartões novos, preenchidos por um `GET /sistema` (só leitura, a cada 30 s
  com a aba aberta, `painel/js/sistema.js`):
  - **Sobre:** versão do servidor, de onde o painel foi aberto, setor na
    tela, há quanto tempo o servidor está no ar; no computador da fábrica,
    também o nome do computador, o Windows e o Python.
  - **Backup:** situação (em dia, falhou, ainda não feito), último backup,
    cópias guardadas e espaço, regra de guarda (14 diárias + 12 mensais),
    pasta.
  - **Sincronização:** acesso remoto (servidor, último envio da configuração
    e do histórico, ciclos esperando envio, erro) e a leitura do Coletor
    Coletivo; na VPS, quando chegou o último envio e de onde.
  - **Banco de dados:** tamanho, ciclos registrados, último ciclo,
    alterações na auditoria, disco livre e uma tabela por setor (máquinas
    com produção, ciclos, primeiro e último dia), contada pelo `resumo_dia`
    para ser rápida com anos de dados.
  - **Coletores e máquinas:** em uso, novos, reserva, bloqueados, sem sinal,
    setores, máquinas cadastradas e o firmware disponível.
  Pastas e nome do computador só aparecem no próprio computador da fábrica
  (nunca pela VPS nem para outro aparelho da rede).
- **Correção:** com o painel abrindo direto em Configurações (última tela
  usada), o cartão Coletores ficava em "Carregando…" até trocar de tela.
- **Perda silenciosa de ciclos corrigida (Coletor Individual)**: o id de cada
  ciclo vem de um contador na NVS da placa, e o id da placa é o MAC (não
  muda). Com a NVS apagada (placa regravada com "apagar a flash"), o contador
  recomeçava do 1: o servidor tomava os ciclos novos por repetidos e o
  `ack_ate` mandava a placa apagá-los. Agora o servidor reconhece o reinício
  (a placa informa um `ultimo_id` menor que o guardado, ou um id já guardado
  chega com outro ciclo) e passa a somar um deslocamento aos ids dela
  (coluna nova `dispositivos.base_origem`, só aditiva). O reinício entra na
  auditoria.
- **Ciclo vai para a máquina em que foi feito**: um ciclo guardado na placa
  antes da adoção atual (placa mudada de máquina com ciclos ainda não
  enviados) passa a ser gravado na máquina da atribuição daquela hora, não na
  de agora.
- **O batimento do aparelho não desfaz mais uma adoção**: o contato
  regravava o registro inteiro do aparelho; uma adoção feita no painel no
  mesmo instante podia voltar a "novo". O contato agora só atualiza os campos
  dele, e adotar/trocar/liberar/bloquear passam por uma trava única (duas
  adoções simultâneas na mesma máquina não passam mais as duas).
- **Chave do aparelho**: a derivada da chave-mestra continua valendo mesmo
  depois de o aparelho ter chave própria aprovada (placa regravada pela USB
  nunca fica trancada para fora).
- **Backup diário conferido**: a cópia passa pelo `PRAGMA quick_check` antes
  de virar o backup do dia; com defeito, o backup não é trocado, a rotação
  não apaga os antigos e o erro aparece no status. A cópia é feita por uma
  conexão própria (no modo WAL não trava mais as gravações durante a cópia).
- **Firmware 4.0.0-alfa.4**: se faltar energia entre gravar o ciclo na flash
  e o contador na NVS, o contador é recuperado da flash no boot (antes o
  ciclo seguinte reusava o id).
- Em andamento nesta mesma alfa: cadastro do Coletor Individual pelo Wi-Fi
  (sem USB) e pelo celular (`/coletores/wifi`, `/api/v2/coletor/cadastro`).
- 121 testes (`testes/test_robustez.py` novo).

## 2.0.0-alfa.7 — correção do .exe da alfa.6 (app 2.0.0-alfa.7 · firmwares sem mudança)

- **O `.exe` da alfa.6 não abria** (`ModuleNotFoundError: getpass`): as
  ferramentas entram no `.exe` como arquivos soltos e o PyInstaller não viu o
  `import getpass` da ferramenta de provisionamento. Agora ela só importa
  `getpass`/`argparse` quando roda pelo terminal, o gerador declara esses
  módulos (`--hidden-import`) e um teste confere, a cada execução, que todo
  módulo da biblioteca padrão importado no topo das ferramentas do `.exe`
  está garantido no pacote. A VPS não foi afetada (roda o código-fonte).

## 2.0.0-alfa.6 — Coletor Individual preparado pelo painel e firmware pelo Wi-Fi (app 2.0.0-alfa.6 · firmware do Coletor Individual 4.0.0-alfa.3 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

- **Sem terminal depois de gravar o firmware**: Configurações → Máquinas →
  Coletores → **"+ Novo coletor (USB)"** (só no computador da fábrica, onde a
  placa está na USB). Procura as portas, lê a placa (etiqueta, firmware),
  grava rede Wi-Fi + servidor (sugerido: o próprio endereço, com a porta em
  que atende) + chave do aparelho + hora, e já sai **adotada** no setor e
  na máquina escolhidos (a máquina é cadastrada se faltar). A rede pode ficar
  guardada neste computador (a senha nunca volta para o painel nem vai para
  a VPS). Recusa se a leitura do Coletor Coletivo estiver ligada pelo cabo
  (abrir uma porta USB reinicia a placa ligada nela). Rota `/coletores/usb`.
- **Atualização do firmware pelo Wi-Fi** (Coletor Individual 4.0.0-alfa.3 ou
  mais novo): envia-se o `.bin` uma vez pelo painel ("Enviar firmware") —
  o servidor confere que é o firmware do Coletor Individual e lê a versão de
  dentro do arquivo — e "Atualizar firmware" (um) ou "Atualizar todos" (os
  que estão em outra versão). O aparelho baixa do próprio servidor local,
  **confere o SHA-256 antes de ativar** (diferente = descarta e segue na
  versão atual) e reinicia; o resultado vai na saúde ("última
  atualização"). Rotas `/coletores/firmware` e `/coletores/firmware.bin`.
  Sem ondas/canário nem volta automática ainda.
- O servidor de teste em outra porta passou a sugerir o próprio endereço
  (antes sugeria a porta 80, a do painel de produção).
- `ferramentas/provisionar_coletor.py` entra no `.exe` e no pacote da VPS.
- 106 testes.

## 2.0.0-alfa.5 — primeira bancada com ESP32 real (app 2.0.0-alfa.5 · firmware do Coletor Individual 4.0.0-alfa.2 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

- **Primeiro Coletor Individual de verdade** (ESP32-D0WD-V3, USB CH9102,
  CI-D9D2BC) testado contra um servidor de teste (banco temporário):
  firmware gravado, provisionado, aparece como "novo", adotado pelo painel,
  ciclos do contato físico chegando em até 2 s com a hora do servidor, sem
  perda nem duplicação, memória liberada só depois da confirmação,
  "Identificar" funcionando. Detalhes em `docs/progresso-2.0.md`.
- **Firmware 4.0.0-alfa.2: entrada da máquina no GPIO 4 (D4)** (era o 16 —
  escolha do usuário). Outros pinos bons: 13, 14, 25, 26, 27, 32, 33.
- `provisionar_coletor.py`: confere a porta USB **antes** de pedir a senha e,
  se não conseguir abrir, explica (cabo, outra porta, monitor serial aberto)
  e lista as portas encontradas — antes era um erro técnico.
- O IP do coletor aparece como `192.168.15.7` (antes, `::ffff:192.168.15.7`).

## 2.0.0-alfa.4 — estado ao vivo dos Coletores Individuais no painel (app 2.0.0-alfa.4 · firmware 4.0.0-alfa.1 e 3.2, programa remoto 1.2.0, sem mudança)

- **Correção**: nos setores de Coletores Individuais, os cartões mostravam
  "Pausada" (ou "Sem sinal") e "Ligadas agora" ficava vazio — o `/ao-vivo`
  usava a situação da leitura do **Coletor Coletivo** para todos os setores.
  Agora só o setor do Coletor Coletivo depende dela; nos outros, cada máquina
  mostra Ligada / Parada / Sem sinal pelo último contato do aparelho dela.
  Vale no notebook e na VPS.
- Conferido de ponta a ponta com 3 coletores simulados (protocolo real,
  banco temporário): adoção pela rota, ciclos sem perda nem duplicação,
  cartões e linha do tempo no navegador.

## 2.0.0-alfa.3 — Coletor Individual (firmware 4.0), tela de Coletores e aba Setores e máquinas (app 2.0.0-alfa.3 · firmware 4.0.0-alfa.1 novo · firmware 3.2 e programa remoto 1.2.0, sem mudança)

Não liberada (produção na 1.7.5). A VPS e o notebook estão com a alfa.2
(deploy de teste de 30/11/2026); esta é a próxima.

- **Nomes dos dois tipos de coleta**: **Coletor Coletivo** (um ESP32 com
  várias máquinas ligadas por fio — as Enfestadeiras, firmware 3.2) e
  **Coletor Individual** (um ESP32 em cada máquina — firmware 4.0). No
  código continuam `multi` e `unitario`.
- **Firmware 4.0 do Coletor Individual** (`firmware/coletor_individual/`,
  sketch novo; o 3.2 não muda): 1 entrada (GPIO 16), RTC DS3231, flash
  circular de 20 mil ciclos (formato do 3.x), envio por push ao servidor
  local com assinatura HMAC por aparelho, apaga só até o `ack_ate`, acerta o
  relógio pela hora do servidor, espera dobrando com atraso aleatório,
  entra no AP de melhor sinal (e troca com sinal fraco por 2 min ou 3 falhas),
  rede de socorro `COLETOR-xxxxxx` (botão BOOT 5 s ou 10 min sem rede, com
  página de situação e configuração), comandos `identificar` (LED pisca
  30 s) e `reiniciar`, saúde com `resets_1h`. Compila no núcleo 3.3.12
  (80% da flash). **Ainda sem teste em bancada.**
- **Provisionamento pela USB** (`ferramentas/provisionar_coletor.py`):
  grava rede dedicada, servidor, a chave própria do aparelho (a mestra
  nunca vai para ele) e a hora; confere o STATUS e imprime a etiqueta
  `CI-xxxxxx`. Registro em `distribuir/coletores_provisionados.csv` (sem
  segredos). Testado contra um aparelho falso.
- **Comandos para o Coletor Individual**: `POST /dispositivos`
  `{acao: identificar|reiniciar}`; vão na resposta do próximo envio do
  aparelho (expiram em 2 min). O Coletor Coletivo (3.x) não aceita.
- **Painel → Configurações → Máquinas → Coletores**: lista agrupada (novos,
  em uso, reservas, bloqueados) com sinal, AP, IP, memória e último contato;
  alertas (repetidor fora, sem sinal, sinal fraco...); adotar (setor +
  máquina + apelido), trocar, liberar, identificar, reiniciar, bloquear.
  Somente leitura na VPS. O cartão do 3.2 virou "Coletor Coletivo (ESP32)".
- **Configurações → Máquinas** (aba nova, junta tudo o que é de máquina: Setores e máquinas, Coletores e o Coletor Coletivo; a aba Sistema fica só com "Sobre"): clicar num setor abre as
  máquinas dele — nome, produção (m/h), coletor ligado a cada uma e a meta de
  rendimento do setor; **+ Máquina** e **Remover**. Remover não apaga nada
  (coluna nova `maquinas.ativa`, só aditiva): a máquina sai da tela, o
  histórico fica guardado e readicionar o mesmo número traz de volta; o
  número de uma removida não é reaproveitado. Recusado no Coletor Coletivo
  (entradas fixas) e em máquina com Coletor Individual em uso. A remoção
  sincroniza com a VPS (item `maquina:N` com `"ativa": false`; a VPS alfa.2
  ainda não entende — precisa da alfa.3). Sai da aba Produção o cartão
  "Máquinas e meta".
- **Correção**: o cadastro marcava o Coletor Coletivo como "sem sinal" com ele
  no ar (o contato só era registrado quando chegava ciclo novo). Agora conta
  a cada leitura e guarda IP, sinal e AP.
- Alertas de comunicação com o nome do setor (antes, o identificador).
- **Correção (sincronização com a VPS, desde a alfa.1)**: o notebook nunca
  guardava a revisão da VPS depois de uma troca (as duas linhas finais de
  `_aplicar_resposta` tinham ido parar depois de um `return`), então toda
  troca era tratada como a primeira — reenviava a configuração inteira a cada
  15 s e aceitava de volta o que a VPS tinha. Também a auditoria da VPS não
  era guardada no notebook.
- **Remoção protegida contra a VPS antiga**: uma VPS anterior à alfa.3 grava a
  máquina e descarta a remoção — e a devolvia ao notebook, que reativava a
  máquina (aconteceu em 30/11/2026 com a Máquina 11 do Jacquard). Agora a
  remoção daqui vale e fica pendente até a VPS ser atualizada. Testado
  contra a VPS alfa.2 de verdade (código do commit `caa7c87`) e a alfa.3.
- O botão "+ Máquina" saiu da linha do setor: fica dentro das máquinas abertas.
- 104 testes.

## 2.0.0-alfa.2 — fase 2 em andamento: atualização incremental e cadastro de dispositivos (app 2.0.0-alfa.2 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

Não liberada (produção na 1.7.5). A alfa.1 não chegou a ser instalada: o
próximo deploy de teste já leva esta.

- **Painel baixa só os ciclos novos**: o `/dados` informa o maior id
  entregue (cabeçalho `X-Ultimo-Id`) e aceita `apos=<id>` (só os ciclos
  depois dele, pelo índice `setor+id`). Depois da primeira carga, o painel
  pede só os novos e acrescenta; a cada 10 min (ou ao voltar à aba) faz uma
  carga completa, que cobre o raro ciclo antigo que ganha a hora real
  depois. Vale para todos os setores; servidor antigo (sem o cabeçalho) =
  cargas completas, como antes.
- Teste de volume (1,8 milhão de ciclos): só os novos em 0,001 s (1,9 KB),
  contra ~1 s e 2,9 MB da janela de 16 dias a cada ciclo novo.
- **Cadastro de dispositivos** (tabelas `dispositivos` e
  `dispositivo_atribuicoes`, só aditivas; regras em
  `ferramentas/dispositivos.py`): aparelho novo aparece no primeiro contato;
  adotar (setor + máquina, uma máquina = um aparelho ativo), trocar o
  queimado pelo reserva, liberar, bloquear/desbloquear, apelido; histórico de
  atribuições. Rotas `GET /dispositivos` (com "sem sinal" calculado) e
  `POST /dispositivos` (só no computador da fábrica; adotar numa máquina
  nova a cadastra no setor pela configuração, que sincroniza com a VPS).
- O **ESP32 multi das Enfestadeiras** entra sozinho no cadastro (ativo, no
  setor dele) a cada contato — na leitura pelo Wi-Fi e no envio direto à
  VPS —, reconhecido pela série (a parte do MAC já mudou entre versões).
  Protegido para nunca parar a leitura.
- Setor com aparelho (atual ou no histórico) só pode ser desativado.
- **`POST /api/v2/coletor`** (só no servidor local; a VPS responde 404):
  o recebimento por push dos coletores de 1 por máquina. Assinatura
  HMAC-SHA256 com chave **por aparelho** (derivada da `COLETOR_CHAVE_MESTRA`),
  anti-replay de ±120 s (a recusa por relógio devolve a hora certa),
  bloqueado = recusado, não adotado = nada gravado (`ack_ate: 0`, os ciclos
  ficam no ESP32), adotado = grava com o setor e a máquina do cadastro e
  confirma (`ack_ate`) só depois de gravar. Reenvio não duplica. Código em
  `ferramentas/receptor_push.py`.
- **Simulador de coletores** (`ferramentas/simulador_coletores.py`): N
  ESP32 virtuais com o protocolo real, banco temporário, com queda de metade
  da rede, reinícios e relógio errado. 50 aparelhos por 3 min: nenhum ciclo
  perdido nem duplicado, resposta mediana de 5,6 ms (p95 34 ms); 200
  aparelhos também sem perda. Versão curta entra nos testes.
- **Alertas de comunicação** em `GET /dispositivos`: repetidor fora (todos
  os aparelhos de um AP sem sinal juntos, um alerta só), sem sinal, sinal
  fraco, memória do coletor enchendo, relógio inválido, reinícios demais e
  aparelho novo esperando adoção. A tela é da fase 4.
- `gerar_segredos.py` cria a `COLETOR_CHAVE_MESTRA` quando ela falta no
  `.env` e a põe só no `app/segredos_app.json` (nunca no firmware nem na
  VPS).

## 2.0.0-alfa.1 — fase 1 da 2.0: vários setores (app 2.0.0-alfa.1 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

Plano em `docs/plano-2.0.md`, andamento em `docs/progresso-2.0.md`. **Não
liberada**: produção continua na 1.7.5. É a versão do primeiro deploy de
teste (VPS primeiro, só com o OK do usuário; passo a passo em
`vps/CLAUDE_VPS.md`).

- **Convivência com a 1.7.5 testada nos dois sentidos** (código da tag
  `v1.7.5` em processo separado): notebook 2.0 × VPS 1.7.5, VPS 2.0 ×
  notebook 1.7.5 e a volta para a 1.7.5 abrindo um banco que já passou pela
  2.0.
- O `ping` da VPS responde `"versao"` só com números (`"2.0.0"`) e a versão
  inteira em `"versaoCompleta"`: o notebook 1.7.x lê a versão com `int()` e,
  com o `-alfa.1`, acharia que a VPS é antiga. O notebook 2.0 também passa a
  aceitar sufixo. O gerador do `.exe` aceita sufixo no nome
  (`PainelProducaoSantex-2.0.0-alfa.1.exe`).
- Ao abrir, o banco confere se o `resumo_dia` conta os mesmos ciclos da
  tabela e recalcula se não (caso de alguém voltar para a 1.7.x, que grava
  ciclos sem manter o resumo, e subir a 2.0 de novo).

- **Cadastro de setores** no banco (tabela `setores`): criar, renomear,
  ordenar, desativar e apagar (só setor sem dados). As Enfestadeiras entram
  sozinhas no cadastro, com todo o histórico. Rotas `GET/POST /setores`;
  `/dados`, `/ao-vivo` e `/config` por setor.
- **Sincronização com a VPS por setor**: configuração (chaves `setor/item`
  para os setores novos; as Enfestadeiras no formato da 1.x), cadastro de
  setores, histórico e estado ao vivo de todos os setores.
- **Cadastro de setores convergente**: quando um lado mantém um setor com
  dados que faltava na lista recebida, a lista dele volta para o outro lado
  (antes os dois ficavam diferentes sem aviso).
- **Painel: seletor de setor** no cabeçalho (só os ativos; lembra a escolha
  no aparelho; `?setor=` no endereço abre direto, até um setor desativado).
  Trocar de setor recarrega máquinas, configuração, dados e estado ao vivo, e
  descarta respostas atrasadas do setor anterior. `/dados` passou a pedir o
  setor.
- **Configurações → Produção → Setores**: criar (com quantas máquinas),
  renomear, mudar a ordem, desativar/reativar, apagar (só sem dados) e
  “+ Máquina”. Somente leitura sem permissão de edição. Código novo em
  `painel/js/setores.js`.
- Servidor: só `/dados`, `/ao-vivo` e `/config` consultam o cadastro de
  setores; `GET /setores` informa máquinas e se há dados por setor.
- **Resumo por dia** (tabela `resumo_dia`, só aditiva): ciclos e tempo
  ligado por setor, máquina e dia, mantido na mesma transação de cada ciclo
  gravado (inclusive quando um ciclo sem hora ganha a hora real) e
  recalculável (`recalcular_resumo`). Calculado sozinho na primeira abertura
  de um banco da 1.x. Índice novo `ciclos(setor, gravado_em)`.
- **Consultas por período**: `GET /api/v2/ciclos?setor=&de=&ate=&maquinas=`
  (CSV no formato do `/dados`, ou `formato=json`; até 400 dias) e
  `GET /api/v2/resumo?setor=&de=&ate=&agrupar=dia|maquina|dia_maquina`
  (até ~10 anos). `/dados` aceita `desde=AAAA-MM-DD` (ETag própria).
- **Painel, setores novos**: carrega só uma janela de dias (14, mais 2 de
  folga), que cresce sozinha quando um período mais antigo é pedido (barra
  de período, séries do Desempenho, histórico de paradas, relatórios — que
  esperam os dados antes de gerar —, períodos sem produção). As
  Enfestadeiras continuam com o histórico inteiro, como na 1.x.
- **Versão dos ciclos (ETag do `/dados`) sem `COUNT(*)`**: de 1,7 s para
  0,01 s com 1,8 milhão de ciclos.
- `ferramentas/teste_volume.py`: 1 ano sintético de 50 máquinas num banco
  temporário, com os tempos de carga, gravação e consultas.
- Geradores: o `.exe` da fábrica e o pacote da VPS levam `setores.py` e
  `painel/js/` (sem isso, a 2.0 não abriria). Teste novo confere os
  geradores, e outro roda o notebook 2.0 contra a VPS 1.7.5 da tag.

## 1.7.5 — Configurações em abas e histórico de notificações enxuto (app 1.7.5 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

- **Configurações em abas**: Produção (máquinas e meta, turnos/calendário/
  motivos, parada longa) · Alertas · Acesso remoto (senhas e aplicativo para
  Windows) · Aparência · Dados · Sistema (controlador e sobre). A última aba
  aberta fica lembrada neste aparelho; aba sem nada para mostrar (ex.:
  Sistema na VPS) some da barra; os atalhos (ex.: "Acesso remoto" do menu)
  abrem direto a aba certa. No celular a barra de abas rola na horizontal.
- **Configurar máquina pelo cartão** (Visão geral): engrenagem ao lado do
  histórico de paradas abre um popup com tudo da máquina — nome, produção
  (m/h), **cor** (padrão, 10 sugestões ou qualquer outra), situação Com/Sem
  produção e o histórico de paradas. A cor vale nos cartões, gráficos,
  linha do tempo e relatórios, e vai junto com a identidade visual para
  todos os aparelhos e a VPS (`extras.visual.cores`, sem mudança no banco).
- **Cartão da máquina só de leitura**: nada se edita mais direto no cartão
  — nome e produção por hora mudam pela engrenagem
  "Configurar máquina". A produção por hora (m/h) saiu do cartão. Cada
  campo mostra só o valor ao passar o mouse (sem cálculo nem explicação):
  horímetro (e o tempo sem produção), parado e rendimento ("X de Y"),
  produção (a produção por hora) e a meta. O checkbox
  "Produção" continua alternando Com/Sem produção com um clique.
- **Notificações no menu Configurações** (o sino saiu do cabeçalho): item
  "Notificações" no menu, com a contagem de novas no próprio item e no botão
  Configurações; a lista abre logo abaixo do botão, como antes.
- **Crédito "Desenvolvido por Marcelo Braga" um pouco mais visível** no
  rodapé da página: ícone `</>` discreto e o nome em negrito na cor da
  identidade.
- **Cabeçalho de Relatórios compacto**: uma linha — "Relatórios · Período e
  turno são escolhidos ao gerar" + Excel completo / PDF completo. Saíram o
  parágrafo de instruções, os chips de período/turno/setor (o período é
  escolhido ao gerar) e a faixa de aviso — a nota sobre refeição e paradas
  programadas ficou no ⓘ (passe o mouse ou toque).

- **Histórico de notificações enxuto**: avisos do painel só se
  duraram 2 min ou mais (antes, 15 s), só com a duração, e sem "paradas sem
  motivo"; do controlador, só problemas sérios (reinício por erro, ciclos
  perdidos/sobrescritos, RTC parou, memória baixa, firmware atualizado) — sem
  quedas/reconexões de Wi-Fi nem falhas passageiras de envio à nuvem; de
  configuração, uma linha por alteração por dia, sem "Histórico de
  configurações". O registro antigo deste aparelho passa pelo mesmo filtro.

## 1.7.4 — atualizar o firmware do controlador pelo painel (app 1.7.4 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

- **Diagnóstico do controlador → Atualizar firmware**: escolha o
  `coletor_coletivo.ino.bin` e clique em **Enviar e atualizar**. O
  aplicativo repassa o arquivo ao ESP32 (rota `/atualizar` do firmware 3.2)
  com a **senha do equipamento embutida no app** — nada para digitar —,
  espera o controlador reiniciar e mostra a versão antes → depois.
- A senha vem do `.env` (`AP_SENHA`) para o `app/segredos_app.json`
  (`ap_senha`), como a chave da API; `conexao.json` pode sobrepor com
  `senha_equipamento`. Depois de atualizar o app: `python
  ferramentas/gerar_segredos.py` e gerar o `.exe` de novo.
- Só no painel do próprio computador da fábrica (mesmas proteções das senhas
  guardadas: `localhost`, sem `Origin` de fora, sem CORS); escondido na VPS.
- Recusa antes de enviar: arquivo que não é firmware do ESP32 (`.merged.bin`,
  bootloader, partições) ou maior que a partição; uma atualização por vez.
- **Rodapé sem a pill "✏ Edição remota"**: quem entra pela internet com a
  senha de edição não vê mais esse aviso (desnecessário); a pill de
  "somente leitura" continua para quem só visualiza.
- **Avisos do rodapé curtos e diretos** (não quebram mais no celular): só
  o título, sem a frase de explicação — "Enfestadeira 1 parada 12 min",
  "2 máquinas paradas", "3 paradas sem motivo", "Leitura pausada", "Sem dados
  do controlador", "Sem sinal das máquinas". A explicação continua no tooltip
  e no sino de notificações; o texto longo é cortado com "…" se não couber.
- 1 teste novo (45), com um ESP32 simulado.

## 1.7.3 — RTC DS1302 como alternativa ao DS3231 (app 1.7.3 · firmware 3.2 · programa remoto 1.2.0, sem mudança)

- **Firmware 3.2 aceita o RTC DS1302** (o DS3231 instalado parou de
  responder no I2C): CLK→GPIO 25, DAT→GPIO 26, RST→GPIO 27, VCC 3,3 V.
  Detecção automática — DS3231 no I2C tem preferência, depois o DS1302 —
  repetida a cada 30 s: trocar de módulo não exige regravar. Protocolo de 3
  fios no próprio firmware (sem biblioteca); presença confirmada gravando e
  relendo a RAM do chip; o bit CH (relógio parado) faz o papel do OSF.
- Página do controlador, `/info` (`rtc_modelo`), comando `S` pela Serial e
  diagnóstico do painel mostram qual RTC está em uso; o aviso de "RTC não
  responde" lista os pinos dos dois modelos.
- O firmware 3.2 ainda não foi gravado no ESP32 — sai com a correção da hora
  na VPS, a atualização pelo Wi-Fi e o DS1302 de uma vez (pela USB).

## 1.7.2 — senhas do acesso remoto guardadas no notebook (app 1.7.2 · firmware 3.2 e programa remoto 1.2.0, sem mudança)

- **Senhas guardadas neste computador** (Configurações → Acesso remoto): o
  computador da fábrica guarda o texto das senhas de visualização e de edição
  definidas nele, com **Mostrar** e **Copiar** — esqueceu, consulta aqui em vez
  de criar outra. A VPS continua só com o hash; o texto nunca é sincronizado.
- Só aparecem no painel do próprio computador da fábrica: recusadas na VPS,
  em aparelhos da rede (mesmo com o PIN) e para sites abertos no navegador
  deste PC (exige `localhost`, sem `Origin` de fora, resposta sem CORS).
- Senha definida antes da 1.7.2 ou trocada pela internet (só o hash chega ao
  notebook) aparece como "não conhecida aqui": digitando a senha em vigor em
  **Guardar**, ela é conferida com o hash e passa a aparecer.
- **`ferramentas/acesso_vps.py`**: consulta o painel da VPS (só GET) com a
  senha guardada, sem imprimi-la — para o Claude Code conferir o que a VPS
  mostra (`python ferramentas/acesso_vps.py /status`).
- **Reenvio da hora só para VPS que sabe completar**: o reenvio único do
  histórico (1.7.1) agora espera o `ping` da VPS responder 1.7.1 ou mais nova
  (confere a cada 10 min). O app 1.7.1 podia gastar o reenvio numa VPS ainda
  antiga, sem corrigir nada — por isso a 1.7.2 reenvia mais uma vez (sem
  duplicar).
- **Versão no nome do `.exe` da fábrica**: `gerar/exe_fabrica.py` gera
  `distribuir\PainelProducaoSantex-1.7.2.exe` (lida do `APP_VERSAO`). A pasta
  de dados continua `%APPDATA%\PainelProducaoSantex\` — nada muda nos dados.
  Atalho de início automático aponta para um arquivo: ao trocar de versão,
  refaça com `ferramentas\instalar_inicio_automatico.ps1 "<novo .exe>"`.
- 1 teste novo (44).

## 1.7.1 — VPS com a hora certa quando o ESP32 envia sem hora (app 1.7.1 · firmware 3.2 · programa remoto 1.2.0, sem mudança)

Diagnóstico que motivou (23/11/2026): o ESP32 reiniciou por panic no dia
anterior e, com o RTC fora (SDA sem pull-up), ficou sem hora; o repetidor não
repassava a internet. Às 08:12:02 a rede voltou e o ESP32 mandou para a VPS
os 55 ciclos da manhã (07:06–08:11) **sem hora**, 1 s antes de o notebook
acertar o relógio (08:12:03). A VPS os guardou como `SEM_HORA` (fora dos dias
e turnos) e depois ignorou a versão com hora que o notebook enviou, por já ter
o ciclo. O notebook estava certo; a VPS ficou sem ~1 h 10 min de produção.

- **O notebook corrige a VPS**: quando chega um ciclo que a VPS (ou o
  notebook) tem gravado `SEM_HORA` e a nova versão tem hora, a hora é
  completada (início, fim, obs e hora de registro). Só nesse caso, e só se
  máquina, ciclo e duração baterem; ciclo com hora nunca é alterado.
- **Reenvio único do histórico**: o app 1.7.1 manda o histórico inteiro para
  a VPS uma vez (sem duplicar) — corrige os ciclos de 23/11 e qualquer outro
  que tenha chegado sem hora enquanto o notebook tinha a hora certa.
- **Firmware 3.2**: o envio direto para a VPS espera o acerto do relógio (PC
  ou internet) antes de mandar ciclos deste boot ainda sem hora — eles vão
  depois, já com a hora real. Ciclos sem hora de um boot anterior (não há mais
  como calcular) seguem como antes, para não travar a fila.
- **Firmware 3.2 — atualização pelo Wi-Fi (OTA)**: página
  `http://<ip do controlador>/atualizar` (link no fim da página do ESP32),
  pela rede própria (192.168.4.1) ou pela rede da empresa/repetidor. Pede a
  senha do equipamento, conferida antes de gravar; aceita só o
  `coletor_coletivo.ino.bin` (Arduino IDE → Sketch → Exportar
  binário compilado). Grava na outra partição de aplicativo: ciclos e
  configuração são mantidos e, se o envio cair, o firmware atual continua.
  **A gravação do 3.2 ainda é pela USB**; a partir dele, as próximas vão
  pelo Wi-Fi.
- 2 testes novos (43).

## 1.7.0 — notebook como segunda fonte da VPS e firmware 3.1 (app 1.7.0 · firmware 3.1 · programa remoto 1.2.0, sem mudança)

Diagnóstico que motivou: o ESP32 falha por períodos ao enviar direto para a
VPS ("connection refused") enquanto o notebook, na mesma internet, alcança a
VPS 100% das vezes — o painel remoto ficava "Controlador sem enviar" e com o
estado das máquinas congelado. Agora o notebook cobre essas falhas.

- **Notebook repassa o estado ao vivo**: junto do histórico de ciclos, o app
  da fábrica manda para a VPS o estado das máquinas que ele lê do ESP32 pela
  rede local (ligada/parada, desde quando, e há quantos segundos falou com o
  ESP32). A VPS **só aplica se for mais novo** que o último envio direto do
  ESP32 — o ESP32 continua a fonte principal.
- Quando a VPS responde que o ESP32 está sem enviar direto, o notebook passa
  a mandar **a cada 5 s** (estado e ciclos novos); com o ESP32 em dia, a cada
  15 s como antes.
- **Status com as duas fontes** (`fonte`: `esp`, `notebook` ou nenhuma):
  "Controlador enviando", **"Via computador da fábrica"** (com aviso de que o
  controlador não envia direto desde X) ou "Controlador sem enviar" (nem um
  nem outro). O painel do notebook avisa quando ele está repassando.
- Compatível nos dois sentidos: VPS antiga ignora o campo novo; notebook
  antigo continua como antes. O banco não muda (só o arquivo de status da
  VPS ganha campos). Precisa do app aberto no notebook.
- **Aviso do rodapé com ×**: fecha o aviso; ele só volta se a situação
  mudar (outra máquina parada, outro tipo de aviso).
- **Notificações no sino** (menu superior, ao lado do relógio): bandeja com
  tudo o que foi avisado, por dia, com filtros Painel / Controlador /
  Configuração; o número no sino conta os avisos importantes que chegaram
  desde a última abertura — avisos do painel com
  início e duração (registrados neste aparelho; passageiros de menos de 15 s
  ficam fora), eventos do controlador (quedas de rede, envio para a nuvem,
  reinícios — no computador da fábrica) e alterações/avisos de configuração.
- 2 testes novos (41).
- **Firmware 3.1** (regravar o ESP32 pela USB; ciclos e configuração na flash
  são mantidos): conexão HTTPS com a VPS reaproveitada (keep-alive, sem
  handshake TLS a cada 10 s), erro real do TLS em `nuvem_erro`, espera máxima
  de 1 min entre tentativas (era 5 min) e a reconexão "PC sem contato" não
  derruba mais o Wi-Fi quando o envio para a VPS está em dia. `/info` ganhou
  `nuvem_envios_ok`, `nuvem_falhas` e `nuvem_conexoes_novas`. Detalhes em
  `docs/firmware.md`.


## 1.6.0 — histórico de paradas e parada registrada (app 1.6.0 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel mudou: na VPS basta o `git pull`; no notebook, `.exe` novo.
Atualize os dois juntos: uma versão anterior trataria a parada registrada
como "Sem produção" comum (mesma conta, mas poderia encerrá-la pela volta
automática).

- **Histórico de paradas por máquina**: ícone de relógio no cabeçalho do
  cartão (Visão geral, logo depois da pill de produção m/h) abre "Paradas — Máquina X", separado por dia, com
  horário, duração e motivo: paradas longas (acima de 30 min dentro do
  turno, fora dos intervalos — motivo e "Registrar" na linha), paradas
  programadas do calendário do setor, paradas registradas e períodos Sem
  produção. As pausas normais entre os ciclos não aparecem. Setas
  ‹ › trocam o dia/semana/mês sem mexer no filtro da tela.
- **Registrar parada (retroativa)**: "+ Registrar parada" (data, das, até,
  motivo do cadastro de motivos, observação) ou "Registrar" numa parada
  longa. O tempo sai do disponível, do parado, da meta e do rendimento da
  máquina — como um intervalo do turno, só dela. Até 60 dias para trás e
  24 h por registro; não pode ser no futuro nem sobrepor outro registro ou
  período Sem produção; avisa se a máquina ficou ligada no horário (esse
  tempo deixaria de contar como produção). Apagar devolve o tempo.
- **Parada longa configurável** (Configurações → card "Parada longa", 10 a
  240 min; padrão 30): vale para todos os aparelhos (guardado nos motivos de
  parada, `longaMin`, sincroniza com a VPS). Usado no histórico de paradas,
  no aviso de paradas longas sem motivo e nas faixas dos relatórios
  (até 5 min · 5 min a X · acima de X).
- Guardado junto dos períodos Sem produção (`extras:semProducao`, item com
  `tipo: "parada"`), então sincroniza com a VPS e entra na auditoria; na
  linha do tempo aparece como "parada registrada".


## 1.5.2 — filtros fixos e aviso no rodapé (app 1.5.2 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel mudou: na VPS basta o `git pull`; no notebook, `.exe` novo.

- **Barra de filtros fixa e compacta**: fica presa logo abaixo do menu
  superior ao rolar (o período e o turno filtrados estão sempre à vista) e
  ocupa uma linha só no computador, com controles de bom tamanho. Só filtros: setor, Dia/Semana/
  Mês/Ano, data com o dia da semana e "· hoje", turno e "Voltar para hoje".
  Fora do período atual, a data fica na cor da marca; turno escolhido
  também. Saíram os chips "Exibindo" (repetiam a data e o turno).
- **Aviso de destaque no rodapé**: selo de uma linha no centro da barra de
  status (ícone, título e detalhe), aproveitando a largura; o nome da
  máquina vem entre aspas ("Enfestadeira 2" parada · 23 min).
- **Relatórios: janela "Gerar relatório"** — Visualizar, Excel e PDF (e os
  "completos") abrem antes uma janela com o período (Dia/Semana/Mês/Ano,
  atalhos como Hoje, Ontem, Semana passada, Mês passado; setas e calendário)
  e o turno, já com o filtro atual, mais o resumo do que vai sair (período,
  turno e quantos ciclos; avisa se ficaria vazio). Ao confirmar, o filtro
  também passa para a barra de filtros. Os cartões não ficam mais
  desativados.


## 1.5.1 — alerta de máquina parada mais discreto (app 1.5.1 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel mudou: na VPS basta o `git pull`; no notebook, `.exe` novo.

- **Visão geral**: saiu a faixa vermelha "Máquina parada" do topo, que
  repetia o aviso de destaque da barra de filtros (este continua, um aviso
  por vez). O cartão da máquina em alerta não pulsa mais: fica só com a borda
  vermelha fina e o selo "⚠ Parada 23 min". O aviso de destaque ficou em
  uma linha só ("Enfestadeira 2 parada · 23 min" / "2 máquinas paradas",
  detalhes no tooltip).


## 1.5.0 — máquinas Com produção / Sem produção (app 1.5.0 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel e a sincronização mudaram: na VPS, `git pull` (precisa da 1.5.0 lá
para os períodos irem e voltarem); no notebook, `.exe` novo. Banco: nenhuma
tabela nova — os períodos são uma chave nova (`semProducao`) em `config_extra`,
por setor.

- **Checkbox "Produção" em cada máquina** (cabeçalho do cartão da Visão geral
  e Turnos e calendário → Máquinas sem produção), com **"Sem produção desde"**
  (retroativo, até 14 dias; avisa se a máquina já trabalhou o bastante depois
  do horário e não deixa cair dentro de um período anterior), motivo (sem
  pedido, manutenção, ajuste, falta de operador, outro) e observação.
- Enquanto "Sem produção": o **horímetro continua** (o cartão mostra todo o
  tempo ligado), mas o período **sai do disponível, do parado, do
  rendimento, da meta, da produção, das paradas, da disciplina de turno e dos
  alertas** (como um intervalo, só daquela máquina). Máquina sem produção o
  período todo fica fora das médias. Cartão tracejado com a legenda "Volta à
  produção após 30 min rodando · x/30", faixa listrada na linha do tempo,
  quadrado listrado em "Ligadas agora" e estado próprio no Modo TV.
- **Volta automática**: quando a máquina trabalha **30 min seguidos, com
  pausas de até 10 min entre os ciclos** (os dois configuráveis), volta
  sozinha para Com produção **a partir do começo desse trabalho** — ciclos
  soltos de teste/ajuste não bastam. (Regra escolhida pelos dados reais: as
  enfestadeiras trabalham em ciclos curtos e ficam 12–32 min ligadas por hora
  produzindo; em produção as sequências de trabalho passam de 55 min.) A
  volta é calculada dos próprios ciclos (notebook, VPS e relatórios chegam ao
  mesmo resultado, mesmo com ciclos atrasados) e o computador da fábrica a
  grava no histórico.
- Histórico dos períodos (máquina, início, fim, duração, motivo, como voltou)
  com "Apagar" para marcações por engano; relatório "Tempo ligado e parado"
  ganha a coluna "Sem produção (fora)" e a lista dos períodos; o aviso dos
  relatórios cita os períodos sem produção.
- Cartão mais enxuto: estado ao vivo curto ("Ligada 12 min", "Parada 3 min",
  "Sem sinal", "Pausada", "⚠ Parada 23 min" com alerta; o detalhe no
  tooltip); a taxa (m/h) desceu para a linha do estado e o checkbox Produção
  subiu para o cabeçalho.
- **Modo TV redesenhado** para ficar aberto o dia todo: segue o tema claro/
  escuro da plataforma; logo, setor, turno atual com barra de progresso e
  "faltam…", relógio grande; indicadores do dia (rendimento com anel,
  produção, ligadas agora, paradas); cartão grande por máquina com estado e
  tempo, anel de rendimento contra a meta, ligada/parada/produção/ciclos de
  hoje e a linha do tempo do turno; cores de estado (ligada, parada, alerta,
  sem produção, sem sinal); atualiza sem piscar, esconde o cursor parado,
  ajusta-se a telas pequenas e abre direto pelo endereço com `#tv`.
- **Página Configurações** (⚙ → Configurações): máquinas e meta, atalho para
  Turnos e calendário, **alerta de máquina parada** e **acesso remoto** como
  cartões (antes eram popups), **dados** (importar CSV, backup, relatórios),
  aparência (identidade visual, Modo TV, tema), controlador, aplicativo para
  Windows e "sobre". O menu ⚙ ficou com Configurações, Turnos e calendário,
  Modo TV, Tema escuro e Sair.
- Sai o aviso "Meta do turno em risco" (não há uma meta única do setor).
- 39 testes (períodos sem produção no banco e na sincronização).


## 1.4.0 — Central de relatórios, Excel e PDF (app 1.4.0 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel mudou: na VPS basta o `git pull`; quem usa o programa remoto recebe
ao reabrir; no notebook, `.exe` novo. Banco e sincronização sem mudança.

- **Nova aba Relatórios** (ao lado de Desempenho): a central de relatórios do
  painel. Nove relatórios, todos seguindo o período e o turno da barra de
  filtros, cada um com **Visualizar** (na tela), **Excel** e **PDF**:
  Resumo executivo, Produção diária, Tempo ligado e parado (por dia e
  máquina, com totais e rendimento), Rendimento diário, Produção por turno,
  Paradas, Motivos de parada, Disciplina de turno e Ciclos registrados.
  **Excel completo** e **PDF completo** juntam todos num arquivo só.
- **Excel formatado** (ExcelJS): faixa de título na cor do relatório,
  indicadores, cabeçalho escuro, linhas alternadas, total destacado, valores
  numéricos de verdade (durações em [h]:mm, %, metros, datas), destaque
  verde/vermelho, filtro automático e cabeçalho congelado nas listas, pronto
  para imprimir em paisagem.
- **PDF** (jsPDF + AutoTable): A4 paisagem com o logo, cartões de
  indicadores, tabelas com cabeçalho repetido em cada página e rodapé com
  número de página.
- Bibliotecas guardadas em `painel/assets` (funcionam sem internet na
  fábrica; carregadas só ao baixar): `exceljs.min.js` 4.4.0,
  `jspdf.umd.min.js` 2.5.1 e `jspdf.plugin.autotable.min.js` 3.8.4 (MIT).
- Aviso no topo dos relatórios de tempo (tela, Excel e PDF): intervalos de
  refeição e paradas programadas já estão descontados — não contam como
  disponível nem como parado (só "Ciclos registrados" mostra a duração bruta).
- "Tempo ligado e parado": tabela em blocos por dia — uma linha por máquina e
  "Total do dia" destacado (data e dia só na 1ª linha do bloco na tela/PDF;
  no Excel em todas, para filtrar); datas alinhadas à esquerda em todos.
- **Logo da empresa e ícone do navegador** (Identidade visual): enviar o logo
  (PNG/JPG/WebP, reduzido sozinho) e, opcionalmente, um ícone quadrado. O
  logo vale para o painel inteiro e todos os aparelhos (chave nova `logo` na
  configuração geral, sincronizada com a VPS) e aparece no topo do painel, na
  tela de abertura, na prévia, nos relatórios PDF e Excel, na tela de login
  da VPS e no programa remoto — o servidor passa a entregá-lo em
  `assets/logo.png`. Ícone da aba: o enviado (`assets/icone-empresa.png`) ou,
  sem ele, um quadrado montado a partir do logo. SVG não é aceito (poderia
  rodar script).
- **Gráficos nos relatórios** (na tela, no PDF e como imagem no Excel),
  desenhados pelo próprio painel: rendimento e ligada × parada por máquina
  (Resumo), produção por dia (Produção diária), ligado × parado por dia e por
  máquina (Tempo), linhas de rendimento com a meta (Rendimento diário),
  rendimento por turno (Produção por turno), tempo por faixa de duração e
  paradas por hora do dia (Paradas), tempo por motivo (Motivos), atraso e
  saída antecipada (Disciplina), ciclos por máquina e distribuição da duração
  (Ciclos).
- PDF: as páginas de continuação têm cabeçalho compacto com o logo, o nome do
  relatório e o período.
- Revisão dos cálculos: os totais batem entre os relatórios (tempo parado do
  Resumo = Tempo ligado e parado = paradas de 1 min ou mais + paradas curtas).
  Paradas ganhou a coluna "Intervalo descontado" (parada que atravessa o
  almoço: a duração já vem sem ele) e o indicador "Paradas curtas"; Rendimento
  diário usa o rendimento do período (ponderado pelo tempo de turno) no lugar
  da média simples dos dias; o Resumo não lista turnos sem nada no período.
- Nome dos arquivos diz o período (ex.: `paradas_semana_2026-11-15.pdf`,
  `resumo_executivo_2026-11.xlsx`) em vez da hora do download; durações abaixo
  de 1 min como "17s".
- O antigo "Relatório do período" do menu ⚙ foi substituído pela aba.
- Saiu o botão **Exportar Excel** da barra de filtros (planilha única sem
  formatação) e a biblioteca `xlsx.full.min.js`; os downloads ficam na aba
  Relatórios. No lugar, um **aviso de destaque** que só aparece quando há
  algo importante, um por vez e do mais urgente: máquina parada além do
  limite, dados sem atualizar no turno e paradas longas de hoje sem
  motivo. Clicar leva ao lugar certo.
- **Menu ⚙ Configurações** com rolagem: passava da altura da tela e os
  últimos itens ficavam inacessíveis; agora vai até o fim da janela e rola
  por dentro.


## 1.3.1 — sem o mapa de calor e o Pareto de motivos (app 1.3.1 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel mudou: na VPS basta o `git pull`; quem usa o programa remoto recebe
ao reabrir; no notebook, `.exe` novo.

- **Desempenho**: saíram o "Mapa de calor — ocupação por dia da semana e
  hora" e o "Paradas por motivo" (Pareto). A Disciplina de turno ocupa a linha
  inteira. O motivo de cada parada continua sendo marcado na linha do tempo e
  aparece no tooltip e no relatório do período (com o resumo por motivo).


## 1.3.0 — gestão: paradas com motivo, tendência, alerta, modo TV e relatório (app 1.3.0 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel e a sincronização mudaram: na VPS, `git pull` (precisa da 1.3.0 lá
para os motivos de parada irem e voltarem); quem usa o programa remoto recebe ao
reabrir; no notebook, `.exe` novo. Banco: nenhuma tabela nova — os motivos são
uma chave nova (`motivos`) em `config_extra`.

- **Produção em metros por hora (m/h)**: a taxa de cada máquina aparece e é
  digitada em m/h (cartões, ⚙ Máquinas, histórico, auditoria). Continua
  guardada em m/min (banco, sincronização e vigências antigas intactos):
  33 m/min = 1.980 m/h; digitar 2000 guarda 33,33 m/min.
- **Visão geral**
  - Indicadores do topo: **Tempo ligado**, **Tempo parado** (novo: média,
    total e maior parada), **Rendimento** (juntou "Rendimento médio" e
    "Progresso da meta": barra com risco da meta, % da meta cumprida,
    projeção para o fim do turno em andamento, comparação em pontos
    percentuais com o período anterior e minigráfico dos últimos
    períodos), **Produção estimada** e **Ligadas agora** (cada máquina num
    quadrado com o número: verde = ligada, vermelho = alerta, cinza =
    parada, tracejado = sem sinal). O KPI "Ciclos" virou texto no rodapé
    do Tempo ligado.
  - Saiu o gráfico "Comparativo de rendimento" (repetia o ranking e os
    cartões); o **Ranking** ocupa a linha inteira.
  - Linha do tempo: clicar numa parada marca o motivo; parada com motivo
    ganha um risco da cor do motivo; a faixa do turno avisa quando o dia
    usa um horário de uma configuração antiga.
- **Motivos de parada**: lista editável em Turnos e calendário (8
  sugestões: falta de material, troca de rolo, manutenção…); marcar pela
  linha do tempo, com observação; sincroniza com a
  VPS e entra na auditoria. Quem só visualiza não marca.
- **Desempenho**: **Evolução do rendimento** por máquina (dia a dia; no
  filtro Dia, os últimos 14 dias), **Paradas por motivo** (Pareto, com o
  quanto do tempo parado já tem motivo) e **Disciplina de turno** (atraso
  na 1ª partida e saída antecipada por máquina, médio e pior caso).
- **Alerta de máquina parada** (⚙ → Alerta de máquina parada, por
  aparelho): dentro do turno e fora dos intervalos, máquina parada além do
  limite (padrão 15 min) fica em vermelho no cartão, no topo da Visão geral
  e no Modo TV; bipe opcional.
- **Modo TV** (⚙ → Aparência): tela cheia para o chão de fábrica — estado
  de cada máquina, há quanto tempo, rendimento de hoje contra a meta.
- **Relatório do período** (⚙): indicadores, por máquina, maiores paradas
  com motivo e paradas por motivo, pronto para imprimir ou salvar em PDF.
- Saiu a lista "Maiores paradas" do Desempenho (a maior parada continua no
  indicador Tempo parado, na Análise de paradas e no relatório).
- Página "Produção por turno" (configuração) passa a se chamar **Turnos e
  calendário**.
- Tooltips dos gráficos abrem por toque no celular; período, data e turno
  vão no endereço (`#p=dia&d=2026-11-13&t=0`) para mandar o link de um dia.
- Cores com sentido fixo (ligado verde, parado vermelho, parada curta
  amarela, intervalo laranja).
- 37 testes (1 novo: motivos de parada no banco e na sincronização).


## 1.2.1 — linha do tempo com tempo parado (app 1.2.1 · firmware 3.0 e programa remoto 1.2.0, sem mudança)

Só o painel mudou: na VPS basta o `git pull`; quem usa o programa remoto
recebe ao reabrir (não precisa baixar outro `.exe`); no notebook, `.exe` novo.

- **Linha do tempo por máquina**: o tooltip de cada ciclo mostra o tempo
  ligado, a parada antes dele e os totais do período (ligada / parada); os
  trechos vazios (paradas) também têm tooltip, com horário e tempo parado
  (mesma regra da "Análise de paradas"); a faixa dos turnos mostra o nome e
  o horário de cada turno.


## 1.2.0 — edição remota (app 1.2.0 · firmware 3.0, sem mudança)

Quem está fora da empresa também altera a configuração de forma permanente,
sem precisar do computador da fábrica. Ver `docs/nuvem-vps.md`, "Edição remota".

- **Computador da fábrica = mestre**: nunca pede senha, pode tudo, define as
  senhas e liga/desliga a edição remota (⚙ Configurações → Acesso remoto).
- **Duas senhas na VPS**: visualização (só vê) e edição (vê e altera
  máquinas, metas, turnos, intervalos, calendário, vigências e cores). O
  papel vai no cookie assinado; trocar uma senha derruba só as sessões dela.
  Pela VPS, trocar senha exige redigitar a senha de edição atual.
- **Configuração nas duas mãos**: cada item tem revisão (tabela nova
  `config_rev`); o notebook troca com a VPS a cada 15 s
  (`POST /api/nuvem/config`, `"versao": 2`). Mesmo item alterado nos dois
  lados = vale o mais recente, e quem perdeu recebe aviso; itens diferentes
  nunca se perdem; edição offline sobe quando a internet volta.
- **Auditoria** (tabela nova `alteracoes`): quem, de onde (fábrica/internet +
  IP), quando e o quê — no popup Acesso remoto, "Últimas alterações".
- Painéis abertos se atualizam sozinhos quando outra pessoa altera
  ("Configuração atualizada por outro usuário").
- Segurança: CSRF (cabeçalho `X-Painel-Edicao` + origem), sem CORS na VPS,
  leitura do controlador/conexão nunca pela VPS, bloqueio por tentativas.
- Compatível nos dois sentidos: VPS 1.2.0 aceita o notebook 1.1.0 sem
  desfazer edições remotas; notebook 1.2.0 cai no envio antigo com VPS 1.1.0.
- **`Painel de Produção.exe`** (programa remoto): para os computadores de
  fora — só abre a VPS, sem chave nem banco; login guardado por 30 dias;
  ícone com a marca da Santex (o "S" na elipse vermelha do logo, nítido de
  16 a 256 px).
- **Download pelo painel da VPS**: link na tela de login, cartão "Painel no
  seu computador" (dispensável por 30 dias), item ⚙ Configurações →
  Aplicativo para Windows e janela com os passos de instalação (incluindo o
  aviso do SmartScreen). Só em computador com Windows, nunca no celular nem
  dentro do próprio programa. O arquivo vai versionado em `vps/app-remoto/`
  (atualizado só quando o programa muda) e o `vps/instalar.sh` o instala.
- **Downloads no aplicativo**: "Exportar Excel" e "Backup dos dados" não
  faziam nada no `.exe` (o pywebview cancelava todo download) — agora abrem
  "Salvar como" do Windows.
- **Estrutura reorganizada**: `deploy/` → `vps/` (instalador `vps/instalar.sh`);
  geradores em `gerar/` (`gerar.bat` com menu); todos os entregáveis em
  `distribuir/` (fora do git); código do programa remoto em `remoto/`.
- 34 testes (9 novos de edição remota com servidor real), teste ponta a
  ponta no navegador com a cópia do banco de produção e teste de
  estabilidade (painel da fábrica + editor remoto abertos juntos, sem loop).
- Revisão final antes da produção definitiva:
  - nome de turno escapado na tabela de ciclos (um nome malicioso salvo pela
    internet não executa nada no painel da fábrica);
  - bloqueio por senhas erradas usa o IP acrescentado pelo proxy (último do
    `X-Forwarded-For`): trocar o "IP" a cada tentativa não burla mais;
  - VPS envia `X-Frame-Options`/`frame-ancestors` (nenhum site embute o
    painel), `nosniff`, `Referrer-Policy` e HSTS;
  - VPS reinstalada ou restaurada de backup: o notebook percebe e reenvia a
    configuração (vence o que for mais recente);
  - auditoria com a hora real na primeira sincronização (antes aparecia 1970);
  - alterações feitas por aparelho da rede local com PIN aparecem como
    "rede local (IP)" na auditoria;
  - lista de IPs com senha errada não cresce sem limite.


## 1.1.0 — em desenvolvimento (app 1.1.0 · firmware 3.0)

Acesso remoto: quem está fora da rede da empresa vê o painel em
**https://santex.rexar.com.br**, com login e somente leitura. Ver
`docs/nuvem-vps.md`.

- **Firmware 3.0**: além de responder ao notebook, o ESP32 envia os ciclos e
  o estado das máquinas para a VPS por HTTPS (tarefa própria, a cada ~10 s),
  conferindo o certificado da Let's Encrypt. Só libera um ciclo da memória
  depois que a VPS **e** o notebook o receberam. Funciona com o notebook
  desligado; sem internet, guarda e envia depois.
- **Notebook** continua o fornecedor principal na empresa e envia a
  configuração (máquinas, metas, turnos, cores) para a VPS quando muda.
- **VPS**: o mesmo servidor em `PAINEL_MODO=nuvem` — recebe do ESP32 e do
  notebook com a `NUVEM_CHAVE`, sempre somente leitura, bloqueio após 10
  senhas erradas.
- **Histórico completo na VPS**: o notebook envia todos os ciclos que a VPS
  ainda não tem (lotes de 500; depois os novos a cada 30 s), sem duplicar o
  que o ESP32 manda direto (mesma chave: série + id). De hora em hora
  confere os totais e, se a VPS tiver perdido algo, reenvia tudo. Provado
  com a cópia do banco de produção: 4.215 ciclos em ~12 s, histórico da VPS
  idêntico ao do notebook. Rota `POST /api/nuvem/historico`.
- **Deploy pelo git na VPS**: `git pull --ff-only && sudo bash deploy/instalar_vps.sh`.
  `CLAUDE.md` na raiz (projeto + aponta para `deploy/CLAUDE_VPS.md` na VPS),
  com a seção "Deploy de uma atualização (git pull)" e as verificações.
- Chave certa nunca é bloqueada pelo limite de tentativas (erros de terceiros
  não travam o ESP32 nem o notebook).
- **Senha única do acesso remoto**, definida e trocada no notebook
  (⚙ Configurações → Acesso remoto). O notebook guarda só o hash (PBKDF2) e
  o envia para a VPS com a configuração; a VPS mostra uma tela de login só
  com senha e mantém a sessão por 30 dias. Trocar a senha desconecta todos.
  O hash nunca sai pelo `GET /config` (tabela `segredos` separada). Arquivos de
  instalação em `deploy/` (systemd + Caddy).
- **Painel**: na VPS mostra "Controlador enviando / sem enviar", quando a
  configuração chegou do notebook e esconde os controles da rede local; no
  notebook mostra se a configuração e os ciclos estão chegando à VPS.
- Notebook não baixa de novo o que já tem e pede a limpeza do ESP32 no
  máximo a cada 60 s enquanto a VPS não alcança.
- `deploy/empacotar_vps.ps1` monta o pacote da VPS (sem segredos, com quebra
  de linha Linux) e inclui `deploy/CLAUDE_VPS.md` como `CLAUDE.md`: o Claude
  Code roda a instalação na VPS seguindo esse roteiro.
- `POST /api/nuvem/ping`: confere a chave sem gravar nada (teste da instalação).
- Verificado: `santex.rexar.com.br` está com o proxy da Cloudflare ligado —
  precisa ficar "Somente DNS" para o ESP32 conseguir enviar.

## 1.0.0 — 17/11/2026 (app 1.0.0 · firmware 2.2)

Primeira versão para produção permanente.

### Desempenho
- `/dados` responde **304** (sem corpo) enquanto não chega ciclo novo e vai
  comprimido com gzip (204 KB → 42 KB). Antes o histórico inteiro era
  baixado e redesenhado a cada 5 s, por aparelho.
- Servidor atende várias requisições ao mesmo tempo (o diagnóstico do ESP32
  não trava mais o painel dos outros); painel com `Cache-Control: no-cache`.
- Painel não consulta nada com a janela minimizada e nunca sobrepõe consultas.

### Dados
- **Backup automático diário** do banco em `backup\` na raiz do projeto
  (14 dias + 1 por mês por 12 meses), fora do git e do `.exe`.
- Ciclos gravados sem relógio (`SEM_HORA`) não aparecem mais empilhados na
  hora do download — ficam no banco, contados à parte ("sem data/hora").
  Firmware 2.2 dá a hora real a esses ciclos quando o relógio é acertado no
  mesmo boot.
- Deduplicação pela série do ESP32 (o id do dispositivo mudou 2 vezes).
- Leitura pela USB reconecta sozinha se o cabo soltar.

### Segurança
- Outros aparelhos da rede abrem o painel em **somente leitura**; alteração
  remota só com PIN (`dados/seguranca.json`).
- ESP32 exige a `API_CHAVE` em `/limpar`, `/hora` e `/acao`. Chave
  divergente nunca impede o download dos ciclos (só a limpeza e o relógio).
- Nomes de máquina/turno escapados no HTML; firewall documentado só para
  redes Privada/Domínio; cópias antigas do painel fora do `.exe`.

### Painel
- **Meta em %** do tempo disponível de cada turno (antes: horas ligada/dia),
  convertida sem mudar a meta efetiva (8 h ÷ 14 h = 57,1%). Selo
  renomeado de "Meta/dia" para "Meta por turno".
- Faixa e linhas tracejadas dos **turnos** na Linha do tempo.
- Removido o gráfico "Tendência diária de rendimento" da página Desempenho.
- Aviso "⚠ N sem data/hora" do rodapé pode ser dispensado (×); volta sozinho
  só se surgirem ciclos sem hora novos ("1 sem data/hora (novos)").
- Versão no rodapé; aviso de backup e de chave no popover do controlador.
- Linha "Exibindo" mostra o dia da semana no período Dia
  ("Terça-feira, 17/11/2026 (hoje)").
- Rodapé: "Desenvolvido por Marcelo Braga" no lugar da dica de arrastar CSV
  (arrastar um CSV para a tela continua funcionando).
- Excel funciona **sem internet**: biblioteca SheetJS 0.18.5 incluída em
  `painel/assets/xlsx.full.min.js` (a internet fica só como reserva).

### Operação
- `ferramentas/instalar_inicio_automatico.ps1` (abrir com o Windows).
- `controle_leitura_server.py` passou a ser o mesmo servidor do app.
- Testes automáticos: `python -m unittest discover -s testes -v`.
