# Plano: comunicação redundante dos coletores (2.0.0-alfa.30+)

> Pedido do usuário em 11/12/2026: comunicação redundante, robusta, à prova de
> falhas, automática, segura, precisa e integrada. Os painéis e a VPS nunca
> podem ficar sem os dados dos coletores.

## 1. Situação hoje

| Caminho | Como chega | Se o notebook cair | Se a internet cair |
|---|---|---|---|
| **Coletor Coletivo** (firmware 3.x) | Envia direto à VPS (HTTPS) **e** o notebook lê pela rede local. A memória só é limpa quando **os dois** confirmaram (`nuvemAte` e `lido_ate`) | A VPS continua recebendo | O notebook continua lendo; a VPS recebe o atraso quando a internet volta |
| **Coletor Individual** (firmware 4.0) | Só envia ao notebook (`/api/v2/coletor`); o notebook repassa o histórico à VPS | **A VPS e quem acessa de fora ficam sem dados.** Nada se perde: os ciclos esperam na memória do coletor (20.000 ciclos) | O notebook continua |

Já resolvido antes:
- o notebook troca de IP e os coletores acham o painel sozinhos (farol,
  mDNS, reapontar; alfa.27);
- o Coletor Coletivo se recupera quando o repetidor religa (3.3.0);
- deduplicação por aparelho + id do ciclo, em todos os caminhos;
- confirmação (`ack`) só depois do COMMIT no banco.

**Ponto único de falha que sobra:** os Coletores Individuais dependem do
notebook para chegar à VPS.

## 2. Solução: caminho duplo para os Coletores Individuais (a mesma regra do Coletivo)

```
                 ┌──────────── rede local ────────────┐
Coletor ─┬──────▶│ notebook  /api/v2/coletor          │──histórico──▶ VPS
Individual│      └────────────────────────────────────┘                ▲
         └──────────────── HTTPS (internet) ──────────────────────────┘
                     VPS  /api/v2/coletor  (novo)
```

1. **O coletor envia aos dois**, com o mesmo pedido assinado: ao notebook
   (rede local, como hoje) e à VPS (HTTPS). Cada um tem o seu cursor na
   memória do coletor (`ack` local e `nuvemAte`).
2. **A memória só é limpa até o menor dos dois `ack`**, como no Coletivo.
   Quem estiver fora recebe o atraso quando voltar, direto do coletor. Não
   precisa de cópia entre servidores nem de "puxar" de volta.
3. **Segurança da VPS:**
   - a VPS **nunca recebe a chave mestra**. O notebook manda a ela a chave
     de cada coletor adotado (derivada, uma por aparelho), por HTTPS com a
     `NUVEM_CHAVE`;
   - a VPS só aceita coletores que o notebook adotou (setor, máquina e
     histórico de atribuições vêm do notebook);
   - na VPS não há adoção, comandos nem troca de rede, só recebimento;
   - a VPS assina a resposta (`srv_assinatura`), como o notebook. O coletor
     só conta o `ack` da VPS se a assinatura conferir.
4. **Sem travar a memória por causa da VPS.** *(Visto na implementação: a
   memória do Coletor Individual é um anel, que sobrescreve o ciclo mais
   antigo e nunca recusa gravar. O cursor da VPS não segura nada, então as
   válvulas abaixo não foram necessárias. Se a VPS ficar mais de 20.000
   ciclos atrás, o notebook completa pelo histórico.)* Plano original:
   - o `ack` da VPS só segura a memória depois que ela confirmou o coletor
     pelo menos uma vez ("VPS confirmada");
   - se a VPS ficar mais de 7 dias sem responder, ou a memória passar de
     90%, o coletor volta a limpar só pelo notebook. O notebook continua
     repassando o histórico à VPS, então nada se perde;
   - VPS não configurada = comportamento de hoje.
5. **Mesma numeração nos dois servidores:** a base dos ids (reinício da
   numeração na placa, `base_origem`) é a do notebook e vai junto com o
   cadastro. Assim, o mesmo ciclo tem a mesma chave nos dois lados, e o
   histórico do notebook não duplica o que a VPS recebeu direto.

## 3. Visibilidade (integrado e inteligente)

- **Em cada coletor, os dois caminhos:**
  - "notebook ✓ · VPS ✓" na lista;
  - aviso quando um deles está falhando, por exemplo "COLETOR 4 só chega pelo
    notebook (VPS: erro de TLS)";
  - quantos ciclos estão esperando em cada caminho.
- **Na VPS:** "computador da fábrica desligado — os dados estão chegando
  direto dos coletores".
- **Na página Coletores:** o resumo ganha "caminho único", com os coletores
  que hoje só chegam por um dos dois.

## 4. Etapas

> **Situação em 11/12/2026:**
> - **alfa.30** = etapas alfa.30 + alfa.31 do quadro: servidor, VPS e
>   firmware 4.0.0-alfa.10 compilado;
> - da alfa.32 entrou só a linha "VPS direto" nos detalhes de cada coletor;
> - faltam avisos e resumo de "caminho único" e o status na VPS;
> - a VPS só recebe direto depois do deploy da 2.0.

| Alfa | O quê | Onde |
|---|---|---|
| **alfa.30** | O notebook envia o cadastro dos coletores (setor, máquina, atribuições, base dos ids, chave do aparelho) à VPS: `POST /api/nuvem/coletores`, a cada 60 s e quando muda. A VPS aceita `/api/v2/coletor` só dos coletores conhecidos, responde assinado, sem comandos | `nuvem.py`, `receptor_push.py`, `servidor.py`, testes |
| **alfa.31** | **Firmware 4.0.0-alfa.10**: segundo envio à VPS (HTTPS, um envio por vez para economizar memória), cursor `nuvemAte` na NVS e limpeza pelo menor `ack` com as válvulas do item 2.4. `NUVEM_URL` no `segredos.h` | `coletor_individual.ino`, `gerar_segredos.py` |
| **alfa.32** | Visibilidade do item 3: lista, avisos, resumo e status na VPS | `dispositivos.py`, `dispositivos.js` |
| — | Deploy na VPS só quando a 2.0 for liberada (regra do projeto); até lá, teste com o simulador e uma VPS de teste | |

## 5. Cuidados
- O protocolo continua o mesmo (v2). Um coletor antigo (alfa.9) segue só
  com o notebook, como hoje.
- No banco, só mudanças aditivas.
- A chave de um aparelho na VPS não abre nada no notebook: a VPS não
  repassa ciclos ao notebook.
- Memória do coletor: a placa está em 85% da partição. O cliente HTTPS do
  Coletor Coletivo cabe (ele usa 95%). Conferir na compilação; se faltar
  espaço, usar a partição "min_spiffs" (OTA continua).
