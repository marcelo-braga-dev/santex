# Coletores Individuais no dia a dia (50 aparelhos)

Desde a 2.0.0-alfa.13. Como colocar placas novas, trocar, consertar e atualizar
os Coletores Individuais **só pelo painel do computador da fábrica**, sem
Arduino IDE, terminal nem arquivo para procurar.

## A ideia

Os 50 coletores são **réplicas**: todos rodam o mesmo firmware. O que muda de
um para outro (rede Wi-Fi, servidor, chave própria, máquina) fica gravado na
memória de cada placa, no preparo. Por isso:

- **O próprio aplicativo guarda o firmware.** O `.exe` da fábrica já leva o
  firmware compilado do Coletor Individual. Ao abrir, o app instala essa versão
  sozinho quando ela é mais nova que a guardada. Não é preciso enviar o `.bin`.
  "Enviar outro firmware (.bin)" continua existindo só para casos especiais.
- **O painel grava a placa pela USB.** Ele usa o `esptool`, o mesmo gravador
  do Arduino IDE, empacotado no `.exe`.
- **Cada coletor mostra a versão dele** na lista (menu ⚙ → **Coletores**):
  `firmware 4.0.0-alfa.6 ✓` (em dia) ou `desatualizado`. A barra mostra o
  firmware do computador e quantos coletores estão desatualizados.

## Tarefas do dia a dia

| Tarefa | Como |
|---|---|
| **Escolher o firmware** (2.1.0) | Ao gravar pela USB, o passo **Firmware** pergunta: **Coletor Individual** (1 máquina por placa) ou **Coletor Coletivo** (até 4 máquinas na mesma placa). O painel sugere pelo que leu da placa. Trocar o tipo de uma placa **apaga a memória dela** (o painel pede confirmação). |
| **Coletor Coletivo novo ou danificado** (2.1.0) | ⚙ → Coletores → **Gravar e cadastrar** → **+ Gravar coletor pela USB** → ligue a placa nova → escolha **Coletor Coletivo**, a rede Wi-Fi e o **setor** → **Gravar Coletor Coletivo e preparar**. O painel grava o firmware, a hora e a rede e instala no setor. O Coletivo antigo vira **reserva** (o histórico fica). Ligue os relés nas entradas 1 a 4 da placa nova (as máquinas 1 a 4 do setor). Por enquanto o painel lê **um** Coletor Coletivo por vez. |
| **Placa nova na malha** | ⚙ → Coletores → **Gravar e cadastrar** → **+ Gravar coletor pela USB** → ligue a placa na USB → escolha setor e máquina → **Preparar coletor**. O painel confere a placa, grava o firmware (placa de fábrica: é apagada antes, ~30 s), grava a rede, o servidor, a chave e a hora e adota na máquina. Cole a etiqueta (CI-xxxxxx) na placa e instale. |
| **Trocar um coletor com defeito** | O mesmo de cima, com a placa reserva (ou nova) e a máquina do coletor com defeito: o painel pergunta "Substituir?". O antigo vira **reserva** e o histórico da máquina fica. (Sem placa na USB: "Mais → Trocar de aparelho" no coletor.) |
| **Manutenção na bancada** (placa travada, firmware antigo, rede errada) | Ligue a placa na USB e clique em **Preparar coletor**. Se o firmware estiver desatualizado, ele é gravado **sem apagar**: os ciclos guardados na placa e a configuração ficam. |
| **Atualizar todos** | Quando chega um `.exe` novo com firmware novo, a barra mostra "N desatualizados" e o botão **Atualizar todos em ondas (N)**: primeiro 2 coletores (os de reserva e os novos antes); se eles voltarem bem em 10 min, ondas de 10. A campanha para sozinha se algum falhar. Nenhum ciclo se perde. |
| **Atualizar um só** | O botão **Atualizar → versão** no coletor (pelo Wi-Fi). |
| **Trocar a rede Wi-Fi de um coletor** (firmware 4.0.0-alfa.7 ou mais nova) | No coletor: Mais → **Trocar a rede Wi-Fi** → rede e senha novas → **Enviar a rede nova**. Só no notebook da fábrica. O coletor testa a rede nova por até 3 min e só fica nela se conseguir falar com este computador por ela. Senão, volta sozinho para a antiga e a linha dele mostra o motivo (senha errada ou fora de alcance; ou conectou mas não alcançou este computador). A senha vai cifrada e assinada com a chave do coletor e nunca é guardada no painel. Troque **um** primeiro e confira. |
| **Cadastrar as redes Wi-Fi** | ⚙ → Coletores → **Redes Wi-Fi** → **+ Cadastrar rede** (nome e senha). Depois é só escolher a rede na lista ao gravar, cadastrar ou trocar a rede de um coletor. As senhas ficam só neste computador. A coluna **Rede Wi-Fi** de "Coletores registrados" mostra a rede de cada coletor (firmware 4.0.0-alfa.7 ou mais nova). |
| **O computador da fábrica mudou de IP** | Nada a fazer. O painel avisa a rede onde está a cada 5 s e o coletor (4.0.0-alfa.9) acha o servidor sozinho. Os 4.0.0-alfa.8 são reapontados pelo painel uns 2 a 3 min depois de abri-lo (app.log: "Coletor … reapontado"). Ao gravar, prefira `http://painel.local` (recomendado). |
| **Ver o diagnóstico de um coletor** | Mais → **Abrir a página do coletor ↗**: abre a página interna pelo IP na rede da fábrica (sinal, reinícios, envios, memória, relógio). Perto da máquina, pelo celular: Mais → **Abrir a rede do coletor (30 min)** (firmware 4.0.0-alfa.8). A linha do coletor mostra a rede `COLETOR-xxxxxx`, a senha e o endereço da página; conecte-se nela e abra o endereço. Ela fecha sozinha depois de 30 min, ou antes, em **Fechar**. Não fecha enquanto alguém estiver conectado. A página também tem a **Configuração** (rede, senha, servidor) e as **Ações** (piscar o LED, reiniciar, fechar a rede própria). Pelo IP da fábrica ela pede a senha do equipamento, a mesma da rede `COLETOR-…`. Trocar a rede por ali também testa por 3 min e volta sozinho se falhar. |
| **Rede reserva** (2.2.0) | Cada coletor pode ter uma segunda rede, usada **só se a principal cair**. Escolha a **Rede reserva** ao gravar pela USB, em **Mais → Rede reserva** (2.2.1: a principal não muda) ou, para todos de uma vez, em **Redes Wi-Fi → Usar como reserva** (firmware CI 4.1.0; o Coletivo 3.5.0 só pela USB), entre as redes do cadastro. O coletor vai para ela se a principal não conecta por 1 min (ou conecta sem chegar ao painel nem à VPS por 2 min). Volta sozinho: procura a principal a cada 1 min e volta quando a vê bem por ~3 min. A coluna Rede Wi-Fi mostra "⚠ … reserva", e o painel avisa depois de 10 min. As duas redes precisam estar na mesma faixa de IP. |
| **Coletor sem sinal em outra faixa de IP** (ex. 192.168.0.x com o painel em 192.168.15.x) | Um repetidor com o **servidor DHCP ligado** distribui endereços próprios: o coletor alcança a internet, mas não o computador do painel. Desligue o DHCP no repetidor (ele passa a só repetir a rede principal); o coletor volta sozinho em segundos, sem perder ciclos. Caso de 11/12/2026: TP-LINK TL-WR840N e o CI-AB8. O painel avisa quando vê isso (2.1.0). |
| **Achar a placa na máquina** | **Identificar**: o LED pisca por 30 s. |
| **Placa perdida ou estranha** | Mais → **Bloquear** (o servidor recusa tudo dela). |

