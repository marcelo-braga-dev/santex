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
- **Cada coletor mostra a versão dele** na lista (Máquinas → Coletores):
  `firmware 4.0.0-alfa.6 ✓` (em dia) ou `desatualizado`. A barra mostra o
  firmware do computador e quantos coletores estão desatualizados.

## Tarefas do dia a dia

| Tarefa | Como |
|---|---|
| **Placa nova na malha** | Máquinas → Gravar e cadastrar coletores → **+ Gravar coletor pela USB** → ligue a placa na USB → escolha setor e máquina → **Preparar coletor**. O painel confere a placa, grava o firmware (placa de fábrica: é apagada antes, ~30 s), grava a rede, o servidor, a chave e a hora e adota na máquina. Cole a etiqueta (CI-xxxxxx) na placa e instale. |
| **Trocar um coletor com defeito** | O mesmo de cima, com a placa reserva (ou nova) e a máquina do coletor com defeito: o painel pergunta "Substituir?". O antigo vira **reserva** e o histórico da máquina fica. (Sem placa na USB: "Mais → Trocar de aparelho" no coletor.) |
| **Manutenção na bancada** (placa travada, firmware antigo, rede errada) | Ligue a placa na USB e clique em **Preparar coletor**. Se o firmware estiver desatualizado, ele é gravado **sem apagar**: os ciclos guardados na placa e a configuração ficam. |
| **Atualizar todos** | Quando chega um `.exe` novo com firmware novo, a barra mostra "N desatualizados" e o botão **Atualizar todos em ondas (N)**: primeiro 2 coletores (os de reserva e os novos antes); se eles voltarem bem em 10 min, ondas de 10. A campanha para sozinha se algum falhar. Nenhum ciclo se perde. |
| **Atualizar um só** | O botão **Atualizar → versão** no coletor (pelo Wi-Fi). |
| **Trocar a rede Wi-Fi de um coletor** (firmware 4.0.0-alfa.7 ou mais nova) | No coletor: Mais → **Trocar a rede Wi-Fi** → rede e senha novas → **Enviar a rede nova**. Só no notebook da fábrica. O coletor testa a rede nova por até 3 min e só fica nela se conseguir falar com este computador por ela. Senão, volta sozinho para a antiga e a linha dele mostra o motivo (senha errada ou fora de alcance; ou conectou mas não alcançou este computador). A senha vai cifrada e assinada com a chave do coletor e nunca é guardada no painel. Troque **um** primeiro e confira. |
| **Achar a placa na máquina** | **Identificar**: o LED pisca por 30 s. |
| **Placa perdida ou estranha** | Mais → **Bloquear** (o servidor recusa tudo dela). |

## Segurança

- **Coletor Coletivo protegido.** Antes de gravar, o painel escuta a placa
  sem mandar nada. Se ela se apresenta como o Coletor Coletivo
  ("Controle de producao - horimetro"), o painel recusa gravar. Com a leitura
  do Coletor Coletivo pelo cabo ligada, nenhuma porta USB é aberta.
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
