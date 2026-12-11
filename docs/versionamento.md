# Versionamento e lançamentos

Como as versões do sistema são numeradas, marcadas no git e lançadas.
Vale desde a **2.0.0** (11/12/2026).

## 1. Componentes e onde está a versão de cada um

| Componente | Versão atual | Onde fica o número | Tag no git |
|---|---|---|---|
| **App** (notebook da fábrica + VPS: o mesmo código) | **2.2.1** | `APP_VERSAO` em `app/servidor.py` | `v2.2.1` |
| **Firmware do Coletor Individual** (um ESP32 por máquina) | **4.1.0** | `FIRMWARE_VERSAO` em `firmware/coletor_individual/coletor_individual.ino` | `fw-individual-v4.1.0` |
| **Firmware do Coletor Coletivo** (até 4 máquinas por placa) | **3.5.0** | `FIRMWARE_VERSAO` em `firmware/coletor_coletivo/coletor_coletivo.ino` | `fw-coletivo-v3.5.0` |
| **Programa remoto** (`Painel de Produção.exe`, só abre a VPS) | **1.2.1** | `VERSAO` em `remoto/painel_remoto.py` | entra na tag do app que o publicou |

No painel, a versão de um firmware aparece sempre com a sigla dele: **CI**
(Coletor Individual) ou **CC** (Coletor Coletivo), ex. `CI 4.0.0`, `CC 3.4.0` (siglas desde a 2.1.0).

O app leva dentro dele os dois firmwares (`ferramentas/compilar_firmware.py
--coletivo` → `build/`, embutidos pelo `gerar/exe_fabrica.py`). Por isso
**cada app sai com um par de firmwares conhecido**:

| App | Coletor Individual | Coletor Coletivo | Programa remoto |
|---|---|---|---|
| 2.2.1 | 4.1.0 | 3.5.0 | 1.2.1 |
| 2.2.0 | 4.1.0 | 3.5.0 | 1.2.1 |
| 2.1.0 (não implantada) | 4.0.0 | 3.4.0 | 1.2.1 |
| 2.0.0 | 4.0.0 | 3.3.0 | 1.2.1 |
| 1.7.5 | — | 3.2.x | 1.2.x |

## 2. Regra dos números (SemVer)

`MAIOR.MENOR.CORREÇÃO`, com sufixo opcional de pré-versão:

- **MAIOR**: muda o que já existia de um jeito que exige cuidado na
  implantação (banco novo, protocolo novo, ordem VPS → notebook). Ex.: 1.7 → 2.0.
- **MENOR**: função nova, compatível com a versão anterior. Ex.: 2.0 → 2.1.
- **CORREÇÃO**: só conserta, sem função nova. Ex.: 2.0.0 → 2.0.1.
- **Pré-versões** (`-alfa.N`, `-beta.N`, `-rc.N`): versões de teste. A ordem
  é `alfa < beta < rc < final`, e é assim que o app decide qual firmware é
  mais novo (`firmware_coletor.chave_versao`). Ex.: `4.0.0-alfa.10 < 4.0.0-rc.1 < 4.0.0`.
- O `ping` da VPS responde só os números (`"versao": "2.0.0"`, porque o
  notebook 1.7.x lê assim) e a versão inteira em `"versaoCompleta"`.

Toda entrega leva um número novo: nunca se gera dois `.exe` diferentes com o
mesmo número.

## 3. Tags

- Tags **anotadas** (`git tag -a`), sempre no commit que gerou o `.exe` e
  foi para a VPS. A mensagem lista os componentes e as versões deles.
- **Tag publicada nunca se move nem se recria** (`v1.0.0` é congelada, e
  todas as outras também). Errou? Sai uma versão de correção.
- Pré-versões não levam tag (ficam no `CHANGELOG.md` e nos commits).
- O firmware que mudou leva a sua tag no mesmo commit do app que o embute.
  Firmware que não mudou não ganha tag nova.

## 4. Lançar uma versão (lista de conferência)

1. **Versões**: `APP_VERSAO` e, se mudaram, os `FIRMWARE_VERSAO`.
2. **Documentos**: `CHANGELOG.md` (entrada no topo, com data e o que muda
   para quem usa), `CLAUDE.md`, `vps/CLAUDE_VPS.md` (bloco de deploy da
   versão), `README.md`, a tabela da seção 1 acima e, numa versão MAIOR ou
   MENOR, as notas de lançamento (`docs/lancamento-<versão>.md`).
3. **Testes**: `python -m unittest discover -s testes` — tudo verde.
4. **Firmwares**: `python ferramentas/compilar_firmware.py --coletivo`
   (confere a versão do `.ino` com a do binário).
5. **Segredos**: nenhum valor do `.env` nos arquivos versionados (o
   repositório é público).
6. **Commit** na `main` e **tags** (seção 3).
7. **`.exe` da fábrica**: `python gerar/exe_fabrica.py` (de um repositório
   sem mudanças, no commit da tag) → `distribuir/PainelProducaoSantex-<versão>.exe`.
   Nunca é aberto em teste.
8. **Push** da `main` e das tags (`git push origin main --tags`), só com o
   OK do usuário.
9. **Implantação**, nesta ordem: **VPS primeiro** (`vps/CLAUDE_VPS.md`),
   depois o notebook, depois os coletores **em ondas** (canário primeiro).

## 5. Correção urgente numa versão em produção

Com a `main` já adiantada para a próxima versão:

```
git checkout -b correcao-2.0 v2.0.0
# corrige, testa, sobe para 2.0.1 (APP_VERSAO + CHANGELOG)
git tag -a v2.0.1 -m "..."
```

Depois a correção volta para a `main` (cherry-pick) e o ramo é apagado. É a
única exceção à regra de trabalhar direto na `main`.

## 6. Voltar uma versão

- **VPS**: `git checkout v<anterior>` + `sudo bash vps/instalar.sh`.
- **Notebook**: abrir de novo o `PainelProducaoSantex-<anterior>.exe` (a
  mesma pasta de dados).
- **Coletores**: subir o firmware anterior pela página Coletores →
  Firmware → Atualizar em ondas. Uma imagem nova que trava ou não consegue
  enviar volta sozinha para a anterior (firmware 4.0).
- O banco só ganha coisas novas (regra do projeto), então a versão anterior
  abre o banco da nova.
