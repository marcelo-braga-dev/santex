# Lançamento 2.1.0 — os dois firmwares com as mesmas funções no painel

11/12/2026 · tags `v2.1.0` e `fw-coletivo-v3.4.0` · anterior: `v2.0.0`

| Componente | Versão |
|---|---|
| App (notebook da fábrica e VPS) | **2.1.0** |
| Firmware do Coletor Individual (CI) | **4.0.0** (sem mudança) |
| Firmware do Coletor Coletivo (CC) | **3.4.0** (novo) |
| Programa remoto | 1.2.1 (sem mudança) |

Plano: `docs/plano-dois-firmwares.md` (esta é a etapa 1; as etapas 2 e 3 vão
para a 2.2.0).

## 1. O que muda para quem usa

### Gravar pela USB escolhendo o firmware
- Coletores → Gravar e cadastrar → **+ Gravar coletor pela USB** tem o passo
  **Firmware**: **Coletor Individual** (1 máquina por placa) ou **Coletor
  Coletivo** (até 4 máquinas na mesma placa).
- O painel sugere o tipo pelo que leu da placa.
- Placa nova é apagada antes de gravar.
- A mesma placa com o mesmo tipo é **atualizada sem perder** os ciclos
  guardados.
- Trocar o tipo apaga a placa e só acontece com confirmação.

### Coletor Coletivo trocado pelo painel
- Um Coletivo danificado é trocado sem o Arduino IDE:
  1. Grave uma placa nova escolhendo **Coletor Coletivo**, a rede Wi-Fi e o
     **setor**.
  2. O painel grava o firmware, a hora e a rede e instala a placa no setor.
  3. O Coletivo antigo vira **reserva** e o histórico fica.
- O setor do Coletivo vem do cadastro (antes era sempre as Enfestadeiras).
  Isso vale na leitura pelo notebook e no envio direto à VPS.
- Na lista de coletores, o Coletivo tem as mesmas ações dos Individuais:
  Instalar num setor, Retirar do setor (reserva) e Remover da lista.
- A aba **Coletor Coletivo** fica ligada a um coletor:
  - com vários, escolhe-se qual ver;
  - "Diagnóstico completo" na linha do coletor abre a aba já nele.

### Firmware
- O cartão Firmware tem um bloco por tipo. Cada bloco mostra a versão, quantos
  coletores estão em dia, Atualizar e "Enviar .bin".
- A versão aparece sempre com a sigla: **CI 4.0.0** e **CC 3.4.0**.

### Janelas próprias
- Confirmações, avisos e o pedido de PIN usam a janela do painel
  (`painel/js/dialogo.js`), não mais a do navegador:
  - mesmo visual nos temas claro e escuro;
  - ações perigosas em vermelho, com o foco começando em "Cancelar".

### Aviso de rede
- Um coletor sem sinal com IP numa faixa que este computador não alcança
  ganha um aviso que explica o que fazer.
- Foi o caso do repetidor TP-LINK com o DHCP ligado em 11/12/2026, resolvido
  desligando o DHCP dele (`docs/coletores-dia-a-dia.md`).

## 2. Banco de dados

**Nada muda.** A versão usa colunas que já existem (`dispositivos.setor` e
`perfil`). A 2.0.0 abre o banco da 2.1.0 normalmente.

## 3. Roteiro de implantação

### 3.1 VPS (no Claude Code da VPS: "faça o deploy da 2.1.0")
- Siga o bloco 2.1.0 de `vps/CLAUDE_VPS.md`: cópia do banco, `git checkout
  v2.1.0` e `instalar.sh`.
- O `ping` responde `"versao": "2.1.0"`.
- Compatível nas duas mãos com o notebook 2.0.0.

### 3.2 Notebook da fábrica
- Feche o painel e abra o `PainelProducaoSantex-2.1.0.exe`. A pasta de dados é
  a mesma.
- Confira:
  - Coletores → Firmware mostra os dois blocos (**CI 4.0.0** e **CC 3.4.0**);
  - os 8 Coletores Individuais seguem com sinal;
  - o Coletivo das Enfestadeiras aparece como **CC 3.3.0 ⚠** (desatualizado),
    o que é esperado.

### 3.3 Coletor Coletivo (3.3.0 → 3.4.0): só depois do teste em bancada
- O **firmware 3.4.0 ainda não rodou numa placa de verdade**. O Coletivo das
  Enfestadeiras continua funcionando na 3.3.0 com o app 2.1.0: não há pressa
  em atualizar.
- **Teste numa placa reserva** (ESP32 qualquer, fora das máquinas):
  1. Gravar coletor pela USB → **Coletor Coletivo** → rede → um setor de
     teste do tipo Coletivo.
  2. Confira: a placa aparece na lista com **CC 3.4.0**, na rede escolhida,
     e o diagnóstico abre.
  3. Retire do setor (reserva).

  **Atenção: instalar a placa de teste num setor tira o Coletivo em uso
  daquele setor** (ele vira reserva). Use um setor de teste, nunca o das
  Enfestadeiras.
- Passando no teste, atualize o das Enfestadeiras: o botão **Atualizar** na
  linha dele, pelo Wi-Fi, em ~30 s, sem perder ciclos. Faça com as máquinas
  paradas.

### 3.4 Coletores Individuais
Nada a fazer: o firmware continua o **CI 4.0.0**.

## 4. Voltar para a 2.0.0
- **VPS**: `git checkout v2.0.0` e `sudo bash vps/instalar.sh`.
- **Notebook**: abra o `PainelProducaoSantex-2.0.0.exe`.
- **Coletivo já na 3.4.0**: funciona com o app 2.0.0, porque os comandos
  novos só são usados pela USB.

## 5. Limitações conhecidas

| Item | Situação | Quando |
|---|---|---|
| Firmware CC 3.4.0 numa placa real | Compilado (95% da partição), testado com porta serial simulada | Teste em bancada (3.3) |
| Vários Coletores Coletivos ao mesmo tempo | O painel lê **um** por vez; instalar outro deixa o anterior como reserva, com aviso | 2.2.0 (etapa 2) |
| Canal → máquina no Coletivo | Entrada N = máquina N do setor | 2.2.0 |
| Trocar a rede de um Coletivo instalado pelo Wi-Fi | Só pela USB ("Gravar coletor pela USB" de novo) | 2.2.0 |
| Ondas de atualização para os Coletivos | Atualização um a um, pelo botão | 2.2.0 (etapa 3) |
| Avisos de "caminho único" (pendência da 2.0) | Linha "VPS direto" nos detalhes do coletor | 2.2.0 |
