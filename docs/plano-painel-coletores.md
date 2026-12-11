# Plano: painel para vários setores e vários coletores (2.0.0-alfa.29+)

> Pedido do usuário em 11/12/2026: o painel ainda está montado em volta do
> Coletor Coletivo das Enfestadeiras. Agora há vários setores e vários
> coletores. Analisar tudo, tirar a redundância, centralizar numa página e
> redesenhar de forma profissional, prática, moderna e bonita.

## 1. Diagnóstico (onde está hoje)

| # | Onde | O que mostra | Problema |
|---|---|---|---|
| 1 | **Rodapé**, em todas as telas e setores | "Pausado / Ativar" (leitura do Coletivo), "Controlador" com balão de sincronização | Só vale para as Enfestadeiras. No Jacquard aparece "Leitura pausada" sem fazer sentido |
| 2 | **Destaque do rodapé** | "Leitura pausada", "Sem sinal das máquinas" | Pensado só para o Coletivo. Não conta os Coletores Individuais sem sinal |
| 3 | **Tela "Diagnóstico do controlador"** (`view-esp`) | RTC, I2C, eventos, reconectar, reiniciar, origem Wi-Fi/USB, atualizar firmware por arquivo | Página separada só do Coletivo. Reiniciar, reconectar e firmware já estão na lista de coletores (alfa.28) |
| 4 | **Configurações → Máquinas** | 5 cards grandes: Setores e máquinas, Gravar e cadastrar, Coletores registrados, Redes Wi-Fi, Firmware | Página muito longa. Coletores misturados com cadastro de máquinas |
| 5 | **Aba Sistema → Coletores** | Contagem em uso, novos, reserva e sem sinal, e firmware disponível | Repete o que "Coletores registrados" e o card Firmware já mostram |
| 6 | **Aba Sistema → Sincronização** | VPS + "Leitura do Coletor Coletivo" | Mistura dois assuntos. A leitura do Coletivo é coisa de coletor |
| 7 | **Firmware do Coletivo** | Na `view-esp`, no card Firmware e na linha do coletor | Três lugares para a mesma coisa |
| 8 | **Avisos de "sem sinal"** | Avisos do card Coletores, contador do Sistema, destaque, Notificações ("Controlador" = eventos do Coletivo) | O mesmo fato em 4 lugares; as Notificações só conhecem o Coletivo |
| 9 | **Cartões das máquinas e visão Fábrica** | "Pausada" quando a leitura do Coletivo está parada | Certo nas Enfestadeiras; nos setores de Coletores Individuais o estado vem de cada coletor |

## 2. Nova estrutura

### 2.1 Uma página central: **Coletores**
Aberta pelo menu (Configurações → **Coletores**), pelo indicador do rodapé
e pelos avisos. Substitui `view-esp`, os 4 cards de coletores das
Configurações e o card Coletores do Sistema.

Cabeçalho com **resumo de toda a fábrica**: com sinal, sem sinal,
desatualizados, novos para adotar, em todos os setores. Abaixo, abas:

| Aba | Conteúdo | Vem de |
|---|---|---|
| **Visão** | Uma lista de **avisos** (sem sinal, repetidor fora, firmware com falha, relógio, memória), cada um com a ação ("Ver", "Liberar", "Reconectar"), e a saúde por setor | Avisos do card Coletores, destaque do rodapé, contador do Sistema |
| **Lista** | Todos os coletores (Individuais e Coletivo), agrupados por setor. Clicar numa linha abre um **painel lateral** com detalhes e ações. No Coletivo, o painel lateral traz o que era a `view-esp`: relógio/RTC, I2C, eventos, origem da leitura (Wi-Fi ou USB), **pausar/ativar a leitura** e firmware por arquivo | "Coletores registrados", `view-esp` |
| **Gravar** | "+ Gravar pela USB" e "Procurar pelo Wi-Fi" | Card "Gravar e cadastrar" |
| **Firmware** | Versões, ondas, Coletivo, envio de `.bin` | Card "Firmware dos coletores", painel de firmware da `view-esp` |
| **Redes Wi-Fi** | Cadastro de redes | Card "Redes Wi-Fi" |

Na VPS a página é só leitura (Visão e Lista) e as abas Gravar, Firmware e
Redes Wi-Fi não aparecem.

### 2.2 Rodapé: um indicador só, do setor da tela
- Sai: "Pausado / Ativar", "Controlador" e o balão de sincronização.
- Entra **"Coleta"**, que vale para o setor escolhido:
  - Enfestadeiras (Coletivo): "Coleta ao vivo" ou "Coleta pausada";
  - setor de Coletores Individuais: "8 de 8 coletores" ou "6 de 8 coletores".
  - Clique → página Coletores, já filtrada nesse setor.
- Destaque do rodapé: "Leitura pausada" só no setor do Coletivo; nos outros,
  "2 coletores sem sinal" (máquinas que ficam sem dado).

### 2.3 Configurações mais enxutas
- **Máquinas**: só "Setores e máquinas" (com a coluna Coletor, que leva à
  página Coletores).
- **Sistema**: Sobre, Backup, Banco de dados, Dados, Aparência e
  **Acesso remoto (VPS)**, que era a Sincronização, sem a parte do Coletivo.
  O card Coletores sai.
- O menu ganha o item **Coletores** (com contador de avisos).

### 2.4 Notificações
- O filtro "Controlador" vira **"Coletores"**: eventos do Coletivo e
  avisos de todos os coletores (sem sinal, voltou, reapontado, atualizado).

### 2.5 Visual
- Mesmo sistema visual do painel (cores, cartões, fontes), com
  componentes únicos para a página: cabeçalho com números grandes, abas
  segmentadas, linhas compactas com selo de situação e painel lateral
  deslizante. Claro, escuro e tela estreita.

## 3. Etapas (cada uma entrega uma alfa, com testes e conferência no navegador)

> **Situação em 11/12/2026:** etapas 1 e 2 feitas juntas na **alfa.29**. Diferenças
> em relação ao plano:
> - a aba "Visão" ficou dentro da aba Coletores: o resumo do topo filtra a
>   lista e os avisos ficam acima dela;
> - o painel lateral foi trocado por abrir a linha, como já acontecia;
> - o Coletor Coletivo tem a aba própria, com o diagnóstico completo.
>
> Faltam as etapas 3 e 4.

1. **alfa.29: página Coletores**, com Visão, Lista e painel lateral; os 4
   cards de Máquinas e o card Coletores do Sistema mudam para ela. O que era
   da `view-esp` vira o painel lateral do Coletivo, e a `view-esp` sai. Item
   no menu.
2. **alfa.30: rodapé e destaque por setor**, com o indicador "Coleta" e o
   destaque correto para cada tipo de setor; a Sincronização do Sistema vira
   "Acesso remoto (VPS)".
3. **alfa.31: Notificações "Coletores"** com eventos de todos os coletores
   (o servidor guarda as mudanças de situação: sem sinal, voltou,
   reapontado, firmware).
4. **alfa.32: polimento**: revisão de textos e de tudo que ainda fala só em
   "controlador", modo TV, VPS (só leitura), tela estreita e tema escuro.

## 4. Cuidados
- Nada muda no banco (só leitura e as rotas que já existem). As rotas
  `/esp/*` continuam: o painel lateral do Coletivo usa as mesmas.
- A VPS 1.7.5/2.0 continua funcionando (só o painel muda).
- Os testes de interface conferem que nenhum `id` usado pelo JS some sem
  substituto.
