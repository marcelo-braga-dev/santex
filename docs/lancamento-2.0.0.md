# Lançamento 2.0.0 — vários setores e um coletor por máquina

**Data:** 11/12/2026 · **Tags:** `v2.0.0`, `fw-individual-v4.0.0`, `fw-coletivo-v3.3.0`
· **Substitui:** 1.7.5 (tag `v1.7.5`)

| Componente | Versão |
|---|---|
| App (notebook da fábrica e VPS) | **2.0.0** |
| Firmware do Coletor Individual | **4.0.0** (novo) |
| Firmware do Coletor Coletivo | **3.3.0** |
| Programa remoto | 1.2.1 (sem mudança) |

Histórico detalhado de cada etapa: `CHANGELOG.md` (2.0.0-alfa.1 a alfa.30).
Regras de versão: `docs/versionamento.md`.

---

## 1. O que muda para quem usa

### Vários setores
- **Setores** cadastrados no painel (Configurações → Setores e máquinas),
  cada um com as suas máquinas, turnos, metas e relatórios. O seletor de
  setor fica no topo. As Enfestadeiras continuam iguais e são donas de todo o
  histórico antigo.
- **Visão geral para muitas máquinas**: cartões compactos, situação clara
  (produzindo, parada, sem sinal), filtros, grupos por linha ou célula, ordem
  pelo pior rendimento, visão Fábrica e **modo TV** paginado.

### Coletor Individual (um ESP32 por máquina, firmware 4.0.0)
- Lê o relé de uma máquina, guarda cada ciclo na memória (com a hora do RTC)
  e **envia** ao painel por push assinado (HMAC-SHA256, chave própria de cada
  aparelho). O painel **adota** o aparelho e diz qual máquina ele é: o
  firmware é o mesmo para todos.
- **Gravar e cadastrar pelo próprio painel**: a placa na USB, o painel grava
  o firmware, prepara (rede, chave, hora) e adota. Sem compilar nada.
- **Atualização pelo Wi-Fi em ondas** (canário primeiro). A imagem nova só
  vale depois do primeiro envio aceito; travou ou não enviou em 10 min,
  volta sozinha para a anterior. Com a máquina ligada, espera ela parar.
- **Acha o painel sozinho** quando o computador da fábrica muda de IP:
  aviso UDP do painel, nome na rede (mDNS) e o endereço configurado, sempre
  conferindo a assinatura do painel.
- **Troca da rede Wi-Fi pelo painel**, com volta automática se a rede nova
  não funcionar. Rede própria de socorro (`COLETOR-xxxxxx`) e página de
  diagnóstico.
- **Caminho duplo** (`docs/plano-comunicacao-redundante.md`): envia ao
  notebook **e direto à VPS**. Com o notebook desligado, quem acessa de fora
  continua vendo os dados. A VPS só recebe as chaves dos aparelhos em uso,
  nunca a chave mestra. Os dois servidores dão a mesma identificação a cada
  ciclo, então nada duplica.

### Coletor Coletivo (Enfestadeiras, firmware 3.3.0)
- Volta a se comunicar sozinho quando o repetidor religa ou o IP do
  notebook muda.
- Aparece na página Coletores com as mesmas informações e ações dos
  individuais, e o firmware dele vem dentro do app.

### Página Coletores
- Tudo dos coletores num lugar só (menu ⚙ → Coletores): resumo da fábrica
  (com sinal, sem sinal, desatualizados, novos), situação por setor e as abas
  Coletores, Coletor Coletivo, Gravar e cadastrar, Firmware e Redes Wi-Fi.
- Alertas de comunicação: sem sinal, sinal fraco (média de 10 min),
  reinícios, relógio, "rede fora" (vários coletores de um AP de uma vez).

### Acesso remoto (VPS)
- Configuração sincronizada por setor (v3; a v2 continua aceita).
- Histórico por setor, sem duplicar, e backup em destaque.
- Recebe os Coletores Individuais direto (caminho duplo).

---

## 2. Banco de dados

Só coisas novas, criadas sozinhas na primeira abertura; nada é apagado nem
reescrito:
- tabelas: `setores` (com "Enfestadeiras"), `resumo_dia` (calculado dos
  ciclos existentes, menos de 1 s com ~10 mil ciclos), `dispositivos`,
  `dispositivo_atribuicoes`, `dispositivo_chaves`;
- colunas e índices novos.

A 1.7.5 abre o banco da 2.0.0 sem problema (ela ignora o que é novo), por isso
a volta é segura.

---

## 3. Roteiro de implantação