## Segurança

- **Coletor Coletivo protegido.** Antes de gravar, o painel escuta a placa.
  Se ela se apresenta como o Coletor Coletivo ("Controle de producao -
  horimetro"), o painel só pergunta a situação dela (`STATUS` ou o
  diagnóstico `S`). **Nunca** manda `X` (apaga os ciclos) nem `W`. Gravar o
  Coletor Individual nela só com a confirmação de trocar o tipo. Com a
  leitura do Coletor Coletivo pelo cabo ligada, nenhuma porta USB é aberta.
- **Só apaga o que é preciso.** A placa só é apagada quando não é um Coletor
  Individual (nova ou com outro programa), e o painel pede confirmação antes.
  Num Coletor Individual, a gravação é igual ao "Carregar" do Arduino IDE
  (bootloader, partições, `boot_app0` e programa): a memória dos ciclos e a
  configuração ficam.
- **Atualização pelo Wi-Fi segura.** Firmware 4.0.0-alfa.5 ou mais novo: a
  imagem nova só vale depois do primeiro envio aceito. Se travar, o aparelho
  volta sozinho para a versão anterior.
- **Firmware não troca no meio de uma campanha.** Durante uma atualização em
  ondas, o firmware guardado não é trocado (nem pelo `.exe` novo, nem pelo
  "Enviar").

## Para quem gera o aplicativo

```
python ferramentas/gerar_segredos.py        # segredos.h (nome do painel na rede)
python ferramentas/compilar_firmware.py     # firmware/coletor_individual/build/ (fora do git)
python gerar/exe_fabrica.py                 # compila se o .ino mudou e embute o firmware no .exe
```

- O `exe_fabrica.py` recusa gerar sem o firmware compilado da mesma versão do
  `.ino`. Ele usa o `arduino-cli` que vem com o Arduino IDE (núcleo esp32 3.3.x).
- Pelo código-fonte, o app usa a pasta `build/` direto.
- Arquivos guardados no computador da fábrica: `%APPDATA%\PainelProducaoSantex\dados\firmware_coletor\`.
  São eles `coletor_individual.bin`, `bootloader.bin`, `partitions.bin` e
  `boot_app0.bin`.
- Testado numa placa ESP32-D0WD-V3 nova de fábrica (09/12/2026). A placa foi
  apagada, gravada e preparada em 32 s. Regravada sem apagar, ela manteve a
  configuração.

## O que pode vir depois

- Imprimir a etiqueta (CI-xxxxxx e máquina) direto do painel.
- Preparar várias placas em sequência (fila: trocar a placa e clicar de novo,
  sem refazer o formulário). Hoje o formulário já guarda a rede e a máquina
  seguinte livre.
- Aviso no painel quando um coletor fica muitos dias desatualizado.
