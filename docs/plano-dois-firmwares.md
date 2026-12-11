# Plano: os dois firmwares (Individual e Coletivo) com as mesmas funções no painel

Pedido do usuário (11/12/2026): na página Coletores, gravar, cadastrar,
atualizar e substituir precisam funcionar para os **dois tipos de coletor**.
O usuário escolhe qual firmware usar. Uma placa Coletiva danificada precisa
ser trocada com rapidez e segurança pelo painel. O sistema vai crescer: mais
Coletivos, mais Individuais e mais setores.

## 1. Situação na 2.0.0 (análise)

| Função | Coletor Individual | Coletor Coletivo |
|---|---|---|
| Gravar firmware pela USB | sim (painel, esptool) | **não**: o painel **recusa** a placa ("não pode ser gravada por aqui"); só o Arduino IDE |
| Configurar rede pela USB | sim (`SSID`/`SENHA` pela Serial) | **não**: o firmware não tem comando; só pela página dele (rede própria) ou o padrão do `.env` |
| Cadastrar no setor | adoção pelo painel (setor + máquina) | entra sozinho, **sempre nas Enfestadeiras** |
| Substituir placa danificada | "Substituir" na gravação (o antigo vira reserva) | **não existe**: placa nova = Arduino IDE e o painel "descobre" outra |
| Atualizar pelo Wi-Fi | ondas, com canário e volta automática | um botão (o firmware vem no app); `.bin` enviado na aba do Coletivo |
| Firmware dentro do app | 4 arquivos (USB e Wi-Fi) | só o programa (Wi-Fi) |
| Vários ao mesmo tempo | ~50 | **um só**: um leitor, um endereço, um setor fixo (`SETOR_PADRAO`) |
| VPS (envio direto) | setor pelo cadastro | **sempre as Enfestadeiras** |

Causa: o Coletivo nasceu na 1.x como **o** controlador das Enfestadeiras, e a
2.0 o encaixou no cadastro sem tirar essa suposição.

## 2. Objetivo

Um coletor é **um tipo** (Individual: 1 máquina; Coletivo: até 4) com o
**mesmo ciclo de vida** no painel:

1. **Gravar** pela USB: o usuário escolhe o firmware (ou o painel sugere pelo
   que leu da placa) e o painel grava.
2. **Preparar**: rede Wi-Fi do cadastro de redes, hora e, no Individual,
   servidor e chave.
3. **Cadastrar** num setor (Individual: setor + máquina; Coletivo: setor),
   com **substituir** quando o lugar já tem coletor.
4. **Atualizar** pelo Wi-Fi.
5. **Retirar**: reserva, bloquear, remover da lista.

## 3. Etapas

### Etapa 1 — lançada na 2.1.0 (11/12/2026)
- **Firmware Coletivo 3.4.0**: comandos pela Serial para o painel:
  - `STATUS` → `# STATUS {"dispositivo","firmware","rede","modo"}`;
  - `WIFI <ssid em hex> <senha em hex>` → grava a rede (modo AMBAS) e
    reinicia com segurança.
  - Os comandos de uma letra continuam (`X` nunca é mandado pelo painel). O
    3.3.0 ignora os novos (nenhum risco).
- **Firmware do Coletivo completo no app** (bootloader, partições,
  boot_app0 e programa) → grava pela USB como o Individual.
- **Gravar pela USB com escolha do firmware** (passo 1 do formulário):
  - "Coletor Individual (1 máquina)" ou "Coletor Coletivo (até 4)";
  - o painel sugere pelo que leu da placa;
  - trocar de tipo apaga a placa (com confirmação);
  - a mesma placa com versão velha é atualizada sem perder ciclos.
- **Preparar e cadastrar o Coletivo pela USB**: rede do cadastro de redes,
  hora, setor e nome. **Substituir**: o Coletivo antigo daquele setor vira
  reserva; o histórico fica.
- **O setor do Coletivo vem do cadastro**, não mais fixo nas Enfestadeiras:
  - na leitura do notebook e no envio direto à VPS;
  - o cadastro dos Coletivos vai à VPS junto com o dos Individuais (sem
    chave: o Coletivo usa a chave da VPS de sempre).
- **Leitor ignora placa bloqueada ou removida**: uma placa antiga ainda
  ligada não "rouba" a leitura da nova.
- **Firmware dos coletores**: um bloco por tipo, cada um com a versão neste
  computador, quantos estão em dia, atualizar e "Enviar .bin".
- **Limite honesto**: o notebook ainda **lê um Coletor Coletivo por vez**.
  O painel não deixa ter dois Coletivos ativos: o outro vira reserva, com
  aviso.

### Etapa 2 — 2.2.0
- **Vários Coletores Coletivos ao mesmo tempo**:
  - um leitor por Coletivo ativo, achado pelo aviso UDP que já traz o id
    (`HORIMETRO-COLETIVO 1 <id>`), nunca por `horimetro.local` (nome
    repetido com vários);
  - situação de leitura por Coletivo (hoje `sincronizacao.json` é único);
  - diagnóstico, ações e atualização por Coletivo (hoje `/esp/*` fala com
    "o" Coletivo).
- **Canal → máquina**: cada entrada (1 a 4) do Coletivo ligada a uma máquina
  do setor (hoje entrada N = máquina N).
- Trocar a rede de um Coletivo instalado pelo painel (pelo Wi-Fi, como o
  Individual).
- A aba do Coletor Coletivo já é escolhida por coletor (etapa 1); na etapa 2
  o diagnóstico ao vivo passa a ser o do Coletivo escolhido.

### Etapa 3 — 2.2.0
- Ondas também para os Coletivos (canário, conferência e parada).
- Avisos de "caminho único" e status na VPS (pendência da 2.0).
- Revisão final, documentação e lançamento 2.2.0.

## 4. Segurança e cuidados

- **Nunca apagar ciclos sem confirmação**:
  - trocar o tipo apaga a placa, com confirmação que avisa;
  - atualizar a mesma placa e o mesmo tipo mantém a memória.
- O painel **nunca manda `X`** (apaga ciclos) nem `W` ao Coletivo; só
  `STATUS`, `WIFI` e `T` (hora).
- A senha da rede vai só pela USB (acesso físico), como no Individual, e nunca
  aparece em resposta nem em log.
- A gravação pela USB continua só no computador da fábrica e com a leitura
  pelo cabo pausada.
- O banco continua só aditivo: nada novo nesta etapa (usa
  `dispositivos.setor`, que já existe).