**Ordem obrigatória: VPS → notebook → coletores.** A VPS 2.0.0 funciona com
o notebook 1.7.5, mas o notebook 2.0.0 precisa da VPS 2.0.0 para os setores
novos e para o caminho duplo.

### 3.1 VPS (no Claude Code da VPS: "faça o deploy da 2.0.0")
1. Cópia do banco antes de tudo (bloco **2.0.0** do `vps/CLAUDE_VPS.md`).
2. `git fetch --tags && git checkout v2.0.0`, depois `sudo bash vps/instalar.sh`.
3. Conferir:
   - `ping` → `{"ok": true, "versao": "2.0.0", "versaoCompleta": "2.0.0"}`;
   - setores e `resumo_dia` no banco;
   - o ESP32 das Enfestadeiras continua enviando.

### 3.2 Notebook da fábrica
1. Fechar o app atual e abrir o `PainelProducaoSantex-2.0.0.exe`, com a
   mesma pasta de dados.
2. Conferir:
   - rodapé `v2.0.0`;
   - Enfestadeiras com os mesmos números;
   - página Coletores com todos os coletores "com sinal";
   - Configurações → Acesso remoto: envio para a VPS "ok".
3. Em até 1 min o notebook manda à VPS o cadastro dos coletores (o caminho
   duplo começa a valer quando os coletores estiverem no 4.0.0).

### 3.3 Coletores Individuais (4.0.0-alfa.9 → 4.0.0)
1. Coletores → Firmware: o 4.0.0 já vem dentro do app.
2. **Canário primeiro**: atualizar **um** coletor e deixá-lo pelo menos
   **24 h**. Conferir nos detalhes dele:
   - "VPS direto: ok há N s";
   - nenhum reinício inesperado;
   - ciclos chegando ao notebook e à VPS.
3. Depois, **Atualizar em ondas** para os demais.

> O caminho direto para a VPS (HTTPS no ESP32) é a parte mais nova do
> firmware e roda pela primeira vez num aparelho de verdade nesta
> implantação. O canário existe para isso. Se o canário reiniciar sozinho
> ou perder envios, não siga com as ondas e volte o canário para o
> 4.0.0-alfa.9:
> - abra por um momento o `distribuir\PainelProducaoSantex-2.0.0-alfa.28.exe`
>   (ele traz o 4.0.0-alfa.9 e é compatível com a VPS 2.0.0);
> - atualize só o canário pela aba Firmware;
> - volte para o 2.0.0.
>
> Uma imagem que trava antes do primeiro envio aceito volta sozinha.

### 3.4 Coletor Coletivo
Já está no 3.3.0 (nada a fazer).

### 3.5 Programa remoto
Sem mudança (1.2.1).

---

## 4. Voltar para a 1.7.5

- VPS: `git checkout v1.7.5` + `sudo bash vps/instalar.sh`.
- Notebook: abrir o `PainelProducaoSantex-1.7.5.exe`.
- Os Coletores Individuais continuam guardando os ciclos na memória (a
  1.7.5 não os recebe). Ao voltar para a 2.0.0, eles enviam tudo o que
  ficou guardado, até ~20 mil ciclos por aparelho.

---

## 5. Limitações conhecidas e validações que seguem em produção

O plano da 2.0 (`docs/plano-2.0.md` §14) previa estas provas antes do
lançamento. Elas não foram feitas e seguem como acompanhamento em produção:

| Item | Situação | Como acompanhar |
|---|---|---|
| Firmware 4.0.0 (caminho duplo) num aparelho real | Compilado e testado no servidor, ainda não rodou num ESP32 | Canário de 24 h (3.3) |
| Simulador: 50 aparelhos por 24 h | Rodadas curtas sem perda; a de 24 h não foi feita | `python ferramentas/simulador_coletores.py --minutos 1440` |
| Bancada de 7 dias e volta de OTA forçada | 8 coletores reais em uso desde 01/12 com OTAs reais; a volta automática por falha não foi provocada | Página Coletores (reinícios, `ota_voltou`) |
| Piloto com ciclos conferidos à mão | Jacquard com poucos ciclos até agora | Conferir uma máquina por um turno |
| Prova de alcance da rede (fase 0) | Pendente | Alerta "sinal fraco" e coluna de sinal |
| Desempenho e relatórios de períodos longos | Calculados no navegador (com 50 máquinas e anos de dados podem ficar lentos) | Próxima versão menor (2.1) |
| Avisos de "caminho único" | Só a linha "VPS direto" nos detalhes de cada coletor | Próxima versão menor (2.1) |
| Setores criados ao mesmo tempo no notebook e na VPS | O setor sem dados do lado que perdeu pode sumir (janela de 15 s) | Raro; criar setores pelo notebook |
