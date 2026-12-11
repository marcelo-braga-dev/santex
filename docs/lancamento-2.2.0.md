# Lançamento 2.2.0 — rede reserva dos coletores

11/12/2026 · tags `v2.2.0`, `fw-individual-v4.1.0` e `fw-coletivo-v3.5.0` ·
anterior em uso: `v2.0.0`. A 2.1.0 não chegou a ser implantada: tudo dela
vem junto (`docs/lancamento-2.1.0.md`).

| Componente | Versão |
|---|---|
| App (notebook da fábrica e VPS) | **2.2.0** |
| Firmware do Coletor Individual (CI) | **4.1.0** (novo) |
| Firmware do Coletor Coletivo (CC) | **3.5.0** (novo) |
| Programa remoto | 1.2.1 (sem mudança) |

## 1. O que muda para quem usa

Cada coletor pode ter **duas redes Wi-Fi**. A principal é sempre a
preferida; a reserva é só socorro:

- **Vai para a reserva** se a principal não conecta por **1 min**, ou se
  conecta mas o painel **e** a VPS ficam sem resposta por **2 min**. Se só o
  painel não responde, o computador está desligado, e a rede não é trocada.
  Sinal fraco nunca troca de rede.
- **Volta sozinho**:
  - na reserva, procura a principal a cada 1 min, sem desconectar;
  - ao vê-la com sinal bom 3 vezes seguidas (~3 min), volta;
  - a volta é testada: 1 min para conseguir enviar;
  - se falhar, retorna à reserva e espera 5, depois 10, depois 20 min
    antes de tentar de novo.
- **As duas fora**: o coletor alterna entre elas. A rede própria
  COLETOR-xxxx abre depois de 3 min, como antes.
- **Nenhum ciclo se perde** nas trocas: tudo fica guardado no coletor.

No painel (página Coletores):
- **Gravar coletor pela USB** tem o campo **Rede reserva**, para o Individual e
  o Coletivo, escolhida entre as redes do cadastro.
- **Mais → Trocar a rede Wi-Fi** também troca ou apaga a reserva (firmware
  4.1.0). A reserva só é gravada depois que a principal é confirmada.
- A coluna **Rede Wi-Fi** mostra "+ reserva". Com o coletor na reserva,
  mostra **"⚠ <rede> reserva"**, com o tempo e o motivo.
- Um aviso aparece quando um coletor passa mais de **10 min** na reserva.

**Condição:** as duas redes precisam estar na mesma faixa de IP. Hoje estão:
o repetidor TP-LINK está com o DHCP desligado desde 11/12/2026.

## 2. Banco de dados

Nada muda.

## 3. Roteiro de implantação

1. **VPS**: bloco 2.2.0 de `vps/CLAUDE_VPS.md` (deploy comum, cópia do banco
   antes). O `ping` responde `"versao": "2.2.0"`.
2. **Notebook**: abra o `PainelProducaoSantex-2.2.0.exe`. Confira:
   - os coletores com sinal;
   - Firmware mostra **CI 4.1.0** e **CC 3.5.0**;
   - as duas redes estão no cadastro de Redes Wi-Fi.
3. **Teste em bancada com 1 Coletor Individual** (os firmwares novos ainda
   não rodaram numa placa real):
   1. Atualize-o (botão Atualizar) e, em Trocar a rede Wi-Fi, mantenha a
      principal e escolha a **reserva**.
   2. **Desligue a principal**, ou o repetidor dela. Em ~1 min a linha dele
      deve mostrar "⚠ … reserva", e os ciclos continuam chegando.
   3. **Religue a principal.** Em ~3 a 4 min ele deve voltar sozinho, e o
      "⚠" some.
   4. Deixe-o 24 h em uso.
4. **Os outros Coletores Individuais em ondas**: Firmware → Atualizar em
   ondas. Depois, a reserva em cada um pela troca de rede.
5. **Coletor Coletivo**:
   - teste o 3.5.0 primeiro numa placa reserva, pela USB, com a Rede reserva
     escolhida;
   - depois atualize o das Enfestadeiras com as máquinas paradas. A reserva
     do Coletivo só é gravada pela USB.

## 4. Voltar
- **App**: abra o `.exe` 2.0.0 de novo.
- **Firmwares**: suba o anterior pela página Firmware. O 4.0.0 ignora a
  reserva guardada.
- **Proteção automática**: se a imagem nova não conseguir enviar, o Coletor
  Individual volta sozinho para a versão anterior.

## 5. Limitações conhecidas

| Item | Situação |
|---|---|
| Firmwares CI 4.1.0 e CC 3.5.0 numa placa real | Compilados e testados com aparelhos simulados; falta a bancada (3.3) |
| Reserva do Coletivo pelo painel sem USB | Só pela USB (a troca de rede do Coletivo pelo Wi-Fi é da 2.3.0) |
| Reserva no cadastro pelo celular (rede COLETOR-xxxx) | Não tem o campo; use a USB ou a troca de rede |
| Vários Coletores Coletivos ao mesmo tempo | 2.3.0 (`docs/plano-dois-firmwares.md`) |
