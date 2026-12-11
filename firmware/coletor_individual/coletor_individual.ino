// =====================================================================
// COLETOR INDIVIDUAL - firmware 4.1.0 (sistema 2.2.0) - rede reserva
// 4.1.0: duas redes Wi-Fi. A PRINCIPAL e sempre a preferida; a RESERVA so
// entra em falha real da principal e o coletor volta sozinho:
//   - vai para a reserva se a principal nao conecta por 1 min, ou se conecta
//     mas o painel E a VPS ficam sem resposta por 2 min (so o painel calado =
//     computador desligado: nao troca); sinal fraco nunca troca de rede;
//   - na reserva procura a principal a cada 1 min (sem desconectar) e volta
//     quando a ve com sinal bom 3 vezes seguidas; a volta e testada (1 min
//     para enviar por ela) e, se falhar, retorna a reserva e espera 5, 10,
//     20 min antes de tentar de novo;
//   - as duas fora: alterna entre elas a cada 1 min (a rede de socorro abre
//     depois de 3 min sem nenhuma, como antes); todo boot comeca na principal.
// A reserva vem pela USB (SSID2/SENHA2) ou pelo painel (comando "rede" com
// rede2_*, assinado). Nada da reserva e gravado sem a principal confirmada.
// Um ESP32 por maquina: le 1 contato de rele, guarda cada ciclo na flash
// (com data/hora do RTC) e ENVIA ao servidor local (mini-PC) pela rede
// Wi-Fi dedicada - POST /api/v2/coletor, assinado com a chave propria do
// aparelho (HMAC-SHA256). Quem diz qual maquina e qual e o SERVIDOR (o
// aparelho e "adotado" pelo painel); o firmware e o mesmo para todos.
//
// O "Coletor Coletivo" (ate 4 maquinas num ESP32) tem o firmware 3.5.0 em
// firmware/coletor_coletivo/ (sketch separado; a mesma rede reserva).
//
// Contrato com o servidor: docs/firmware.md, secao "Firmware 4.0", e
// docs/plano-2.0.md secoes 7 e 8. Resumo:
//   - corpo {"v":2,"dispositivo":"esp-<MAC>","perfil":"unitario",...};
//   - X-Ts (epoch UTC) + X-Assinatura = HMAC(chave, X-Ts + "." + corpo);
//   - 200 adotado -> apaga da flash so ate "ack_ate"; nao adotado -> guarda
//     tudo; 401 "relogio" -> acerta a hora com a do servidor e reenvia;
//     falhas -> espera dobrando (2 s -> 60 s) com atraso aleatorio.
//
// Ligacao (docs/firmware.md):
//   GPIO 4 (D4)  contato do rele da maquina (INPUT_PULLUP, fecha p/ GND = ligada)
//            - escolha do usuario em 01/12/2026 (era o GPIO 16 ate o 4.0.0-alfa.1).
//              Outros pinos bons para a entrada: 13, 14, 25, 26, 27, 32, 33.
//            - na instalacao definitiva: optoacoplador ou pull-up 4,7k + 100nF
//   GPIO 21/22  RTC DS3231 (SDA/SCL), alimentado em 3,3 V
//   GPIO 2   LED: aceso = maquina ligada; piscando rapido = "identificar"
//   GPIO 0   botao BOOT: segurar 5 s liga a rede de socorro (COLETOR-xxxxxx)
//
// Provisionamento (ferramentas/provisionar_coletor.py, pela USB a 115200):
//   ID | STATUS | SSID <rede> | SENHA <senha> | SSID2/SENHA2 (reserva, 4.1.0) | SERVIDOR <http://ip[:porta]>
//   CHAVE <64 hex> | APSENHA <senha> | HORA <epoch local> | REINICIAR
//   SIM 1 | SIM 0 | SIM -   (bancada: simula a maquina ligada/desligada/real)
//
// Atualizacao pelo Wi-Fi (4.0.0-alfa.3): o painel pede "ota" na resposta de um
// envio, com ota_url (o .bin no proprio servidor local), ota_sha256 e
// ota_versao. O aparelho baixa, confere o SHA-256 ANTES de ativar a imagem
// nova (diferente = descarta e segue na versao atual) e reinicia. O resultado
// vai na saude ("ota": ok / o erro).
// 4.0.0-alfa.5 (atualizacao segura): a imagem nova so vale depois do primeiro
// envio aceito pelo servidor - travou, reiniciou ou ficou 10 min sem enviar,
// o bootloader volta para a anterior (saude: "ota_pendente", "ota_voltou").
// Com a maquina ligada, espera ela parar (no maximo 1 h).
// 4.0.0-alfa.7 (troca de rede pelo painel): a resposta do servidor pode trazer
// "comando":"rede" com a rede nova (rede_ssid em hex), a senha cifrada
// (rede_senha: XOR com HMAC-SHA256(chave, ts."senha|<bloco>")) e a assinatura
// (rede_assinatura = HMAC(chave, ts."rede|<ssid>|<senha>")). Conferida, o
// aparelho testa a rede nova por REDE_TESTE_MS SEM grava-la: so grava depois
// de um envio aceito pelo servidor por ela. Nao conseguiu (ou reiniciou no
// meio): volta para a rede antiga. O resultado vai na saude ("rede_troca").
//
// 4.0.0-alfa.6: depois de gravar a imagem nova, ignora outro "ota" ate
// reiniciar (a campanha repete o pedido a cada envio); a espera da maquina
// parar recomeca se os pedidos pararam por mais de 5 min.
//
// Cadastro sem USB (4.0.0-alfa.4):
//   - pelo painel: o computador da fabrica entra na rede de socorro
//     COLETOR-xxxxxx (senha "coletor-xxxxxx" enquanto sem configuracao) e manda
//     POST /provisionar {ssid, senha, servidor, chave, apsenha, hora};
//   - pelo celular: na rede de socorro, a pagina http://192.168.4.1 grava so a
//     rede Wi-Fi (e o servidor, por padrao http://painel.local). Sem chave, o
//     aparelho cria a propria e pede cadastro (POST /api/v2/coletor/cadastro);
//     ele aparece no painel "aguardando aprovacao" - adotar = aprovar.
// "*.local" no servidor e resolvido por mDNS (o painel anuncia painel.local).
//
// 4.0.0-alfa.9 (acha o servidor sozinho): o computador da fabrica pode mudar
// de IP (DHCP do roteador) e o coletor nao pode depender disso. Depois de
// FALHAS_PROCURAR envios sem resposta do servidor, o coletor experimenta, um
// por vez: (1) o "farol" - o painel avisa a rede a cada 5 s por UDP
// (broadcast "PAINEL-COLETORES 1 <porta>" na porta DESCOBERTA_PORTA do .env);
// (2) o nome do painel (SERVIDOR_PADRAO, ex. painel.local) perguntado de novo
// pelo mDNS; (3) o servidor configurado. Um endereco que nao foi configurado
// por alguem so vale se a resposta trouxer "srv_assinatura" =
// HMAC(chave do aparelho, X-Ts."servidor|<id>") - so o painel desta fabrica
// tem a chave; sem ela nada da resposta e usado (nem ack, nem hora, nem
// comando). O endereco achado fica gravado (NVS "srvok") e vale ate falhar.
//
// 4.0.0-alfa.10 (caminho duplo - docs/plano-comunicacao-redundante.md): alem
// do servidor local, o coletor envia os mesmos pedidos assinados DIRETO para a
// VPS (NUVEM_URL do .env, POST <NUVEM_URL>/api/v2/coletor, por HTTPS conferido
// pelo certificado raiz em certificados.h - nunca em modo inseguro). Com o
// computador da fabrica desligado, quem acessa de fora continua vendo os
// dados. Uma tarefa propria (tarefaNuvem): uma VPS lenta ou fora nunca atrasa
// o envio ao servidor local. Cada servidor tem o seu cursor: "apagado" (ack do
// servidor local, como antes) e "nuvem" (ack da VPS); cada um recebe a partir
// do seu. A memoria e um anel: a VPS atrasada nunca impede gravar ciclos (o
// computador da fabrica repassa o historico a VPS de qualquer forma). O ack
// da VPS so vale com a resposta assinada (srv_assinatura). "desconhecido" =
// o computador da fabrica ainda nao mandou o cadastro deste coletor a VPS:
// tenta de novo em 5 min. NUVEM_URL vazia = so o servidor local (como antes).
//
// Sem watchdog customizado, de proposito (instavel no nucleo 3.3.12 - ver
// docs/firmware.md "Watchdog: removido de proposito").
// =====================================================================

#if !__has_include("segredos.h")
#error "Falta segredos.h: rode  python ferramentas/gerar_segredos.py  (gera a partir do .env)"
#endif
#include "segredos.h" // SERVIDOR_PADRAO (PAINEL_NOME_REDE do .env), DESCOBERTA_PORTA e NUVEM_URL
#ifndef SEGREDOS_NUVEM
#error "segredos.h antigo (sem NUVEM_URL): rode  python ferramentas/gerar_segredos.py"
#endif
#include "certificados.h" // certificado raiz da VPS (publico, o mesmo do Coletor Coletivo)
#ifndef DESCOBERTA_PORTA
#error "segredos.h antigo (sem DESCOBERTA_PORTA): rode  python ferramentas/gerar_segredos.py"
#endif
#include <Preferences.h>
#include <Wire.h>
#include <LittleFS.h>
#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <ESPmDNS.h>
#include <WiFiUdp.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <time.h>
#include <sys/time.h>
#include "mbedtls/md.h"
#include "mbedtls/sha256.h"
#include <Update.h>
#include "esp_ota_ops.h"
#include <NetworkClientSecure.h>  // 4.0.0-alfa.10: envio direto a VPS

const char *FIRMWARE_VERSAO = "4.1.0";

// ---- pinos ----
const uint8_t PINO_ENTRADA = 4;  // GPIO 4 (D4) - 01/12/2026: era 16 (ver o cabecalho)
const uint8_t PINO_LED = 2;
const uint8_t PINO_BOTAO = 0;
const uint8_t PINO_SDA = 21;
const uint8_t PINO_SCL = 22;
const uint8_t ENDERECO_RTC = 0x68;

// ---- tempos e limites ----
const long FUSO_HORARIO_S = -3L * 3600L;  // horario de Brasilia: o RTC guarda a hora LOCAL (como no 3.x)
const unsigned long INTERVALO_SALVAMENTO_MS = 30000UL;  // progresso do ciclo na NVS (maquina ligada)
const unsigned long INTERVALO_RESYNC_RTC_MS = 600000UL;
const uint32_t LIMITE_QUEDA_CONTINUA_S = 600;
const float DURACAO_MINIMA_VALIDA_S = 0.5;
const uint32_t CAPACIDADE_REGISTROS = 20000;  // 20000 x 24 bytes = 480 KB
const char *ARQUIVO_CICLOS = "/ciclos.bin";
const uint32_t MAX_CICLOS_POR_ENVIO = 50;
const unsigned long ESPERA_MIN_MS = 2000UL;
const unsigned long ESPERA_MAX_MS = 60000UL;
const unsigned long TENTAR_WIFI_MS = 15000UL;
const unsigned long AP_SEM_REDE_MS = 3UL * 60UL * 1000UL;   // 3 min sem a rede dedicada -> rede de socorro (4.0.0-alfa.7; era 10)
const unsigned long AP_PAINEL_MS = 30UL * 60UL * 1000UL;    // 4.0.0-alfa.8: rede propria aberta pelo painel (diagnostico)
const unsigned long AP_DURACAO_MS = 15UL * 60UL * 1000UL;   // a rede de socorro desliga sozinha (sem ninguem nela)
const unsigned long BOTAO_AP_MS = 5000UL;
const int RSSI_TROCAR_AP = -75;
const unsigned long RSSI_FRACO_POR_MS = 120000UL;
// 4.1.0: rede reserva (ver o cabecalho)
const unsigned long RESERVA_SEM_REDE_MS = 60000UL;    // a rede em uso nao conecta por 1 min -> a outra
const unsigned long RESERVA_SEM_ROTA_MS = 120000UL;   // principal conectada, painel E VPS calados por 2 min
const unsigned long RESERVA_VARRER_MS = 60000UL;      // na reserva: procura a principal a cada 1 min
const uint8_t RESERVA_VISTAS = 3;                     // vista com sinal bom 3 vezes seguidas -> volta
const int RSSI_VOLTAR = -78;
const unsigned long VOLTA_TESTE_MS = 60000UL;         // a volta tem 1 min para enviar pela principal
const unsigned long VOLTA_RECUO_MIN_MS = 5UL * 60UL * 1000UL;
const unsigned long VOLTA_RECUO_MAX_MS = 20UL * 60UL * 1000UL;
const unsigned long IDENTIFICAR_MS = 30000UL;
const uint32_t HEAP_MINIMO_SEGURO = 16000;
const uint8_t MAX_BOOTS_GUARDADOS = 8;

// ---- flags do ciclo (mesmo formato do 3.x) ----
const uint8_t FLAG_CURTO = 0x01;
const uint8_t FLAG_SIMULADO = 0x02;
const uint8_t FLAG_RECUPERADO = 0x04;
const uint8_t FLAG_SEM_HORA = 0x08;
const uint8_t FLAG_HORA_RELATIVA = 0x10;  // sem hora ainda: inicioEpoch = segundos desde o boot, reservado = boot

struct RegistroCiclo {
  uint32_t id;
  uint32_t ciclo;
  uint32_t inicioEpoch;
  uint32_t fimEpoch;
  uint32_t duracaoDecimos;
  uint8_t maquina;  // sempre 1 (o servidor diz qual maquina e)
  uint8_t flags;
  uint16_t reservado;
};

struct EstadoPersistido {
  uint32_t contadorCiclos;
  uint32_t totalSegundosLigado;
  uint32_t cicloAtualSegundos;
  uint32_t estadoLigado;
  uint32_t inicioEpoch;
};

struct DataHora {
  uint16_t ano;
  uint8_t mes, dia, hora, minuto, segundo;
};

Preferences prefs;
WebServer servidorWeb(80);
SemaphoreHandle_t mutexFlash = nullptr;
TaskHandle_t tarefaRedeHandle = nullptr;

// ---- configuracao (NVS, gravada no provisionamento) ----
String cfgSsid, cfgSenha, cfgServidor, cfgChave, cfgApSenha;
String cfgSsid2, cfgSenha2;  // 4.1.0: rede reserva (vazia = sem reserva)
volatile uint16_t cfgIntervaloS = 10;
volatile uint16_t cfgDebounceMs = 1000;

// ---- identidade ----
String idDispositivo;  // "esp-<MAC 12 hex>"
String etiqueta;       // "CI-<6 ultimos do MAC>"
uint32_t contagemBoots = 0;
esp_reset_reason_t motivoReset;

// ---- maquina ----
bool ligada = false;
bool leituraEstavel = false;
unsigned long instanteMudanca = 0;
unsigned long instanteInicioCiclo = 0;
uint32_t inicioEpochCiclo = 0;
unsigned long instanteEstado = 0;
uint32_t contadorCiclos = 0;
uint32_t totalSegundosLigado = 0;
unsigned long ultimoSalvamentoMs = 0;
int8_t simulacao = -1;  // -1 = contato real; 0/1 = simulado (bancada)

// ---- relogio ----
bool rtcPresente = false;
volatile bool horaValida = false;
uint32_t epochBase = 0;
unsigned long millisBase = 0;
unsigned long ultimoResyncRtcMs = 0;
volatile uint32_t ciclosSemHoraNesteBoot = 0;

// ---- armazenamento ----
bool armazenamentoOk = false;
volatile uint32_t ultimoIdCiclo = 0;
volatile uint32_t apagadoAte = 0;  // ja confirmado pelo servidor (ack) e liberado

// ---- rede e envio (escritos pela tarefa de rede) ----
volatile bool wifiOk = false;
volatile bool apAtivo = false;
volatile bool pedidoAp = false;
// 4.0.0-alfa.8: o painel abre/fecha a rede propria (comandos "ap_abrir"/"ap_fechar")
volatile bool pedidoApPainel = false;
volatile bool pedidoFecharAp = false;
unsigned long apPainelAte = 0;  // 0 = nao foi o painel que abriu (ou o prazo acabou)
volatile uint32_t quedasWifi = 0;
volatile int8_t adotado = -1;  // -1 = ainda sem resposta; 0 = nao adotado; 1 = adotado
volatile unsigned long ultimoEnvioOkMs = 0;
volatile uint32_t enviosOk = 0;
volatile uint32_t enviosFalhos = 0;
volatile unsigned long identificarAte = 0;
volatile unsigned long reiniciarEmMs = 0;
char erroEnvio[96] = "";
char resultadoOta[80] = "";  // ultima atualizacao pelo Wi-Fi ("" = nenhuma neste boot)
// 4.0.0-alfa.5: atualizacao segura. A imagem nova so se marca como boa
// depois do primeiro envio aceito pelo servidor; se travar, reiniciar ou nao
// conseguir enviar em OTA_CONFIRMAR_MAX_MS, o bootloader volta sozinho para
// a versao anterior. Com a maquina ligada a atualizacao espera ate ela parar
// (no maximo OTA_ADIAR_MAX_MS - depois vai assim mesmo: o ciclo em andamento
// e salvo antes de reiniciar).
const unsigned long OTA_CONFIRMAR_MAX_MS = 10UL * 60UL * 1000UL;
const unsigned long OTA_ADIAR_MAX_MS = 60UL * 60UL * 1000UL;
bool otaPendente = false;            // rodando a imagem nova, ainda sem confirmar
unsigned long otaPendenteDesdeMs = 0;
bool otaVoltou = false;              // uma imagem anterior falhou e o aparelho voltou para esta
unsigned long otaAdiadaDesdeMs = 0;  // 0 = nenhuma atualizacao esperando a maquina parar
// 4.0.0-alfa.6: ultimo pedido adiado. Sem pedido novo por OTA_ADIADA_ESQUECER_MS
// (a campanha parou, foi encerrada ou o aparelho foi pulado), a espera
// recomeca do zero no proximo pedido - nunca reinicia no meio de um ciclo
// por causa de um adiamento de horas ou dias atras.
unsigned long otaAdiadaUltimoMs = 0;
const unsigned long OTA_ADIADA_ESQUECER_MS = 5UL * 60UL * 1000UL;
bool otaGravada = false;  // 4.0.0-alfa.6: imagem nova gravada neste boot (reinicio agendado)

// O nucleo (CONFIG_APP_ROLLBACK_ENABLE) confirmaria a imagem nova logo no
// boot; assim a confirmacao fica com o firmware (confirmarOta).
extern "C" bool verifyRollbackLater() { return true; }
volatile bool chavePropria = false;   // a chave foi criada aqui (cadastro pelo celular)
volatile bool chaveAprovada = true;   // false = esperando aprovacao no painel
IPAddress ipServidorLocal;            // servidor "*.local" resolvido por mDNS
String hostServidorLocal;
// 4.0.0-alfa.9: achar o servidor sozinho (ver o cabecalho)
const uint8_t FALHAS_PROCURAR = 3;               // envios sem resposta antes de procurar
const unsigned long FAROL_VALIDO_MS = 60000UL;   // farol mais velho que isso nao vale

// 4.0.0-alfa.10: caminho duplo (envio direto a VPS) - ver o cabecalho
const unsigned long NUVEM_INTERVALO_MS = 10000UL;       // em dia: confere a cada 10 s
const unsigned long NUVEM_ESPERA_MAX_MS = 120000UL;     // falhando: espera dobra ate 2 min
const unsigned long NUVEM_DESCONHECIDO_MS = 300000UL;   // VPS ainda sem o cadastro deste coletor: 5 min
volatile uint32_t nuvemAte = 0;                // ultimo id confirmado pela VPS (NVS "nuvem")
volatile unsigned long nuvemUltimoOkMs = 0;    // ultimo envio aceito pela VPS (0 = nenhum desde o boot)
volatile uint32_t nuvemEnviosOk = 0, nuvemFalhas = 0;
volatile bool nuvemDesconhecido = false;
char nuvemErro[96] = "";
uint32_t seqNuvem = 0;
TaskHandle_t tarefaNuvemHandle = nullptr;
NetworkClientSecure *nuvemCliente = nullptr;
HTTPClient *nuvemHttp = nullptr;
bool nuvemAtiva() { return NUVEM_URL[0] != '\0'; }
WiFiUDP udpFarol;
bool udpFarolAberto = false;
IPAddress farolIp;
uint16_t farolPorta = 0;
unsigned long farolMs = 0;   // 0 = nenhum farol ouvido
String srvAchado;            // "http://ip[:porta]" achado e confirmado (NVS "srvok"); "" = o configurado
String srvTeste;             // candidato em teste no proximo envio
char origemAchado[8] = "";   // "farol" | "mdns"
char origemTeste[8] = "";
uint8_t falhasServidor = 0;  // envios sem resposta do servidor (zera no envio aceito)
uint8_t candidatoVez = 0;    // revezamento: farol -> mDNS -> configurado
uint32_t servidorTrocas = 0;
uint32_t seqEnvio = 0;
uint8_t resets1h = 0;

// =====================================================================
// Relogio (DS3231). "epoch" = segundos desde 1970 na hora LOCAL (sem fuso),
// como no firmware 3.x. Para o servidor (X-Ts, "hora") vai em UTC.
// =====================================================================
uint8_t bcdParaDec(uint8_t v) { return (v >> 4) * 10 + (v & 0x0F); }
uint8_t decParaBcd(uint8_t v) { return ((v / 10) << 4) | (v % 10); }

uint32_t paraEpoch(const DataHora &d) {
  int32_t ano = d.ano - (d.mes <= 2 ? 1 : 0);
  int32_t era = ano / 400;
  uint32_t anoDaEra = ano - era * 400;
  uint32_t mesAjustado = d.mes > 2 ? d.mes - 3 : d.mes + 9;
  uint32_t diaDoAno = (153 * mesAjustado + 2) / 5 + d.dia - 1;
  uint32_t diaDaEra = anoDaEra * 365 + anoDaEra / 4 - anoDaEra / 100 + diaDoAno;
  uint32_t dias = era * 146097 + diaDaEra - 719468;
  return dias * 86400UL + d.hora * 3600UL + d.minuto * 60UL + d.segundo;
}

DataHora deEpoch(uint32_t t) {
  uint32_t z = t / 86400 + 719468;
  uint32_t segDoDia = t % 86400;
  uint32_t era = z / 146097;
  uint32_t diaDaEra = z - era * 146097;
  uint32_t anoDaEra = (diaDaEra - diaDaEra / 1460 + diaDaEra / 36524 - diaDaEra / 146096) / 365;
  uint32_t diaDoAno = diaDaEra - (365 * anoDaEra + anoDaEra / 4 - anoDaEra / 100);
  uint32_t mp = (5 * diaDoAno + 2) / 153;
  DataHora d;
  d.dia = diaDoAno - (153 * mp + 2) / 5 + 1;
  d.mes = mp < 10 ? mp + 3 : mp - 9;
  d.ano = anoDaEra + era * 400 + (d.mes <= 2 ? 1 : 0);
  d.hora = segDoDia / 3600;
  d.minuto = (segDoDia / 60) % 60;
  d.segundo = segDoDia % 60;
  return d;
}

// "AAAA-MM-DD HH:MM:SS" (dest com 20 bytes); 0 = "?"
void formatarEpoch(uint32_t t, char *dest) {
  if (t == 0) {
    strcpy(dest, "?");
    return;
  }
  DataHora d = deEpoch(t);
  snprintf(dest, 20, "%04u-%02u-%02u %02u:%02u:%02u", (unsigned)d.ano, (unsigned)d.mes, (unsigned)d.dia,
           (unsigned)d.hora, (unsigned)d.minuto, (unsigned)d.segundo);
}

int lerRegistroRtc(uint8_t reg) {
  Wire.beginTransmission(ENDERECO_RTC);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) return -1;
  if (Wire.requestFrom(ENDERECO_RTC, (uint8_t)1) != 1) return -1;
  return Wire.read();
}

bool escreverRegistroRtc(uint8_t reg, uint8_t valor) {
  Wire.beginTransmission(ENDERECO_RTC);
  Wire.write(reg);
  Wire.write(valor);
  return Wire.endTransmission() == 0;
}

bool lerRtc(uint32_t &epoch) {
  Wire.beginTransmission(ENDERECO_RTC);
  Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(ENDERECO_RTC, (uint8_t)7) != 7) return false;
  uint8_t r[7];
  for (uint8_t i = 0; i < 7; i++) r[i] = Wire.read();
  DataHora d;
  d.segundo = bcdParaDec(r[0] & 0x7F);
  d.minuto = bcdParaDec(r[1] & 0x7F);
  d.hora = bcdParaDec(r[2] & 0x3F);
  d.dia = bcdParaDec(r[4] & 0x3F);
  d.mes = bcdParaDec(r[5] & 0x1F);
  d.ano = 2000 + bcdParaDec(r[6]);
  if (d.mes < 1 || d.mes > 12 || d.dia < 1 || d.dia > 31 || d.hora > 23 || d.minuto > 59 || d.segundo > 59) return false;
  epoch = paraEpoch(d);
  return true;
}

bool gravarRtc(uint32_t epoch) {
  DataHora d = deEpoch(epoch);
  Wire.beginTransmission(ENDERECO_RTC);
  Wire.write(0x00);
  Wire.write(decParaBcd(d.segundo));
  Wire.write(decParaBcd(d.minuto));
  Wire.write(decParaBcd(d.hora));
  Wire.write(decParaBcd((epoch / 86400 + 4) % 7 + 1));
  Wire.write(decParaBcd(d.dia));
  Wire.write(decParaBcd(d.mes));
  Wire.write(decParaBcd(d.ano % 100));
  if (Wire.endTransmission() != 0) return false;
  int status = lerRegistroRtc(0x0F);
  if (status >= 0) escreverRegistroRtc(0x0F, status & ~0x80);  // limpa o OSF: hora confiavel
  return true;
}

uint32_t agoraEpoch() {
  if (!horaValida) return 0;
  return epochBase + (millis() - millisBase) / 1000UL;
}

uint32_t agoraUtc() { return horaValida ? (uint32_t)((int64_t)agoraEpoch() - FUSO_HORARIO_S) : 0; }

uint64_t segundosLigadoEsp() { return (uint64_t)(esp_timer_get_time() / 1000000LL); }

void corrigirCiclosSemHora();

void definirHora(uint32_t epoch, const char *origem) {
  if (rtcPresente && !gravarRtc(epoch)) Serial.println(F("# ERRO: falha ao gravar a hora no RTC"));
  epochBase = epoch;
  millisBase = millis();
  ultimoResyncRtcMs = millis();
  horaValida = true;
  struct timeval tv = {(time_t)((int64_t)epoch - FUSO_HORARIO_S), 0};
  settimeofday(&tv, nullptr);
  char texto[20];
  formatarEpoch(epoch, texto);
  Serial.print(F("# Relogio acertado ("));
  Serial.print(origem);
  Serial.print(F("): "));
  Serial.println(texto);
  corrigirCiclosSemHora();
}

void iniciarRelogio() {
  Wire.begin(PINO_SDA, PINO_SCL);
  Wire.setTimeOut(50);
  int status = lerRegistroRtc(0x0F);
  rtcPresente = status >= 0;
  if (!rtcPresente) {
    Serial.println(F("# AVISO: RTC DS3231 nao encontrado (SDA=21/SCL=22) - a hora vem do servidor"));
    return;
  }
  int controle = lerRegistroRtc(0x0E);  // EOSC = 0: o oscilador anda na bateria
  if (controle >= 0 && (controle & 0x80)) escreverRegistroRtc(0x0E, controle & ~0x80);
  uint32_t epoch;
  if ((status & 0x80) || !lerRtc(epoch) || epoch < paraEpoch({2024, 1, 1, 0, 0, 0})) {
    Serial.println(F("# AVISO: RTC sem hora valida (bateria?) - o servidor acerta no primeiro envio"));
    return;
  }
  epochBase = epoch;
  millisBase = millis();
  ultimoResyncRtcMs = millis();
  horaValida = true;
  struct timeval tv = {(time_t)((int64_t)epoch - FUSO_HORARIO_S), 0};
  settimeofday(&tv, nullptr);
}

void ressincronizarRtc() {
  uint32_t epoch;
  if (rtcPresente && lerRtc(epoch)) {
    epochBase = epoch;
    millisBase = millis();
  }
  ultimoResyncRtcMs = millis();
}

// =====================================================================
// Historico de ciclos na flash (LittleFS, buffer circular - mesmo formato
// do 3.x). O loop grava; a tarefa de rede le. mutexFlash protege o arquivo.
// =====================================================================
uint32_t primeiroIdNoBuffer(uint32_t ultimo) { return ultimo <= CAPACIDADE_REGISTROS ? 1 : ultimo - CAPACIDADE_REGISTROS + 1; }

size_t posicaoDoId(uint32_t id) { return ((id - 1) % CAPACIDADE_REGISTROS) * sizeof(RegistroCiclo); }

bool gravarRegistroNaFlash(const RegistroCiclo &r) {
  if (!armazenamentoOk) return false;
  xSemaphoreTake(mutexFlash, portMAX_DELAY);
  File f = LittleFS.exists(ARQUIVO_CICLOS) ? LittleFS.open(ARQUIVO_CICLOS, "r+") : LittleFS.open(ARQUIVO_CICLOS, "w+");
  bool ok = false;
  if (f) {
    size_t pos = posicaoDoId(r.id);
    size_t tamanho = f.size() - (f.size() % sizeof(RegistroCiclo));
    if (tamanho < pos) {
      RegistroCiclo vazio = {};
      f.seek(tamanho);
      while (tamanho < pos && f.write((const uint8_t *)&vazio, sizeof(vazio)) == sizeof(vazio)) tamanho += sizeof(vazio);
    }
    ok = f.seek(pos) && f.write((const uint8_t *)&r, sizeof(r)) == sizeof(r);
    f.close();
  }
  xSemaphoreGive(mutexFlash);
  return ok;
}

bool lerRegistroDaFlash(File &f, uint32_t id, RegistroCiclo &r) {
  if (!f.seek(posicaoDoId(id))) return false;
  if (f.read((uint8_t *)&r, sizeof(r)) != sizeof(r)) return false;
  return r.id == id;
}

void corrigirCiclosSemHora() {
  if (ciclosSemHoraNesteBoot == 0 || !horaValida || !armazenamentoOk) return;
  xSemaphoreTake(mutexFlash, portMAX_DELAY);
  File f = LittleFS.open(ARQUIVO_CICLOS, "r+");
  uint32_t corrigidos = 0;
  if (f) {
    uint32_t agora = agoraEpoch();
    uint32_t ligadoAgora = (uint32_t)segundosLigadoEsp();
    uint16_t boot = (uint16_t)(contagemBoots & 0xFFFF);
    uint32_t ultimo = ultimoIdCiclo;
    for (uint32_t id = max(primeiroIdNoBuffer(ultimo), menorCursor() + 1); id <= ultimo && id != 0; id++) {
      RegistroCiclo r;
      if (!lerRegistroDaFlash(f, id, r)) continue;
      if (!(r.flags & FLAG_HORA_RELATIVA) || r.reservado != boot || r.inicioEpoch > ligadoAgora) continue;
      uint32_t fim = agora - (ligadoAgora - r.inicioEpoch);
      r.fimEpoch = fim;
      r.inicioEpoch = fim - r.duracaoDecimos / 10UL;
      r.flags &= ~(FLAG_HORA_RELATIVA | FLAG_SEM_HORA);
      r.reservado = 0;
      if (f.seek(posicaoDoId(id)) && f.write((const uint8_t *)&r, sizeof(r)) == sizeof(r)) corrigidos++;
    }
    f.close();
  }
  ciclosSemHoraNesteBoot = 0;
  xSemaphoreGive(mutexFlash);
  if (corrigidos) {
    Serial.print(F("# Hora real calculada para "));
    Serial.print(corrigidos);
    Serial.println(F(" ciclo(s) gravados sem hora"));
  }
}

void montarObs(uint8_t flags, char *dest, size_t tamanho) {
  dest[0] = '\0';
  const char *nomes[] = {"CICLO_CURTO", "SIMULADO", "CICLO_RECUPERADO_APOS_QUEDA", "SEM_HORA"};
  const uint8_t bits[] = {FLAG_CURTO, FLAG_SIMULADO, FLAG_RECUPERADO, FLAG_SEM_HORA};
  for (uint8_t i = 0; i < 4; i++) {
    if (!(flags & bits[i])) continue;
    if (dest[0]) strlcat(dest, "+", tamanho);
    strlcat(dest, nomes[i], tamanho);
  }
}

// =====================================================================
// Maquina: estado na NVS (sobrevive a quedas) e fechamento dos ciclos
// =====================================================================
void salvarEstado(bool estaLigada, unsigned long cicloAtualSeg) {
  EstadoPersistido r;
  r.contadorCiclos = contadorCiclos;
  r.totalSegundosLigado = totalSegundosLigado;
  r.cicloAtualSegundos = cicloAtualSeg;
  r.estadoLigado = estaLigada ? 1 : 0;
  r.inicioEpoch = estaLigada ? inicioEpochCiclo : 0;
  if (prefs.putBytes("m1", &r, sizeof(r)) != sizeof(r)) Serial.println(F("# ERRO: falha ao gravar o estado na NVS"));
}

void avisarRede() {
  if (tarefaRedeHandle) xTaskNotifyGive(tarefaRedeHandle);  // envio imediato na mudanca
}

void registrarCiclo(unsigned long duracaoMs, uint32_t inicioEpoch, uint32_t fimEpoch, uint8_t flags) {
  contadorCiclos++;
  totalSegundosLigado += duracaoMs / 1000UL;
  if (!(flags & FLAG_RECUPERADO) && duracaoMs < DURACAO_MINIMA_VALIDA_S * 1000) flags |= FLAG_CURTO;
  if (inicioEpoch == 0 && fimEpoch != 0) inicioEpoch = fimEpoch - duracaoMs / 1000UL;
  if (fimEpoch == 0) flags |= FLAG_SEM_HORA;

  RegistroCiclo r = {};
  r.id = ultimoIdCiclo + 1;
  r.ciclo = contadorCiclos;
  r.inicioEpoch = inicioEpoch;
  r.fimEpoch = fimEpoch;
  r.duracaoDecimos = duracaoMs / 100UL;
  r.maquina = 1;
  r.flags = flags;
  bool horaRelativa = fimEpoch == 0 && !(flags & FLAG_RECUPERADO);
  if (horaRelativa) {
    r.flags |= FLAG_HORA_RELATIVA;
    r.inicioEpoch = (uint32_t)segundosLigadoEsp();
    r.reservado = (uint16_t)(contagemBoots & 0xFFFF);
  }
  if (gravarRegistroNaFlash(r)) {
    if (horaRelativa) ciclosSemHoraNesteBoot = ciclosSemHoraNesteBoot + 1;
    ultimoIdCiclo = r.id;
    prefs.putUInt("seq", ultimoIdCiclo);
  } else {
    Serial.println(F("# ERRO: falha ao gravar o ciclo na flash (LittleFS)"));
  }
  char ini[20], fim[20], obs[64];
  formatarEpoch(horaRelativa ? 0 : r.inicioEpoch, ini);
  formatarEpoch(r.fimEpoch, fim);
  montarObs(r.flags, obs, sizeof(obs));
  Serial.printf("CICLO,%lu,%lu,%s,%s,%.1f,%s\n", (unsigned long)r.id, (unsigned long)r.ciclo, ini, fim, duracaoMs / 1000.0, obs);
}

void mudarEstado(bool novoLigada, bool simulado) {
  ligada = novoLigada;
  instanteEstado = millis();
  if (novoLigada) {
    instanteInicioCiclo = millis();
    inicioEpochCiclo = agoraEpoch();
    Serial.println(simulado ? F("# [SIM] LIGOU") : F("# LIGOU"));
    salvarEstado(true, 0);
  } else {
    Serial.println(simulado ? F("# [SIM] DESLIGOU") : F("# DESLIGOU"));
    registrarCiclo(millis() - instanteInicioCiclo, inicioEpochCiclo, agoraEpoch(), simulado ? FLAG_SIMULADO : 0);
    salvarEstado(false, 0);
  }
  ultimoSalvamentoMs = millis();
  avisarRede();
}

bool lerContatoLigado() {
  if (simulacao >= 0) return simulacao == 1;
  return digitalRead(PINO_ENTRADA) == LOW;
}

// Recupera o ciclo que estava aberto quando o ESP32 desligou (mesma regra do 3.x).
void recuperarEstado() {
  uint32_t agora = agoraEpoch();
  bool ligadaNoBoot = lerContatoLigado();
  leituraEstavel = ligadaNoBoot;
  EstadoPersistido salvo = {};
  bool temHistorico = prefs.getBytesLength("m1") == sizeof(salvo) && prefs.getBytes("m1", &salvo, sizeof(salvo)) == sizeof(salvo);
  bool pendente = temHistorico && salvo.estadoLigado == 1;
  if (temHistorico) {
    contadorCiclos = salvo.contadorCiclos;
    totalSegundosLigado = salvo.totalSegundosLigado;
  }
  bool sabeDecorrido = pendente && salvo.inicioEpoch != 0 && agora >= salvo.inicioEpoch;
  uint32_t decorrido = sabeDecorrido ? agora - salvo.inicioEpoch : salvo.cicloAtualSegundos;
  bool quedaLonga = sabeDecorrido && decorrido > salvo.cicloAtualSegundos + LIMITE_QUEDA_CONTINUA_S;
  if (pendente && (!ligadaNoBoot || quedaLonga)) {
    uint32_t inicio = salvo.inicioEpoch;
    registrarCiclo(salvo.cicloAtualSegundos * 1000UL, inicio, inicio ? inicio + salvo.cicloAtualSegundos : 0, FLAG_RECUPERADO);
    salvarEstado(false, 0);
    pendente = false;
  }
  ligada = ligadaNoBoot;
  if (ligadaNoBoot) {
    if (pendente) {
      instanteInicioCiclo = millis() - decorrido * 1000UL;
      inicioEpochCiclo = salvo.inicioEpoch ? salvo.inicioEpoch : (agora ? agora - decorrido : 0);
    } else {
      instanteInicioCiclo = millis();
      inicioEpochCiclo = agora;
    }
    salvarEstado(true, (millis() - instanteInicioCiclo) / 1000UL);
    instanteEstado = instanteInicioCiclo;
  } else {
    instanteEstado = millis();
  }
  ultimoSalvamentoMs = millis();
}

// =====================================================================
// Configuracao e identidade
// =====================================================================
void carregarConfig() {
  cfgSsid = prefs.getString("ssid", "");
  cfgSenha = prefs.getString("senha", "");
  cfgServidor = prefs.getString("servidor", SERVIDOR_PADRAO);
  cfgChave = prefs.getString("chave", "");
  cfgApSenha = prefs.getString("apsenha", "");
  cfgSsid2 = prefs.getString("ssid2", "");
  cfgSenha2 = prefs.getString("senha2", "");
  // 4.0.0-alfa.9: o servidor achado sozinho so vale para o servidor configurado
  // de quando foi achado (preparar de novo ou trocar o servidor o descarta)
  srvAchado = prefs.getString("srvcfg", "") == cfgServidor ? prefs.getString("srvok", "") : String("");
  if (srvAchado == cfgServidor || !srvAchado.startsWith("http://")) srvAchado = "";
  if (srvAchado.length()) strlcpy(origemAchado, prefs.getString("srvorg", "").c_str(), sizeof(origemAchado));
  cfgIntervaloS = constrain(prefs.getUShort("intv", 10), 5, 60);
  cfgDebounceMs = constrain(prefs.getUShort("deb", 1000), 100, 10000);
  chavePropria = prefs.getBool("chloc", false);
  chaveAprovada = !chavePropria || prefs.getBool("chapr", false);
}

bool redeConfigurada() { return cfgSsid.length() > 0; }

bool provisionado() { return cfgChave.length() == 64 && cfgSsid.length() > 0; }

void iniciarIdentidade() {
  uint8_t mac[6];
  uint64_t efuse = ESP.getEfuseMac();  // MAC de fabrica (eFuse): estavel, nao muda a cada boot
  for (uint8_t i = 0; i < 6; i++) mac[i] = (efuse >> (8 * i)) & 0xFF;
  char texto[24];
  snprintf(texto, sizeof(texto), "esp-%02X%02X%02X%02X%02X%02X", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  idDispositivo = texto;
  snprintf(texto, sizeof(texto), "CI-%02X%02X%02X", mac[3], mac[4], mac[5]);
  etiqueta = texto;
}

void iniciarArmazenamento() {
  armazenamentoOk = LittleFS.begin(true);
  if (!armazenamentoOk) Serial.println(F("# ERRO: LittleFS nao montou (esquema de particao sem SPIFFS/LittleFS?)"));
  ultimoIdCiclo = prefs.getUInt("seq", 0);
  // 4.0.0-alfa.4: o ciclo vai para a flash ANTES de o contador ir para a NVS.
  // Faltou energia entre os dois? O registro seguinte ja esta na flash: o
  // contador avanca sobre ele (senao o proximo ciclo reusaria o mesmo id e o
  // servidor o tomaria por repetido). A posicao de "seq+1" so guarda esse id
  // se ele foi gravado de fato (senao guarda um id antigo do buffer ou nada).
  if (armazenamentoOk) {
    File f = LittleFS.open(ARQUIVO_CICLOS, "r");
    if (f) {
      RegistroCiclo r;
      uint32_t recuperados = 0;
      while (recuperados < CAPACIDADE_REGISTROS && lerRegistroDaFlash(f, ultimoIdCiclo + 1, r)) {
        ultimoIdCiclo++;
        recuperados++;
      }
      f.close();
      if (recuperados) {
        prefs.putUInt("seq", ultimoIdCiclo);
        Serial.print(F("# Contador de ciclos recuperado da flash: +"));
        Serial.println(recuperados);
      }
    }
  }
  apagadoAte = min(prefs.getUInt("apagado", 0), (uint32_t)ultimoIdCiclo);
  // 4.0.0-alfa.10: sem cursor da VPS gravado (vindo da alfa.9), comeca do ack
  // local - o que o servidor local ja tem, ele repassa a VPS pelo historico
  nuvemAte = prefs.isKey("nuvem") ? min(prefs.getUInt("nuvem", 0), (uint32_t)ultimoIdCiclo) : apagadoAte;
}

// 4.0.0-alfa.10: o mais atrasado dos dois servidores (VPS desligada = so o local)
uint32_t menorCursor() { return nuvemAtiva() ? min((uint32_t)apagadoAte, (uint32_t)nuvemAte) : (uint32_t)apagadoAte; }

// Reinicios na ultima hora (alerta "reinicios" do servidor): guarda a hora
// dos ultimos boots. Boot sem hora valida nao entra na conta.
void registrarBoot() {
  uint32_t boots[MAX_BOOTS_GUARDADOS] = {0};
  if (prefs.getBytesLength("rbt") == sizeof(boots)) prefs.getBytes("rbt", boots, sizeof(boots));
  uint32_t agora = agoraEpoch();
  if (agora) {
    memmove(boots + 1, boots, sizeof(uint32_t) * (MAX_BOOTS_GUARDADOS - 1));
    boots[0] = agora;
    prefs.putBytes("rbt", boots, sizeof(boots));
  }
  resets1h = 0;
  for (uint8_t i = 1; i < MAX_BOOTS_GUARDADOS; i++)  // o boot atual nao conta como reinicio
    if (agora && boots[i] && agora >= boots[i] && agora - boots[i] <= 3600) resets1h++;
}

const char *codigoReset(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON: return "power_on";
    case ESP_RST_EXT: return "externo";
    case ESP_RST_SW: return "software";
    case ESP_RST_PANIC: return "panic";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT: return "watchdog";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_DEEPSLEEP: return "deep_sleep";
    default: return "desconhecido";
  }
}

// =====================================================================
// Wi-Fi (tarefa de rede, nucleo 0): entra no AP de MELHOR sinal da rede
// dedicada; troca de AP com sinal fraco por 2 min ou 3 envios falhos
// seguidos; rede de socorro (COLETOR-xxxxxx) pelo botao ou sem rede.
// =====================================================================
unsigned long semRedeDesde = 0;
unsigned long ultimaTentativaWifi = 0;
// 4.0.0-alfa.7: troca de rede pelo painel (ver o cabecalho)
const unsigned long REDE_TESTE_MS = 3UL * 60UL * 1000UL;
String redeAntigaSsid, redeAntigaSenha;
unsigned long redeTesteDesde = 0;  // 0 = sem teste
bool redeTesteConectou = false;
long ultimoTsRede = 0;
char resultadoRede[24] = "";       // "testando" | "ok" | "falhou:<motivo>"
String resultadoRedeSsid;
unsigned long apLigadoEm = 0;
unsigned long fracoDesde = 0;
uint8_t falhasSeguidas = 0;
// 4.1.0: rede reserva
bool naReserva = false;
unsigned long tentandoDesde = 0;   // inicio da tentativa (desconectado) na rede em uso
unsigned long naRedeDesde = 0;     // desde quando esta na rede em uso (reconectar nao zera)
unsigned long reservaDesde = 0;
char reservaMotivo[12] = "";       // "sem_rede" | "sem_rota" | "volta"
uint8_t vistasPrincipal = 0;
unsigned long proximaVarredura = 0;
unsigned long voltaTesteDesde = 0; // 0 = nao esta testando a volta
unsigned long voltaRecuo = VOLTA_RECUO_MIN_MS;
volatile uint32_t trocasRede = 0;
bool temReserva() { return cfgSsid2.length() && cfgSsid2 != cfgSsid && !redeTesteDesde; }

void ligarAp(const char *motivo) {
  if (apAtivo) {
    apLigadoEm = millis();
    return;
  }
  String nome = String("COLETOR-") + etiqueta.substring(3);
  String senha = cfgApSenha.length() >= 8 ? cfgApSenha : String("coletor-") + etiqueta.substring(3);
  WiFi.mode(WIFI_AP_STA);
  WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1), IPAddress(255, 255, 255, 0));
  if (WiFi.softAP(nome.c_str(), senha.c_str(), 6, false, 2)) {
    apAtivo = true;
    apLigadoEm = millis();
    Serial.print(F("# Rede de socorro ligada ("));
    Serial.print(motivo);
    Serial.print(F("): "));
    Serial.print(nome);
    Serial.println(F(" -> http://192.168.4.1"));
  }
}

bool apPeloPainel() { return apPainelAte && (long)(apPainelAte - millis()) > 0; }

void desligarAp() {
  apPainelAte = 0;
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  apAtivo = false;
  Serial.println(F("# Rede de socorro desligada"));
}

void conectarMelhorAp() {
  if (!cfgSsid.length()) return;
  if (naReserva && !temReserva()) naReserva = false;
  const String &ssid = naReserva ? cfgSsid2 : cfgSsid;
  const String &senha = naReserva ? cfgSenha2 : cfgSenha;
  int n = WiFi.scanNetworks(false, false, false, 200);
  int melhor = -1;
  for (int i = 0; i < n; i++) {
    if (WiFi.SSID(i) == ssid && (melhor < 0 || WiFi.RSSI(i) > WiFi.RSSI(melhor))) melhor = i;
  }
  if (melhor >= 0) {
    uint8_t bssid[6];
    memcpy(bssid, WiFi.BSSID(melhor), 6);
    int canal = WiFi.channel(melhor);
    WiFi.scanDelete();
    WiFi.begin(ssid.c_str(), senha.c_str(), canal, bssid);
  } else {
    WiFi.scanDelete();
    WiFi.begin(ssid.c_str(), senha.c_str());
  }
  for (uint8_t i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) vTaskDelay(pdMS_TO_TICKS(250));
}

// 4.1.0: troca entre a principal e a reserva (so na tarefa de rede)
void trocarRede(bool reserva, const char *motivo) {
  naReserva = reserva;
  trocasRede = trocasRede + 1;
  tentandoDesde = millis();
  naRedeDesde = millis();
  falhasSeguidas = 0;
  fracoDesde = 0;
  if (reserva) {
    reservaDesde = millis() | 1;
    strlcpy(reservaMotivo, motivo, sizeof(reservaMotivo));
    vistasPrincipal = 0;
    proximaVarredura = millis() + (strcmp(motivo, "volta") == 0 ? voltaRecuo : RESERVA_VARRER_MS);
    Serial.print(F("# Indo para a rede reserva \""));
    Serial.print(cfgSsid2);
    Serial.print(F("\" (motivo: "));
    Serial.print(motivo);
    Serial.println(F(")"));
  } else {
    Serial.print(F("# Voltando para a rede principal \""));
    Serial.print(cfgSsid);
    Serial.println('"');
  }
  WiFi.disconnect(false, false);
  vTaskDelay(pdMS_TO_TICKS(200));
  ultimaTentativaWifi = millis() - TENTAR_WIFI_MS;  // tenta ja
}

// enviou (ao painel ou a VPS) depois do instante t?
bool enviouDepois(unsigned long t) {
  return (ultimoEnvioOkMs && (long)(ultimoEnvioOkMs - t) > 0) || (nuvemUltimoOkMs && (long)(nuvemUltimoOkMs - t) > 0);
}

void cuidarReserva(bool conectado) {
  if (!temReserva()) {
    if (naReserva) trocarRede(false, "");  // a reserva foi apagada (ou ha um teste de rede): principal
    voltaTesteDesde = 0;
    return;
  }
  // a volta para a principal em teste
  if (voltaTesteDesde) {
    // sem a VPS no firmware, o painel calado pode ser so o computador desligado: conectar basta
    if (conectado && (enviouDepois(voltaTesteDesde) || !nuvemAtiva())) {
      voltaTesteDesde = 0;
      voltaRecuo = VOLTA_RECUO_MIN_MS;
      reservaDesde = 0;
      reservaMotivo[0] = '\0';
      Serial.println(F("# De volta a rede principal (enviou por ela)"));
    } else if (millis() - voltaTesteDesde >= VOLTA_TESTE_MS) {
      voltaTesteDesde = 0;
      Serial.println(F("# A rede principal ainda nao funciona - de volta a reserva"));
      trocarRede(true, "volta");
      voltaRecuo = min(voltaRecuo * 2, VOLTA_RECUO_MAX_MS);
    }
    return;
  }
  if (!conectado) {
    if (!tentandoDesde) tentandoDesde = millis();
    if (millis() - tentandoDesde >= RESERVA_SEM_REDE_MS) trocarRede(!naReserva, "sem_rede");  // as duas fora: alterna
    return;
  }
  if (!naReserva) {
    // conectada, mas sem caminho: painel E VPS calados (sem a VPS no firmware,
    // o painel calado pode ser so o computador desligado: nao troca)
    unsigned long ref = naRedeDesde;
    if (ultimoEnvioOkMs && (long)(ultimoEnvioOkMs - ref) > 0) ref = ultimoEnvioOkMs;
    if (nuvemUltimoOkMs && (long)(nuvemUltimoOkMs - ref) > 0) ref = nuvemUltimoOkMs;
    if (nuvemAtiva() && millis() - ref >= RESERVA_SEM_ROTA_MS) trocarRede(true, "sem_rota");
    return;
  }
  // na reserva: procura a principal sem desconectar
  if ((long)(millis() - proximaVarredura) < 0) return;
  proximaVarredura = millis() + RESERVA_VARRER_MS;
  int n = WiFi.scanNetworks(false, false, false, 150);
  int melhor = -127;
  for (int i = 0; i < n; i++)
    if (WiFi.SSID(i) == cfgSsid && WiFi.RSSI(i) > melhor) melhor = WiFi.RSSI(i);
  WiFi.scanDelete();
  vistasPrincipal = melhor >= RSSI_VOLTAR ? vistasPrincipal + 1 : 0;
  if (vistasPrincipal >= RESERVA_VISTAS) {
    vistasPrincipal = 0;
    voltaTesteDesde = millis() | 1;
    trocarRede(false, "");
  }
}

void gerenciarWifi() {
  bool conectado = WiFi.status() == WL_CONNECTED;
  if (conectado != wifiOk) {
    wifiOk = conectado;
    if (conectado) {
      semRedeDesde = 0;
      tentandoDesde = 0;
      if (!naRedeDesde) naRedeDesde = millis();
      if (redeTesteDesde && WiFi.SSID() == cfgSsid) redeTesteConectou = true;
      MDNS.end();
      MDNS.begin(etiqueta.c_str());  // necessario para resolver "painel.local"
      hostServidorLocal = "";
      udpFarol.stop();  // 4.0.0-alfa.9: escuta o farol do painel
      udpFarolAberto = udpFarol.begin(DESCOBERTA_PORTA);
      Serial.print(naReserva ? F("# Conectado a rede RESERVA - IP ") : F("# Conectado a rede dedicada - IP "));
      Serial.print(WiFi.localIP());
      Serial.print(F(", AP "));
      Serial.print(WiFi.BSSIDstr());
      Serial.print(F(", sinal "));
      Serial.print(WiFi.RSSI());
      Serial.println(F(" dBm"));
    } else {
      quedasWifi = quedasWifi + 1;
      semRedeDesde = millis();
      tentandoDesde = millis();
      Serial.println(F("# Rede dedicada caiu"));
    }
  }
  if (!conectado) {
    if (!semRedeDesde) semRedeDesde = millis();
    if (cfgSsid.length() && millis() - ultimaTentativaWifi >= TENTAR_WIFI_MS) {
      ultimaTentativaWifi = millis();
      conectarMelhorAp();
    }
    // 4.0.0-alfa.7: testando uma rede nova, a de socorro espera o resultado
    if (!apAtivo && !redeTesteDesde && (!cfgSsid.length() || millis() - semRedeDesde >= AP_SEM_REDE_MS)) {
      ligarAp(cfgSsid.length() ? "sem a rede dedicada" : "sem configuracao");
    }
  } else {
    if (WiFi.RSSI() < RSSI_TROCAR_AP) {
      if (!fracoDesde) fracoDesde = millis();
    } else {
      fracoDesde = 0;
    }
    if ((fracoDesde && millis() - fracoDesde >= RSSI_FRACO_POR_MS) || falhasSeguidas >= 3) {
      Serial.println(fracoDesde ? F("# Sinal fraco ha 2 min - procurando um AP melhor") : F("# 3 envios falharam - reconectando"));
      fracoDesde = 0;
      falhasSeguidas = 0;
      WiFi.disconnect(false, false);
      vTaskDelay(pdMS_TO_TICKS(200));
      conectarMelhorAp();
    }
  }
  cuidarReserva(WiFi.status() == WL_CONNECTED);  // 4.1.0
  if (pedidoAp) {
    pedidoAp = false;
    ligarAp("botao");
  }
  if (pedidoApPainel) {  // 4.0.0-alfa.8: aberta pelo painel por 30 min (nao fecha com alguem conectado)
    pedidoApPainel = false;
    ligarAp("painel");
    apPainelAte = millis() + AP_PAINEL_MS;
    if (!apPainelAte) apPainelAte = 1;
  }
  if (pedidoFecharAp) {
    pedidoFecharAp = false;
    apPainelAte = 0;
    if (apAtivo && wifiOk) desligarAp();  // sem a rede dedicada ela e a de socorro: fica
  }
  if (apPainelAte && !apPeloPainel()) apPainelAte = 0;
  if (apAtivo && !apPainelAte && cfgSsid.length() && millis() - apLigadoEm >= AP_DURACAO_MS && WiFi.softAPgetStationNum() == 0 &&
      (wifiOk || millis() - semRedeDesde < AP_SEM_REDE_MS)) {
    desligarAp();
  }
}

// =====================================================================
// Envio ao servidor (push assinado)
// =====================================================================
// O endereco do servidor para o HTTPClient: "http://painel.local" vira
// "http://<ip>" pelo mDNS (o HTTPClient nao resolve .local sozinho).
// 4.0.0-alfa.9: o candidato em teste, o achado sozinho ou o configurado
String baseServidor() {
  if (srvTeste.length()) return srvTeste;
  if (srvAchado.length()) return srvAchado;
  return cfgServidor;
}

String urlServidor(const char *caminho) {
  String base = baseServidor();
  int ini = base.indexOf("://");
  int fim = base.indexOf('/', ini + 3);
  String host = base.substring(ini + 3, fim < 0 ? base.length() : fim);
  String porta;
  int doisPontos = host.indexOf(':');
  if (doisPontos >= 0) {
    porta = host.substring(doisPontos);
    host = host.substring(0, doisPontos);
  }
  if (host.endsWith(".local")) {
    if (hostServidorLocal != host || ipServidorLocal == IPAddress()) {
      IPAddress ip = MDNS.queryHost(host.substring(0, host.length() - 6), 2000);
      if (ip != IPAddress()) {
        ipServidorLocal = ip;
        hostServidorLocal = host;
      }
    }
    if (hostServidorLocal == host) return String("http://") + ipServidorLocal.toString() + porta + caminho;
  }
  return base + caminho;
}

String hmacHex(const String &chave, const String &ts, const String &corpo) {
  uint8_t saida[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, (const unsigned char *)chave.c_str(), chave.length());
  mbedtls_md_hmac_update(&ctx, (const unsigned char *)ts.c_str(), ts.length());
  mbedtls_md_hmac_update(&ctx, (const unsigned char *)".", 1);
  mbedtls_md_hmac_update(&ctx, (const unsigned char *)corpo.c_str(), corpo.length());
  mbedtls_md_hmac_finish(&ctx, saida);
  mbedtls_md_free(&ctx);
  char hex[65];
  for (uint8_t i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", saida[i]);
  hex[64] = '\0';
  return String(hex);
}

void hmacBytes(const String &chave, const String &ts, const String &corpo, uint8_t *saida) {
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, (const unsigned char *)chave.c_str(), chave.length());
  mbedtls_md_hmac_update(&ctx, (const unsigned char *)ts.c_str(), ts.length());
  mbedtls_md_hmac_update(&ctx, (const unsigned char *)".", 1);
  mbedtls_md_hmac_update(&ctx, (const unsigned char *)corpo.c_str(), corpo.length());
  mbedtls_md_hmac_finish(&ctx, saida);
  mbedtls_md_free(&ctx);
}

bool deHex(const String &h, String &saida) {
  saida = "";
  if (h.length() % 2) return false;
  for (size_t i = 0; i < h.length(); i += 2) {
    char par[3] = {h[i], h[i + 1], 0};
    char *fim = nullptr;
    long v = strtol(par, &fim, 16);
    if (!fim || *fim) return false;
    saida += (char)v;
  }
  return true;
}

bool iguaisSemPressa(const String &a, const String &b) {  // comparacao em tempo constante
  if (a.length() != b.length()) return false;
  uint8_t d = 0;
  for (size_t i = 0; i < a.length(); i++) d |= (uint8_t)(a[i] ^ b[i]);
  return d == 0;
}

void anotarRede(const char *resultado, const String &ssid) {
  strncpy(resultadoRede, resultado, sizeof(resultadoRede) - 1);
  resultadoRede[sizeof(resultadoRede) - 1] = '\0';
  resultadoRedeSsid = ssid;
}

// 4.0.0-alfa.7: pedido de troca de rede na resposta do servidor
void iniciarTesteRede(const String &ssid, const String &senha, const char *origem);

// 4.1.0: reserva que chegou junto da troca de rede (gravada so com a principal confirmada)
bool reservaPendente = false;
String pendSsid2, pendSenha2;

String decifrarSenha(const String &cifrada, const String &ts, const char *rotulo) {
  String senha;
  uint8_t fluxo[32];
  for (size_t i = 0; i < cifrada.length(); i++) {
    if (i % 32 == 0) hmacBytes(cfgChave, ts, String(rotulo) + String((unsigned)(i / 32)), fluxo);
    senha += (char)((uint8_t)cifrada[i] ^ fluxo[i % 32]);
  }
  return senha;
}

void gravarReserva(Preferences &p, const String &ssid2, const String &senha2) {
  cfgSsid2 = ssid2;
  cfgSenha2 = senha2;
  if (ssid2.length()) {
    p.putString("ssid2", ssid2);
    p.putString("senha2", senha2);
  } else {
    p.remove("ssid2");
    p.remove("senha2");
  }
  Serial.print(F("# Rede reserva: "));
  Serial.println(ssid2.length() ? ssid2 : String(F("(nenhuma)")));
}

void receberRede(const String &resposta, Preferences &p) {
  if (redeTesteDesde) return;  // ja testando uma
  String ts = jsonTexto(resposta, "rede_ts"), ssidHex = jsonTexto(resposta, "rede_ssid");
  String cifHex = jsonTexto(resposta, "rede_senha"), recebida = jsonTexto(resposta, "rede_assinatura");
  if (!ts.length() || !ssidHex.length() || !recebida.length()) return;
  // 4.1.0: com "rede2_ssid" (vazio = apagar a reserva) a assinatura cobre os dois
  bool comReserva = posicaoValor(resposta, "rede2_ssid") >= 0;
  String ssid2Hex = jsonTexto(resposta, "rede2_ssid"), cif2Hex = jsonTexto(resposta, "rede2_senha");
  String assinado = String("rede|") + ssidHex + "|" + cifHex;
  if (comReserva) assinado += String("|") + ssid2Hex + "|" + cif2Hex;
  if (!iguaisSemPressa(hmacHex(cfgChave, ts, assinado), recebida)) {
    Serial.println(F("# Troca de rede recusada: assinatura errada"));
    anotarRede("falhou:assinatura", "");
    return;
  }
  long tsNum = ts.toInt();
  if (tsNum <= ultimoTsRede) return;  // repetido
  ultimoTsRede = tsNum;
  String ssid, cifrada;
  if (!deHex(ssidHex, ssid) || !deHex(cifHex, cifrada) || !ssid.length() || ssid.length() > 32 || cifrada.length() > 63) {
    anotarRede("falhou:dados", ssid);
    return;
  }
  String senha = decifrarSenha(cifrada, ts, "senha|");
  String ssid2, senha2;
  if (comReserva) {
    String cif2;
    if (!deHex(ssid2Hex, ssid2) || !deHex(cif2Hex, cif2) || ssid2.length() > 32 || cif2.length() > 63 || ssid2 == ssid) {
      anotarRede("falhou:dados", ssid);
      return;
    }
    senha2 = decifrarSenha(cif2, ts, "senha2|");
  }
  if (ssid == cfgSsid && senha == cfgSenha) {
    if (comReserva) gravarReserva(p, ssid2, senha2);  // a principal fica: so a reserva muda
    anotarRede("ok", ssid);
    return;
  }
  reservaPendente = comReserva;
  pendSsid2 = ssid2;
  pendSenha2 = senha2;
  iniciarTesteRede(ssid, senha, "painel");
}

// Comeca o teste de uma rede nova (so na memoria: um reinicio no meio volta
// para a antiga). Roda na tarefa de rede (cfgSsid/cfgSenha sao dela).
void iniciarTesteRede(const String &ssid, const String &senha, const char *origem) {
  redeAntigaSsid = cfgSsid;
  redeAntigaSenha = cfgSenha;
  cfgSsid = ssid;
  cfgSenha = senha;
  redeTesteDesde = millis() | 1;
  redeTesteConectou = false;
  naReserva = false;  // 4.1.0: o teste e sempre da (nova) principal
  voltaTesteDesde = 0;
  naRedeDesde = millis();
  anotarRede("testando", ssid);
  Serial.print(F("# Troca de rede pedida ("));
  Serial.print(origem);
  Serial.print(F("): testando \""));
  Serial.print(ssid);
  Serial.println(F("\" por ate 3 min"));
  WiFi.disconnect(false, false);
  ultimaTentativaWifi = millis() - TENTAR_WIFI_MS;  // tenta ja
}

// 4.0.0-alfa.8: troca pedida pela pagina do coletor (servidor web, outra
// tarefa): os dados passam por aqui e a tarefa de rede comeca o teste.
volatile bool pedidoRedePagina = false;
char ssidPagina[33] = "";
char senhaPagina[64] = "";

void verificarPedidoRedePagina() {
  if (!pedidoRedePagina) return;
  String ssid = ssidPagina, senha = senhaPagina;
  memset(senhaPagina, 0, sizeof(senhaPagina));
  pedidoRedePagina = false;
  if (redeTesteDesde || (ssid == cfgSsid && senha == cfgSenha)) return;
  iniciarTesteRede(ssid, senha, "pagina do coletor");
}

// Envio aceito pela rede nova: grava.
void confirmarRede(Preferences &p) {
  if (!redeTesteDesde || !wifiOk || WiFi.SSID() != cfgSsid) return;
  p.putString("ssid", cfgSsid);
  p.putString("senha", cfgSenha);
  redeTesteDesde = 0;
  redeAntigaSenha = "";
  if (reservaPendente) gravarReserva(p, pendSsid2, pendSenha2);  // 4.1.0
  reservaPendente = false;
  pendSenha2 = "";
  anotarRede("ok", cfgSsid);
  Serial.println(F("# Rede nova confirmada (o servidor respondeu por ela) - gravada"));
}

// Tempo esgotado: volta para a rede antiga.
void verificarTesteRede() {
  if (!redeTesteDesde || millis() - redeTesteDesde < REDE_TESTE_MS) return;
  String nova = cfgSsid;
  cfgSsid = redeAntigaSsid;
  cfgSenha = redeAntigaSenha;
  redeAntigaSenha = "";
  redeTesteDesde = 0;
  reservaPendente = false;  // 4.1.0: a reserva nova so valia com a principal nova
  pendSenha2 = "";
  anotarRede(redeTesteConectou ? "falhou:servidor" : "falhou:rede", nova);
  semRedeDesde = millis();  // a rede antiga ganha os 3 min dela antes da de socorro
  Serial.print(F("# A rede nova nao funcionou ("));
  Serial.print(redeTesteConectou ? F("conectou, mas o servidor nao respondeu") : F("nao conectou"));
  Serial.println(F(") - voltando para a rede antiga"));
  WiFi.disconnect(false, false);
  ultimaTentativaWifi = millis() - TENTAR_WIFI_MS;
}

// Leitura simples de campos de primeiro nivel da resposta do servidor (o
// json.dumps do Python poe espaco depois dos dois-pontos).
int posicaoValor(const String &s, const char *chave) {
  String k = String("\"") + chave + "\":";
  int i = s.indexOf(k);
  if (i < 0) return -1;
  i += k.length();
  while (i < (int)s.length() && s[i] == ' ') i++;
  return i;
}

bool jsonNumero(const String &s, const char *chave, long &valor) {
  int i = posicaoValor(s, chave);
  if (i < 0 || i >= (int)s.length() || !(isdigit(s[i]) || s[i] == '-')) return false;
  valor = s.substring(i, i + 12).toInt();
  return true;
}

bool jsonVerdadeiro(const String &s, const char *chave) {
  int i = posicaoValor(s, chave);
  return i >= 0 && s.startsWith("true", i);
}

// Texto de um campo, com os escapes do JSON (\" \\ \/ \n \uXXXX - o
// json.dumps do Python escreve acentos como ç): uma senha de Wi-Fi com
// aspas ou acento chega inteira (4.0.0-alfa.4; antes parava no primeiro ").
String jsonTexto(const String &s, const char *chave) {
  int i = posicaoValor(s, chave);
  if (i < 0 || i >= (int)s.length() || s[i] != '"') return "";
  String saida;
  for (int j = i + 1; j < (int)s.length(); j++) {
    char c = s[j];
    if (c == '"') return saida;
    if (c != '\\' || j + 1 >= (int)s.length()) {
      saida += c;
      continue;
    }
    char e = s[++j];
    if (e == 'n') saida += '\n';
    else if (e == 't') saida += '\t';
    else if (e == 'r') saida += '\r';
    else if (e == 'b') saida += '\b';
    else if (e == 'f') saida += '\f';
    else if (e == 'u' && j + 4 < (int)s.length()) {
      unsigned long cp = strtoul(s.substring(j + 1, j + 5).c_str(), nullptr, 16);
      j += 4;
      if (cp < 0x80) saida += (char)cp;  // codigo -> UTF-8 (so o plano basico basta)
      else if (cp < 0x800) { saida += (char)(0xC0 | (cp >> 6)); saida += (char)(0x80 | (cp & 0x3F)); }
      else { saida += (char)(0xE0 | (cp >> 12)); saida += (char)(0x80 | ((cp >> 6) & 0x3F)); saida += (char)(0x80 | (cp & 0x3F)); }
    } else saida += e;  // \" \\ \/
  }
  return "";  // sem as aspas de fechamento
}

String saudeJson() {
  uint32_t pendentes = ultimoIdCiclo - apagadoAte;
  String j = F("{\"rssi\":");
  j += wifiOk ? WiFi.RSSI() : 0;
  j += F(",\"bssid\":\"");
  j += wifiOk ? WiFi.BSSIDstr() : String("");
  j += F("\",\"canal\":");
  j += wifiOk ? WiFi.channel() : 0;
  j += F(",\"heap\":");
  j += ESP.getFreeHeap();
  j += F(",\"uptime_s\":");
  j += (unsigned long)segundosLigadoEsp();
  j += F(",\"reset\":\"");
  j += codigoReset(motivoReset);
  j += F("\",\"resets_1h\":");
  j += resets1h;
  j += F(",\"flash_uso_pct\":");
  j += (unsigned)(pendentes * 100UL / CAPACIDADE_REGISTROS);
  j += F(",\"quedas_wifi\":");
  j += quedasWifi;
  j += F(",\"ip\":\"");
  j += wifiOk ? WiFi.localIP().toString() : String("");
  j += F("\",\"rtc\":\"");
  j += rtcPresente ? F("DS3231") : F("nenhum");
  j += F("\",\"boots\":");
  j += contagemBoots;
  if (resultadoOta[0]) {
    j += F(",\"ota\":\"");
    j += resultadoOta;
    j += '"';
  }
  if (otaPendente) j += F(",\"ota_pendente\":true");
  j += F(",\"rede\":\"");  // 4.0.0-alfa.7: a rede em uso (sem a senha)
  j += escaparJson(naReserva ? cfgSsid2 : cfgSsid);
  j += '"';
  if (cfgSsid2.length()) {  // 4.1.0: rede reserva
    j += F(",\"rede_principal\":\"");
    j += escaparJson(cfgSsid);
    j += F("\",\"rede_reserva\":\"");
    j += escaparJson(cfgSsid2);
    j += F("\",\"trocas_rede\":");
    j += trocasRede;
    if (naReserva && reservaDesde) {
      j += F(",\"na_reserva\":true,\"reserva_s\":");
      j += (millis() - reservaDesde) / 1000UL;
      j += F(",\"reserva_motivo\":\"");
      j += reservaMotivo;
      j += '"';
    }
  }
  if (resultadoRede[0]) {
    j += F(",\"rede_troca\":\"");
    j += resultadoRede;
    j += F("\",\"rede_troca_ssid\":\"");
    j += escaparJson(resultadoRedeSsid);
    j += '"';
  }
  if (otaVoltou) j += F(",\"ota_voltou\":true");
  // 4.0.0-alfa.10: caminho direto para a VPS
  if (nuvemAtiva()) {
    j += F(",\"nuvem_ok_s\":");
    j += nuvemUltimoOkMs ? String((millis() - nuvemUltimoOkMs) / 1000UL) : String("null");
    j += F(",\"nuvem_pendentes\":");
    j += (unsigned long)(ultimoIdCiclo - nuvemAte);
    j += F(",\"nuvem_erro\":\"");
    j += escaparJson(nuvemErro);
    j += '"';
    if (nuvemDesconhecido) j += F(",\"nuvem_desconhecido\":true");
  } else {
    j += F(",\"nuvem\":\"desligada\"");
  }
  // 4.0.0-alfa.9: o servidor em uso e como foi achado
  j += F(",\"servidor\":\"");
  j += escaparJson(baseServidor());
  j += F("\",\"servidor_origem\":\"");
  if (srvTeste.length()) j += F("teste");
  else if (srvAchado.length()) j += origemAchado;
  else j += F("configurado");
  j += F("\",\"servidor_trocas\":");
  j += servidorTrocas;
  j += F(",\"farol_s\":");
  j += farolMs ? String((millis() - farolMs) / 1000UL) : String("null");
  j += F(",\"ap\":");  // 4.0.0-alfa.8: rede propria (socorro ou aberta pelo painel)
  j += apAtivo ? F("true") : F("false");
  if (apAtivo) {
    j += F(",\"ap_nome\":\"COLETOR-");
    j += etiqueta.substring(3);
    j += F("\",\"ap_ip\":\"");
    j += WiFi.softAPIP().toString();
    j += F("\",\"ap_conectados\":");
    j += WiFi.softAPgetStationNum();
    j += F(",\"ap_painel\":");
    j += apPainelAte ? F("true") : F("false");
    j += F(",\"ap_resta_s\":");
    j += apPainelAte ? (unsigned long)((apPainelAte - millis()) / 1000UL) : 0UL;
  }
  j += '}';
  return j;
}

// Estado da imagem no boot: nova aguardando confirmacao? voltou de uma falha?
void verificarImagemNoBoot() {
  const esp_partition_t *rodando = esp_ota_get_running_partition();
  esp_ota_img_states_t estado;
  if (rodando && esp_ota_get_state_partition(rodando, &estado) == ESP_OK && estado == ESP_OTA_IMG_PENDING_VERIFY) {
    otaPendente = true;
    otaPendenteDesdeMs = millis();
    strlcpy(resultadoOta, "versao nova aguardando o primeiro envio aceito", sizeof(resultadoOta));
    Serial.println(F("# Firmware novo: confirma no primeiro envio aceito (senao volta para o anterior)"));
  }
  const esp_partition_t *invalida = esp_ota_get_last_invalid_partition();
  if (invalida && !otaPendente) {
    otaVoltou = true;
    strlcpy(resultadoOta, "voltou para esta versao (a nova falhou)", sizeof(resultadoOta));
  }
}

// Primeiro envio aceito pelo servidor com a imagem nova: ela passa a valer.
void confirmarOta() {
  if (!otaPendente) return;
  if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
    otaPendente = false;
    snprintf(resultadoOta, sizeof(resultadoOta), "versao %s confirmada", FIRMWARE_VERSAO);
    Serial.println(F("# Firmware novo confirmado pelo servidor"));
  }
}

// Sem envio aceito a tempo: volta para a versao anterior (reinicia).
void vigiarOtaPendente() {
  if (otaPendente && millis() - otaPendenteDesdeMs > OTA_CONFIRMAR_MAX_MS) {
    Serial.println(F("# Firmware novo sem envio aceito em 10 min - voltando para o anterior"));
    if (ligada) salvarEstado(true, (millis() - instanteInicioCiclo) / 1000UL);
    esp_ota_mark_app_invalid_rollback_and_reboot();
  }
}

// Monta o corpo do envio. Devolve o ultimo id incluido (ou examinado).
uint32_t montarCorpo(String &corpo, bool &aguardandoHora, bool paraNuvem = false) {
  uint32_t ultimo = ultimoIdCiclo;
  uint32_t cursor = paraNuvem ? (uint32_t)nuvemAte : (uint32_t)apagadoAte;  // 4.0.0-alfa.10: cada servidor do seu
  uint32_t inicio = max(primeiroIdNoBuffer(ultimo), cursor + 1);
  uint32_t lidoAte = inicio - 1;
  aguardandoHora = false;
  corpo = F("{\"v\":2,\"dispositivo\":\"");
  corpo += idDispositivo;
  corpo += F("\",\"firmware\":\"");
  corpo += FIRMWARE_VERSAO;
  corpo += F("\",\"perfil\":\"unitario\",\"seq\":");
  corpo += paraNuvem ? ++seqNuvem : ++seqEnvio;
  corpo += F(",\"hora\":");
  corpo += agoraUtc();
  corpo += F(",\"hora_valida\":");
  corpo += horaValida ? F("true") : F("false");
  corpo += F(",\"estado\":[{\"canal\":1,\"ligado\":");
  corpo += ligada ? F("true") : F("false");
  corpo += F(",\"segundos\":");
  corpo += (millis() - instanteEstado) / 1000UL;
  corpo += F("}],\"ciclos\":[");
  uint32_t enviados = 0;
  if (armazenamentoOk && inicio <= ultimo) {
    xSemaphoreTake(mutexFlash, portMAX_DELAY);
    File f = LittleFS.open(ARQUIVO_CICLOS, "r");
    if (f) {
      uint16_t bootAtual = (uint16_t)(contagemBoots & 0xFFFF);
      for (uint32_t id = inicio; id <= ultimo && enviados < MAX_CICLOS_POR_ENVIO; id++) {
        RegistroCiclo r;
        if (!lerRegistroDaFlash(f, id, r)) {
          lidoAte = id;
          continue;
        }
        bool relativa = r.flags & FLAG_HORA_RELATIVA;
        // ciclo deste boot ainda sem hora: espera o acerto (o servidor manda a
        // hora na resposta) para ir com a data real. De boot anterior nao da
        // mais para calcular: vai "?" + SEM_HORA, para nao travar a fila.
        if (relativa && r.reservado == bootAtual && (!horaValida || ciclosSemHoraNesteBoot > 0)) {
          aguardandoHora = true;
          break;
        }
        char ini[20], fim[20], obs[64], item[160];
        formatarEpoch(relativa ? 0 : r.inicioEpoch, ini);
        formatarEpoch(relativa ? 0 : r.fimEpoch, fim);
        uint8_t flags = relativa ? (r.flags | FLAG_SEM_HORA) : r.flags;
        montarObs(flags, obs, sizeof(obs));
        snprintf(item, sizeof(item), "%s[%lu,1,%lu,\"%s\",\"%s\",%lu.%lu,\"%s\"]", enviados ? "," : "", (unsigned long)r.id,
                 (unsigned long)r.ciclo, ini, fim, (unsigned long)(r.duracaoDecimos / 10), (unsigned long)(r.duracaoDecimos % 10), obs);
        corpo += item;
        enviados++;
        lidoAte = id;
      }
      f.close();
    }
    xSemaphoreGive(mutexFlash);
  }
  corpo += F("],\"ultimo_id\":");
  corpo += ultimo;
  corpo += F(",\"primeiro_id\":");
  corpo += inicio;
  corpo += F(",\"apagado_ate\":");
  corpo += cursor;
  corpo += F(",\"saude\":");
  corpo += saudeJson();
  corpo += '}';
  return lidoAte;
}

void anotarErro(const char *texto) {
  strlcpy(erroEnvio, texto, sizeof(erroEnvio));
}

// Baixa o firmware novo do servidor local e grava na particao livre. So
// ativa (Update.end) se o SHA-256 bater - senao descarta e segue na atual.
bool atualizarPeloWifi(const String &url, const String &shaEsperado, const String &versao) {
  if (!url.startsWith("http://") || shaEsperado.length() != 64) {
    strlcpy(resultadoOta, "pedido de atualizacao invalido", sizeof(resultadoOta));
    return false;
  }
  if (versao == FIRMWARE_VERSAO) {
    strlcpy(resultadoOta, "ja estava nesta versao", sizeof(resultadoOta));
    otaAdiadaDesdeMs = 0;
    return false;
  }
  if (otaGravada || reiniciarEmMs) {
    // 4.0.0-alfa.6: a imagem nova ja foi gravada (ou o aparelho vai reiniciar):
    // um segundo "ota" agora apagaria a particao recem-marcada para o boot
    return false;
  }
  if (otaPendente) {  // a imagem atual ainda nao foi confirmada: uma de cada vez
    strlcpy(resultadoOta, "aguardando confirmar a versao atual", sizeof(resultadoOta));
    return false;
  }
  if (ligada) {  // espera a maquina parar (no maximo 1 h)
    if (otaAdiadaDesdeMs && millis() - otaAdiadaUltimoMs > OTA_ADIADA_ESQUECER_MS) otaAdiadaDesdeMs = 0;
    otaAdiadaUltimoMs = millis();
    if (!otaAdiadaDesdeMs) otaAdiadaDesdeMs = millis();
    if (millis() - otaAdiadaDesdeMs < OTA_ADIAR_MAX_MS) {
      strlcpy(resultadoOta, "adiada: maquina ligada", sizeof(resultadoOta));
      return false;
    }
    salvarEstado(true, (millis() - instanteInicioCiclo) / 1000UL);  // passou de 1 h: vai assim mesmo
  }
  otaAdiadaDesdeMs = 0;
  Serial.print(F("# Atualizando o firmware pelo Wi-Fi para "));
  Serial.println(versao);
  WiFiClient cliente;
  HTTPClient http;
  http.setConnectTimeout(5000);
  http.setTimeout(15000);
  if (!http.begin(cliente, url)) {
    strlcpy(resultadoOta, "endereco do firmware invalido", sizeof(resultadoOta));
    return false;
  }
  int codigo = http.GET();
  int tamanho = http.getSize();
  if (codigo != 200 || tamanho <= 0) {
    snprintf(resultadoOta, sizeof(resultadoOta), "download falhou (HTTP %d)", codigo);
    http.end();
    return false;
  }
  if (!Update.begin(tamanho)) {
    snprintf(resultadoOta, sizeof(resultadoOta), "sem espaco para o firmware (%d bytes)", tamanho);
    http.end();
    return false;
  }
  mbedtls_sha256_context sha;
  mbedtls_sha256_init(&sha);
  mbedtls_sha256_starts(&sha, 0);
  WiFiClient *fluxo = http.getStreamPtr();
  static uint8_t bloco[1024];
  int recebido = 0;
  unsigned long ultimoDado = millis();
  while (recebido < tamanho && millis() - ultimoDado < 20000UL) {
    size_t disponivel = fluxo->available();
    if (!disponivel) {
      if (!http.connected()) break;
      vTaskDelay(pdMS_TO_TICKS(5));
      continue;
    }
    size_t n = fluxo->readBytes(bloco, min(disponivel, sizeof(bloco)));
    if (n == 0) continue;
    if (Update.write(bloco, n) != n) break;
    mbedtls_sha256_update(&sha, bloco, n);
    recebido += n;
    ultimoDado = millis();
  }
  http.end();
  uint8_t resumo[32];
  mbedtls_sha256_finish(&sha, resumo);
  mbedtls_sha256_free(&sha);
  char hex[65];
  for (uint8_t i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", resumo[i]);
  hex[64] = '\0';
  if (recebido != tamanho) {
    Update.abort();
    snprintf(resultadoOta, sizeof(resultadoOta), "download incompleto (%d de %d bytes)", recebido, tamanho);
    return false;
  }
  if (!shaEsperado.equalsIgnoreCase(hex)) {
    Update.abort();  // arquivo diferente do enviado ao painel: nada muda
    strlcpy(resultadoOta, "SHA-256 nao confere - atualizacao descartada", sizeof(resultadoOta));
    return false;
  }
  if (!Update.end(true)) {
    snprintf(resultadoOta, sizeof(resultadoOta), "falha ao ativar o firmware (erro %u)", (unsigned)Update.getError());
    return false;
  }
  Serial.println(F("# Firmware novo gravado e conferido - reiniciando"));
  otaGravada = true;
  reiniciarEmMs = millis() + 500;  // o loop salva o estado da maquina e reinicia
  return true;
}

void aplicarComando(const String &comando) {
  if (comando == "identificar") {
    identificarAte = millis() + IDENTIFICAR_MS;
    Serial.println(F("# Comando do painel: identificar (LED piscando por 30 s)"));
  } else if (comando == "reiniciar") {
    Serial.println(F("# Comando do painel: reiniciar"));
    reiniciarEmMs = millis() + 1500;
  } else if (comando == "ap_abrir") {
    Serial.println(F("# Comando do painel: abrir a rede propria (30 min)"));
    pedidoApPainel = true;
  } else if (comando == "ap_fechar") {
    Serial.println(F("# Comando do painel: fechar a rede propria"));
    pedidoFecharAp = true;
  }
}

// =====================================================================
// 4.0.0-alfa.9: achar o servidor sozinho (ver o cabecalho)
// =====================================================================
// Le os avisos do painel que chegaram (guarda o mais novo).
void ouvirFarol() {
  if (!udpFarolAberto) return;
  static const char PREFIXO[] = "PAINEL-COLETORES 1 ";
  for (uint8_t n = 0; n < 16; n++) {
    int tamanho = udpFarol.parsePacket();
    if (tamanho <= 0) return;
    char buf[48];
    int lido = udpFarol.read(buf, sizeof(buf) - 1);
    if (lido <= 0) continue;
    buf[lido] = '\0';
    if (strncmp(buf, PREFIXO, sizeof(PREFIXO) - 1) != 0) continue;
    long porta = atol(buf + sizeof(PREFIXO) - 1);
    if (porta < 1 || porta > 65535) continue;
    farolIp = udpFarol.remoteIP();
    farolPorta = (uint16_t)porta;
    farolMs = millis();
    if (!farolMs) farolMs = 1;
  }
}

String urlDoIp(const IPAddress &ip, uint16_t porta) {
  String u = String("http://") + ip.toString();
  if (porta != 80) {
    u += ':';
    u += porta;
  }
  return u;
}

// Escolhe o proximo endereco a experimentar (srvTeste). Nada novo: fica onde esta.
void procurarServidor() {
  ipServidorLocal = IPAddress();  // um "*.local" configurado e perguntado de novo
  String atual = baseServidor();
  for (uint8_t tentativa = 0; tentativa < 3; tentativa++) {
    uint8_t vez = candidatoVez++ % 3;
    String candidato;
    const char *origem = "";
    if (vez == 0) {
      if (farolMs && millis() - farolMs < FAROL_VALIDO_MS) {
        candidato = urlDoIp(farolIp, farolPorta);
        origem = "farol";
      }
    } else if (vez == 1) {
      String nome = String(SERVIDOR_PADRAO);
      int ini = nome.indexOf("://");
      nome = nome.substring(ini < 0 ? 0 : ini + 3);
      int fim = nome.indexOf('/');
      if (fim >= 0) nome = nome.substring(0, fim);
      int dp = nome.indexOf(':');
      if (dp >= 0) nome = nome.substring(0, dp);
      if (nome.endsWith(".local")) {
        IPAddress ip = MDNS.queryHost(nome.substring(0, nome.length() - 6), 2000);
        if (ip != IPAddress()) {
          candidato = urlDoIp(ip, 80);
          origem = "mdns";
        }
      }
    } else if (srvAchado.length()) {
      candidato = cfgServidor;  // volta a experimentar o configurado
      origem = "config";
    }
    if (candidato.length() && candidato != atual) {
      srvTeste = candidato;
      strlcpy(origemTeste, origem, sizeof(origemTeste));
      Serial.print(F("# Servidor sem resposta - experimentando "));
      Serial.print(candidato);
      Serial.print(F(" ("));
      Serial.print(origem);
      Serial.println(')');
      return;
    }
  }
}

// O painel desta fabrica assina a resposta com a chave do aparelho.
bool servidorAssinou(const String &resposta, const String &ts) {
  String recebida = jsonTexto(resposta, "srv_assinatura");
  recebida.toLowerCase();
  return recebida.length() == 64 && iguaisSemPressa(recebida, hmacHex(cfgChave, ts, String("servidor|") + idDispositivo));
}

// Envio aceito: o candidato em teste passa a valer (e fica gravado).
void servidorConfirmado(Preferences &p) {
  falhasServidor = 0;
  if (!srvTeste.length()) return;
  if (srvTeste == cfgServidor) {
    srvAchado = "";
    origemAchado[0] = '\0';
    p.remove("srvok");
  } else {
    srvAchado = srvTeste;
    strlcpy(origemAchado, origemTeste, sizeof(origemAchado));
    p.putString("srvok", srvAchado);
    p.putString("srvcfg", cfgServidor);
    p.putString("srvorg", origemAchado);
  }
  servidorTrocas = servidorTrocas + 1;
  Serial.print(F("# Servidor confirmado: "));
  Serial.println(srvTeste);
  srvTeste = "";
}

// Envio sem resposta do servidor (ou de quem nao provou ser ele).
void servidorFalhou() {
  srvTeste = "";  // o candidato nao serviu: o proximo e outro
  if (falhasServidor < 255) falhasServidor++;
  if (falhasServidor >= FALHAS_PROCURAR) procurarServidor();
}

// Um envio. 1 = enviado e ha mais na fila; 0 = em dia; 2 = repetir ja
// (relogio acertado); -1 = falhou (o mesmo lote vai de novo depois).
int enviarLote(Preferences &p, WiFiClient &cliente, HTTPClient &http) {
  bool aguardandoHora = false;
  String corpo;
  uint32_t lidoAte = montarCorpo(corpo, aguardandoHora);
  String ts = String(agoraUtc());
  String assinatura = hmacHex(cfgChave, ts, corpo);
  // 4.0.0-alfa.9: endereco que ninguem configurou precisa da assinatura do painel
  bool exigirAssinatura = baseServidor() != cfgServidor;

  if (!http.begin(cliente, urlServidor("/api/v2/coletor"))) {
    anotarErro("endereco do servidor invalido");
    servidorFalhou();
    return -1;
  }
  http.addHeader(F("Content-Type"), F("application/json"));
  http.addHeader(F("X-Ts"), ts);
  http.addHeader(F("X-Assinatura"), assinatura);
  int codigo = http.POST(corpo);
  String resposta = codigo > 0 ? http.getString() : String("");
  http.end();

  if (exigirAssinatura && codigo > 0 && !servidorAssinou(resposta, ts)) {
    // respondeu, mas nao e o painel desta fabrica: nada da resposta vale
    enviosFalhos = enviosFalhos + 1;
    falhasSeguidas++;
    snprintf(erroEnvio, sizeof(erroEnvio), "%s nao e o painel (sem assinatura)", baseServidor().c_str());
    cliente.stop();
    servidorFalhou();
    return -1;
  }

  long hora = 0;
  if (codigo == 200) {
    long ack = 0;
    servidorConfirmado(p);  // 4.0.0-alfa.9
    confirmarRede(p);  // 4.0.0-alfa.7: envio aceito pela rede em teste
    bool ehAdotado = jsonVerdadeiro(resposta, "adotado");
    adotado = ehAdotado ? 1 : 0;
    if (jsonNumero(resposta, "hora", hora) && hora > 1700000000L) {
      uint32_t local = (uint32_t)((int64_t)hora + FUSO_HORARIO_S);
      uint32_t agora = agoraEpoch();
      if (!horaValida || (local > agora ? local - agora : agora - local) > 3) definirHora(local, "servidor");
    }
    if (ehAdotado && jsonNumero(resposta, "ack_ate", ack) && ack > 0) {
      uint32_t novo = min((uint32_t)ack, (uint32_t)ultimoIdCiclo);
      if (novo > apagadoAte) {
        apagadoAte = novo;
        p.putUInt("apagado", novo);
      }
    }
    long valor;
    if (jsonNumero(resposta, "intervalo_s", valor) && valor >= 5 && valor <= 60 && valor != cfgIntervaloS) {
      cfgIntervaloS = valor;
      p.putUShort("intv", valor);
    }
    if (jsonNumero(resposta, "debounce_ms", valor) && valor >= 100 && valor <= 10000 && valor != cfgDebounceMs) {
      cfgDebounceMs = valor;
      p.putUShort("deb", valor);
    }
    String comando = jsonTexto(resposta, "comando");
    if (comando == "ota") {
      atualizarPeloWifi(jsonTexto(resposta, "ota_url"), jsonTexto(resposta, "ota_sha256"), jsonTexto(resposta, "ota_versao"));
    } else if (comando == "rede") {
      receberRede(resposta, p);
    } else if (comando.length()) {
      aplicarComando(comando);
    }
    confirmarOta();  // a imagem nova (se for o caso) falou com o servidor: passa a valer
    ultimoEnvioOkMs = millis();
    enviosOk = enviosOk + 1;
    falhasSeguidas = 0;
    erroEnvio[0] = '\0';
    if (!ehAdotado) {
      anotarErro("aguardando adocao no painel");
      return 0;
    }
    if (aguardandoHora) return 0;
    return lidoAte < ultimoIdCiclo ? 1 : 0;
  }
  enviosFalhos = enviosFalhos + 1;
  falhasSeguidas++;
  String erro = jsonTexto(resposta, "erro");
  if (codigo == 401 && erro == "relogio" && jsonNumero(resposta, "hora", hora) && hora > 1700000000L) {
    definirHora((uint32_t)((int64_t)hora + FUSO_HORARIO_S), "servidor (relogio fora)");
    falhasSeguidas = 0;
    falhasServidor = 0;  // e o painel (o candidato em teste continua para o reenvio)
    return 2;
  }
  if (codigo <= 0 || codigo == 404) servidorFalhou();  // 4.0.0-alfa.9: ninguem (ou outra coisa) nesse endereco
  else falhasServidor = 0;
  if (codigo == 401 && chavePropria) {  // a aprovacao foi desfeita no painel: pede de novo
    chaveAprovada = false;
    p.putBool("chapr", false);
    anotarErro("aguardando aprovacao no painel");
  } else if (codigo == 401) anotarErro("chave recusada: prepare o aparelho de novo pelo painel");
  else if (codigo == 403) anotarErro("aparelho bloqueado no painel");
  else if (codigo == 429) anotarErro("servidor pediu para esperar (429)");
  else if (codigo == 503) anotarErro("servidor sem a chave-mestra dos coletores (503)");
  else if (codigo > 0) snprintf(erroEnvio, sizeof(erroEnvio), "servidor respondeu HTTP %d", codigo);
  else snprintf(erroEnvio, sizeof(erroEnvio), "sem resposta do servidor (%s)", HTTPClient::errorToString(codigo).c_str());
  cliente.stop();
  return -1;
}

// Cadastro pelo celular: so a rede Wi-Fi foi configurada, sem chave. Cria a
// propria chave (uma vez) e pede cadastro ate o painel aprovar.
void garantirChavePropria(Preferences &p) {
  if (cfgChave.length() == 64) return;
  char hex[65];
  for (uint8_t i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", (uint8_t)(esp_random() & 0xFF));
  hex[64] = '\0';
  cfgChave = hex;
  p.putString("chave", cfgChave);
  p.putBool("chloc", true);
  p.putBool("chapr", false);
  chavePropria = true;
  chaveAprovada = false;
  Serial.println(F("# Sem chave: criada uma propria - esperando aprovacao no painel"));
}

// 1 = aprovado; 0 = esperando; -1 = falhou
int pedirCadastro(Preferences &p, WiFiClient &cliente, HTTPClient &http) {
  String corpo = F("{\"v\":2,\"dispositivo\":\"");
  corpo += idDispositivo;
  corpo += F("\",\"firmware\":\"");
  corpo += FIRMWARE_VERSAO;
  corpo += F("\",\"chave\":\"");
  corpo += cfgChave;
  corpo += F("\"}");
  if (!http.begin(cliente, urlServidor("/api/v2/coletor/cadastro"))) {
    anotarErro("endereco do servidor invalido");
    servidorFalhou();
    return -1;
  }
  http.addHeader(F("Content-Type"), F("application/json"));
  int codigo = http.POST(corpo);
  String resposta = codigo > 0 ? http.getString() : String("");
  http.end();
  if (codigo != 200) {
    if (codigo == 404) anotarErro("servidor antigo: sem cadastro pelo celular (atualize o aplicativo)");
    else if (codigo > 0) snprintf(erroEnvio, sizeof(erroEnvio), "cadastro: servidor respondeu HTTP %d", codigo);
    else snprintf(erroEnvio, sizeof(erroEnvio), "cadastro: sem resposta do servidor (%s)", HTTPClient::errorToString(codigo).c_str());
    if (codigo <= 0 || codigo == 404) servidorFalhou();
    cliente.stop();
    return -1;
  }
  long hora = 0;
  if (jsonNumero(resposta, "hora", hora) && hora > 1700000000L && !horaValida) definirHora((uint32_t)((int64_t)hora + FUSO_HORARIO_S), "servidor");
  if (jsonVerdadeiro(resposta, "aprovado")) {
    chaveAprovada = true;
    p.putBool("chapr", true);
    erroEnvio[0] = '\0';
    Serial.println(F("# Cadastro aprovado no painel"));
    return 1;
  }
  anotarErro("aguardando aprovacao no painel");
  adotado = 0;
  return 0;
}

void tarefaRede(void *) {
  Preferences p;
  p.begin("coletor", false);
  WiFiClient cliente;
  HTTPClient http;
  http.setReuse(true);
  http.setConnectTimeout(4000);
  http.setTimeout(8000);
  unsigned long recuo = ESPERA_MIN_MS;
  for (;;) {
    verificarTesteRede();
    verificarPedidoRedePagina();  // 4.0.0-alfa.7
    gerenciarWifi();
    ouvirFarol();  // 4.0.0-alfa.9
    if (!wifiOk || !redeConfigurada()) {
      ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(1000));
      continue;
    }
    if (!provisionado()) garantirChavePropria(p);
    if (!chaveAprovada) {
      int c = pedirCadastro(p, cliente, http);
      if (c != 1) {
        vTaskDelay(pdMS_TO_TICKS(c == 0 ? (unsigned long)cfgIntervaloS * 1000UL : recuo));
        if (c < 0) recuo = min(recuo * 2, ESPERA_MAX_MS);
        continue;
      }
    }
    int r = enviarLote(p, cliente, http);
    if (r == 1 || r == 2) {
      vTaskDelay(pdMS_TO_TICKS(200));
      continue;
    }
    if (r == 0) {
      recuo = ESPERA_MIN_MS;
      // espera o batimento - ou acorda na mudanca de estado (com atraso
      // aleatorio de ate 2 s, para 50 aparelhos nao chegarem juntos)
      if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS((unsigned long)cfgIntervaloS * 1000UL)))
        vTaskDelay(pdMS_TO_TICKS(esp_random() % 2000));
    } else {
      unsigned long espera = recuo + esp_random() % 1000;
      recuo = min(recuo * 2, ESPERA_MAX_MS);
      vTaskDelay(pdMS_TO_TICKS(espera));  // falhando: a mudanca de estado nao fura a espera
      ulTaskNotifyTake(pdTRUE, 0);
    }
  }
}

// =====================================================================
// 4.0.0-alfa.10: envio direto para a VPS (caminho duplo) - ver o cabecalho
// =====================================================================
// Um POST pela conexao guardada (keep-alive: sem um handshake TLS a cada envio).
int postarNuvem(const String &corpo, const String &ts, const String &assinatura, String &resposta) {
  if (!nuvemCliente) {
    nuvemCliente = new NetworkClientSecure();
    nuvemCliente->setCACert(NUVEM_CA);
    nuvemCliente->setTimeout(15);  // segundos
  }
  if (!nuvemHttp) {
    nuvemHttp = new HTTPClient();
    nuvemHttp->setReuse(true);
    nuvemHttp->setConnectTimeout(10000);
    nuvemHttp->setTimeout(15000);
  }
  if (!nuvemHttp->begin(*nuvemCliente, String(NUVEM_URL) + F("/api/v2/coletor"))) return HTTPC_ERROR_CONNECTION_REFUSED;
  nuvemHttp->addHeader(F("Content-Type"), F("application/json"));
  nuvemHttp->addHeader(F("X-Ts"), ts);
  nuvemHttp->addHeader(F("X-Assinatura"), assinatura);
  int codigo = nuvemHttp->POST(corpo);
  resposta = codigo > 0 ? nuvemHttp->getString() : String("");
  nuvemHttp->end();
  return codigo;
}

// 1 = enviado e ha mais; 0 = em dia; 3 = VPS ainda sem o cadastro; -1 = falhou.
int enviarLoteNuvem(Preferences &p) {
  bool aguardandoHora = false;
  String corpo, resposta;
  uint32_t lidoAte = montarCorpo(corpo, aguardandoHora, true);
  String ts = String(agoraUtc());
  int codigo = postarNuvem(corpo, ts, hmacHex(cfgChave, ts, corpo), resposta);
  if (codigo == 200 && jsonVerdadeiro(resposta, "desconhecido")) {
    // sem assinatura de proposito (a VPS nao tem a chave deste coletor ainda): nada muda
    nuvemDesconhecido = true;
    strlcpy(nuvemErro, "a VPS ainda nao recebeu o cadastro deste coletor", sizeof(nuvemErro));
    return 3;
  }
  if (codigo > 0 && !servidorAssinou(resposta, ts)) {
    nuvemFalhas = nuvemFalhas + 1;
    if (codigo == 200) strlcpy(nuvemErro, "resposta da VPS sem assinatura valida", sizeof(nuvemErro));
    else if (codigo == 401) strlcpy(nuvemErro, "a VPS recusou a chave deste coletor", sizeof(nuvemErro));
    else if (codigo == 403) strlcpy(nuvemErro, "bloqueado na VPS", sizeof(nuvemErro));
    else if (codigo == 429) strlcpy(nuvemErro, "a VPS pediu para esperar (429)", sizeof(nuvemErro));
    else snprintf(nuvemErro, sizeof(nuvemErro), "VPS respondeu HTTP %d", codigo);
    nuvemCliente->stop();
    return -1;
  }
  long hora = 0;
  if (codigo == 401 && jsonTexto(resposta, "erro") == "relogio" && jsonNumero(resposta, "hora", hora) && hora > 1700000000L) {
    if (!horaValida) definirHora((uint32_t)((int64_t)hora + FUSO_HORARIO_S), "VPS (relogio fora)");
    strlcpy(nuvemErro, "relogio fora (acertando)", sizeof(nuvemErro));
    return -1;
  }
  if (codigo != 200) {
    nuvemFalhas = nuvemFalhas + 1;
    if (codigo > 0) snprintf(nuvemErro, sizeof(nuvemErro), "VPS respondeu HTTP %d", codigo);
    else snprintf(nuvemErro, sizeof(nuvemErro), "sem resposta da VPS (%s)", HTTPClient::errorToString(codigo).c_str());
    nuvemCliente->stop();
    return -1;
  }
  nuvemDesconhecido = false;
  // servidor local fora e sem hora ainda: a da VPS serve
  if (!horaValida && jsonNumero(resposta, "hora", hora) && hora > 1700000000L) definirHora((uint32_t)((int64_t)hora + FUSO_HORARIO_S), "VPS");
  long ack = 0;
  bool ehAdotado = jsonVerdadeiro(resposta, "adotado");
  if (ehAdotado && jsonNumero(resposta, "ack_ate", ack) && ack > 0) {
    uint32_t novo = min((uint32_t)ack, (uint32_t)ultimoIdCiclo);
    if (novo > nuvemAte) {
      nuvemAte = novo;
      p.putUInt("nuvem", novo);
    }
  }
  nuvemUltimoOkMs = millis();
  nuvemEnviosOk = nuvemEnviosOk + 1;
  nuvemErro[0] = '\0';
  if (!ehAdotado) {
    strlcpy(nuvemErro, "nao adotado na VPS (reserva?)", sizeof(nuvemErro));
    return 0;
  }
  if (aguardandoHora) return 0;
  return lidoAte < ultimoIdCiclo ? 1 : 0;
}

void tarefaNuvem(void *) {
  Preferences p;
  p.begin("coletor", false);  // handle proprio desta tarefa (a NVS e segura entre tarefas)
  unsigned long espera = 15000UL, recuo = NUVEM_INTERVALO_MS;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(espera));
    // so com a rede (com internet) e o aparelho com a chave aprovada
    if (!wifiOk || !redeConfigurada() || !provisionado() || !chaveAprovada || cfgChave.length() != 64 || ESP.getFreeHeap() < 60000) {
      espera = NUVEM_INTERVALO_MS;
      continue;
    }
    int r = enviarLoteNuvem(p);
    if (r == 1) espera = 300UL;
    else if (r == 0) { recuo = NUVEM_INTERVALO_MS; espera = NUVEM_INTERVALO_MS; }
    else if (r == 3) espera = NUVEM_DESCONHECIDO_MS;
    else { espera = recuo + esp_random() % 2000; recuo = min(recuo * 2, NUVEM_ESPERA_MAX_MS); }
  }
}

void iniciarNuvem() {
  if (!nuvemAtiva()) {
    Serial.println(F("# Envio direto a VPS desligado (NUVEM_URL vazia no .env)"));
    return;
  }
  Serial.print(F("# Caminho duplo: tambem envia direto a "));
  Serial.println(NUVEM_URL);
  // 12 KB de pilha (HTTPS), prioridade baixa, nucleo 0 (a leitura do rele roda no loop, nucleo 1)
  xTaskCreatePinnedToCore(tarefaNuvem, "nuvem", 12288, nullptr, 1, &tarefaNuvemHandle, 0);
}

// =====================================================================
// Pagina local (situacao; configuracao so pela rede de socorro)
// =====================================================================
String escaparHtml(const String &t) {
  String s;
  for (size_t i = 0; i < t.length(); i++) {
    char c = t[i];
    if (c == '<') s += F("&lt;");
    else if (c == '>') s += F("&gt;");
    else if (c == '&') s += F("&amp;");
    else if (c == '"') s += F("&quot;");
    else s += c;
  }
  return s;
}

String escaparJson(const String &t) {
  String s;
  for (size_t i = 0; i < t.length(); i++) {
    char c = t[i];
    if (c == '"' || c == '\\') s += '\\';
    if ((uint8_t)c >= 0x20) s += c;
  }
  return s;
}

String infoJson() {
  char hora[20];
  formatarEpoch(agoraEpoch(), hora);
  String j = F("{\"dispositivo\":\"");
  j += idDispositivo;
  j += F("\",\"etiqueta\":\"");
  j += etiqueta;
  j += F("\",\"firmware\":\"");
  j += FIRMWARE_VERSAO;
  j += F("\",\"perfil\":\"unitario\",\"provisionado\":");
  j += provisionado() ? F("true") : F("false");
  j += F(",\"ssid\":\"");
  j += escaparJson(cfgSsid);
  j += F("\",\"ssid2\":\"");  // 4.1.0
  j += escaparJson(cfgSsid2);
  j += F("\",\"servidor\":\"");
  j += escaparJson(cfgServidor);
  j += F("\",\"wifi\":");
  j += wifiOk ? F("true") : F("false");
  j += F(",\"rede_socorro\":");
  j += apAtivo ? F("true") : F("false");
  j += F(",\"adotado\":");
  j += adotado < 0 ? F("null") : (adotado ? F("true") : F("false"));
  j += F(",\"ligada\":");
  j += ligada ? F("true") : F("false");
  j += F(",\"segundos_no_estado\":");
  j += (millis() - instanteEstado) / 1000UL;
  j += F(",\"ciclos\":");
  j += contadorCiclos;
  j += F(",\"ultimo_id\":");
  j += ultimoIdCiclo;
  j += F(",\"apagado_ate\":");
  j += apagadoAte;
  j += F(",\"pendentes\":");
  j += ultimoIdCiclo - apagadoAte;
  j += F(",\"hora\":\"");
  j += hora;
  j += F("\",\"hora_valida\":");
  j += horaValida ? F("true") : F("false");
  j += F(",\"ultimo_envio_s\":");
  j += ultimoEnvioOkMs ? String((millis() - ultimoEnvioOkMs) / 1000UL) : String("null");
  j += F(",\"envios_ok\":");
  j += enviosOk;
  j += F(",\"envios_falhos\":");
  j += enviosFalhos;
  j += F(",\"erro\":\"");
  j += escaparJson(erroEnvio);
  j += F("\",\"saude\":");
  j += saudeJson();
  j += '}';
  return j;
}

bool pedidoPelaRedeDeSocorro() {
  return apAtivo && servidorWeb.client().localIP() == WiFi.softAPIP();
}

void linha(String &h, const char *rotulo, const String &valor) {
  h += F("<tr><th>");
  h += rotulo;
  h += F("</th><td>");
  h += valor;
  h += F("</td></tr>");
}

void responderPagina() {
  char hora[20];
  formatarEpoch(agoraEpoch(), hora);
  String h = F("<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
               "<title>Coletor Individual</title><style>body{font-family:system-ui,sans-serif;margin:16px;max-width:560px;color:#222}"
               "th{text-align:left;padding:4px 12px 4px 0;color:#555;font-weight:500}td{padding:4px 0}"
               "input{width:100%;padding:8px;margin:4px 0 10px;box-sizing:border-box}button{padding:10px 18px}"
               ".ok{color:#1a7f37}.ruim{color:#b42318}</style>");
  if (!pedidoPelaRedeDeSocorro()) h += F("<meta http-equiv=refresh content=10>");  // na de socorro: nao apaga o formulario
  h += F("<h2>Coletor Individual ");
  h += etiqueta;
  h += F("</h2><table>");
  linha(h, "Aparelho", idDispositivo);
  linha(h, "Firmware", FIRMWARE_VERSAO);
  linha(h, "Máquina", ligada ? F("<b class=ok>ligada</b>") : F("parada"));
  linha(h, "Adoção", adotado < 0 ? String(F("—")) : (adotado ? String(F("<span class=ok>adotado</span>")) : String(F("<span class=ruim>aguardando adoção no painel</span>"))));
  linha(h, "Rede dedicada", wifiOk ? String(F("<span class=ok>conectado</span> · ")) + escaparHtml(cfgSsid) + F(" · ") + WiFi.localIP().toString() +
                                         F(" · ") + WiFi.RSSI() + F(" dBm · AP ") + WiFi.BSSIDstr()
                                   : String(F("<span class=ruim>sem conexão</span> · ")) + escaparHtml(cfgSsid));
  linha(h, "Servidor", escaparHtml(cfgServidor));
  linha(h, "Último envio", ultimoEnvioOkMs ? String((millis() - ultimoEnvioOkMs) / 1000UL) + F(" s atrás") : String(F("nenhum")));
  if (erroEnvio[0]) linha(h, "Aviso", String(F("<span class=ruim>")) + escaparHtml(erroEnvio) + F("</span>"));
  linha(h, "Guardados", String(ultimoIdCiclo - apagadoAte) + F(" ciclo(s) ainda não confirmados"));
  if (nuvemAtiva()) {  // 4.0.0-alfa.10
    String vps = nuvemUltimoOkMs ? String(F("ok há ")) + String((millis() - nuvemUltimoOkMs) / 1000UL) + F(" s") : String(F("ainda sem envio"));
    vps += String(F(" · ")) + String(ultimoIdCiclo - nuvemAte) + F(" na fila");
    if (nuvemErro[0]) vps += String(F(" · ")) + nuvemErro;
    linha(h, "Envio direto à VPS", escaparHtml(vps));
  }
  linha(h, "Relógio", String(hora) + (horaValida ? "" : " (sem hora)") + (rtcPresente ? " · DS3231" : " · sem RTC"));
  linha(h, "Chave", !provisionado() ? String(F("<span class=ruim>sem chave</span>"))
                     : (chaveAprovada ? String(F("<span class=ok>ok</span>")) : String(F("<span class=ruim>aguardando aprovação no painel</span>"))));
  h += F("</table>");
  // 4.0.0-alfa.8: diagnostico (para achar problema sem cabo)
  h += F("<h3>Diagnóstico</h3><table>");
  if (wifiOk) {
    int rssi = WiFi.RSSI();
    linha(h, "Sinal", String(rssi) + F(" dBm (") + (rssi >= -60 ? F("<span class=ok>bom</span>") : rssi >= -72 ? F("razoável") : F("<span class=ruim>fraco</span>")) +
                          F(") · canal ") + WiFi.channel());
  }
  linha(h, "MAC", WiFi.macAddress());
  linha(h, "Rede própria", apAtivo ? String(F("ligada · COLETOR-")) + etiqueta.substring(3) + F(" · ") + WiFi.softAPgetStationNum() + F(" conectado(s)") +
                                         (apPainelAte ? String(F(" · aberta pelo painel, fecha em ")) + ((apPainelAte - millis()) / 60000UL + 1) + F(" min") : String(""))
                                   : String(F("desligada")));
  unsigned long ligadoS = (unsigned long)segundosLigadoEsp();
  linha(h, "Ligado há", String(ligadoS / 86400UL) + F(" d ") + (ligadoS / 3600UL) % 24 + F(" h ") + (ligadoS / 60UL) % 60 + F(" min"));
  linha(h, "Último reinício", String(codigoReset(motivoReset)) + F(" · ") + resets1h + F(" na última hora · ") + contagemBoots + F(" no total"));
  linha(h, "Quedas do Wi-Fi", String(quedasWifi));
  linha(h, "Envios", String(enviosOk) + F(" aceitos · ") + enviosFalhos + F(" falharam"));
  linha(h, "Ciclos", String(contadorCiclos) + F(" contados · último nº ") + ultimoIdCiclo);
  linha(h, "Memória dos ciclos", String((unsigned)((ultimoIdCiclo - apagadoAte) * 100UL / CAPACIDADE_REGISTROS)) + F("% usada"));
  linha(h, "Memória livre", String(ESP.getFreeHeap() / 1024UL) + F(" KB"));
  linha(h, "Leitura", String(F("envio a cada ")) + cfgIntervaloS + F(" s · filtro de ") + cfgDebounceMs + F(" ms · entrada GPIO 4"));
  if (cfgSsid2.length())  // 4.1.0
    linha(h, "Rede reserva", escaparHtml(cfgSsid2) + (naReserva ? String(F(" · <b>em uso</b> (")) + reservaMotivo + ")" : String(F(" · em espera"))));
  if (resultadoRede[0]) linha(h, "Troca de rede", String(resultadoRede) + F(" · ") + escaparHtml(resultadoRedeSsid));
  if (resultadoOta[0]) linha(h, "Atualização", escaparHtml(resultadoOta));
  h += F("</table><p style='color:#666;font-size:13px'><a href=/info>dados completos (JSON)</a>");
  if (!pedidoPelaRedeDeSocorro()) h += F(" · esta página se atualiza a cada 10 s");
  h += F("</p>");
  // 4.0.0-alfa.8: configuracao tambem pelo IP na rede da fabrica, com a senha do equipamento
  bool viaAp = pedidoPelaRedeDeSocorro();
  String campoSenhaEquip = viaAp ? String("") : String(F("<label>Senha do equipamento <small>(a mesma da rede COLETOR-")) + etiqueta.substring(3) +
                                                   F(")</small><input name=senha_equip type=password required></label>");
  {
    h += F("<h3>Configuração</h3><form method=post action=/config><label>Rede Wi-Fi (SSID)<input name=ssid maxlength=32 value=\"");
    h += escaparHtml(cfgSsid);
    h += F("\"></label><label>Senha da rede (em branco = manter)<input name=senha type=password maxlength=63></label><label>Servidor<input name=servidor value=\"");
    h += escaparHtml(cfgServidor);
    h += F("\"></label>");
    h += campoSenhaEquip;
    h += F("<button>Salvar</button></form><p style='color:#666;font-size:13px'>Trocando a rede: o coletor testa a nova por até 3 min e só fica nela se "
           "conseguir falar com o servidor; senão volta sozinho para a atual. Trocando o servidor: grava e reinicia.</p>");
    h += F("<h3>Ações</h3><form method=post action=/acao style='display:flex;flex-wrap:wrap;gap:8px;align-items:end'>");
    h += campoSenhaEquip.length() ? String(F("<div style='flex-basis:100%'>")) + campoSenhaEquip + F("</div>") : String("");
    h += F("<button name=acao value=identificar>Piscar o LED (30 s)</button><button name=acao value=reiniciar>Reiniciar</button>");
    if (apAtivo && wifiOk) h += F("<button name=acao value=fechar_ap>Fechar a rede própria</button>");
    h += F("</form>");
  }
  if (viaAp) {
    h += F("<p style='color:#666'>Servidor: deixe <b>");
    h += SERVIDOR_PADRAO;
    h += F("</b> (o painel da fábrica é achado sozinho). Sem a chave do painel, o aparelho pede cadastro e aparece em "
           "Configurações → Máquinas → Coletores como <b>aguardando aprovação</b>: confira a etiqueta e adote.</p>");
  }
  servidorWeb.send(200, F("text/html; charset=utf-8"), h);
}

// 4.0.0-alfa.8: pela rede propria basta estar conectado; pelo IP na rede da
// fabrica pede a senha do equipamento (a da rede propria). 5 erros: 1 min parado.
uint8_t senhasErradas = 0;
unsigned long bloqueioSenhaAte = 0;

void responderTexto(int codigo, const String &msg) {
  String h = F("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
               "<body style='font-family:system-ui,sans-serif;margin:16px;max-width:560px'><p>");
  h += msg;
  h += F("</p><p><a href=/>voltar</a></p>");
  servidorWeb.send(codigo, F("text/html; charset=utf-8"), h);
}

bool autorizadoNaPagina() {
  if (pedidoPelaRedeDeSocorro()) return true;
  if (bloqueioSenhaAte && (long)(bloqueioSenhaAte - millis()) > 0) {
    responderTexto(429, F("Muitas senhas erradas: espere 1 minuto."));
    return false;
  }
  bloqueioSenhaAte = 0;
  String esperada = cfgApSenha.length() >= 8 ? cfgApSenha : String("coletor-") + etiqueta.substring(3);
  if (iguaisSemPressa(servidorWeb.arg("senha_equip"), esperada)) {
    senhasErradas = 0;
    return true;
  }
  if (++senhasErradas >= 5) {
    senhasErradas = 0;
    bloqueioSenhaAte = millis() + 60000UL;
    if (!bloqueioSenhaAte) bloqueioSenhaAte = 1;
  }
  responderTexto(403, F("Senha do equipamento errada (é a mesma da rede COLETOR-xxxxxx)."));
  return false;
}

void responderConfig() {
  if (!autorizadoNaPagina()) return;
  String ssid = servidorWeb.arg("ssid"), senha = servidorWeb.arg("senha"), srv = servidorWeb.arg("servidor");
  ssid.trim();
  srv.trim();
  if (!ssid.length() || ssid.length() > 32 || senha.length() > 63 || !srv.startsWith("http://")) {
    responderTexto(400, F("Dados inválidos (rede até 32 caracteres; servidor começando com http://)."));
    return;
  }
  if (senha.length() && senha.length() < 8) {
    responderTexto(400, F("A senha do Wi-Fi tem de 8 a 63 caracteres (em branco = manter a atual)."));
    return;
  }
  bool mudaServidor = srv != cfgServidor;
  String senhaFinal = senha.length() ? senha : cfgSenha;
  bool mudaRede = ssid != cfgSsid || senhaFinal != cfgSenha;
  // sem rede configurada, ou trocando o servidor: grava e reinicia (como antes)
  if (!cfgSsid.length() || !provisionado() || mudaServidor) {
    prefs.putString("ssid", ssid);
    if (senha.length()) prefs.putString("senha", senha);
    prefs.putString("servidor", srv);
    responderTexto(200, F("Salvo. Reiniciando..."));
    reiniciarEmMs = millis() + 1500;
    return;
  }
  if (!mudaRede) {
    responderTexto(200, F("Nada mudou."));
    return;
  }
  if (redeTesteDesde || pedidoRedePagina) {
    responderTexto(409, F("Já está testando uma rede nova: espere o resultado (até 3 min)."));
    return;
  }
  strlcpy(ssidPagina, ssid.c_str(), sizeof(ssidPagina));
  strlcpy(senhaPagina, senhaFinal.c_str(), sizeof(senhaPagina));
  pedidoRedePagina = true;
  String msg = F("Testando a rede <b>");
  msg += escaparHtml(ssid);
  msg += F("</b> por até 3 min. Se o coletor não conseguir falar com o servidor por ela, volta sozinho para <b>");
  msg += escaparHtml(cfgSsid);
  msg += F("</b>. Esta página pode parar de responder durante o teste; o resultado aparece no painel.");
  responderTexto(200, msg);
}

void responderAcao() {
  if (!autorizadoNaPagina()) return;
  String acao = servidorWeb.arg("acao");
  if (acao == "identificar") {
    identificarAte = millis() + IDENTIFICAR_MS;
    responderTexto(200, F("LED piscando por 30 s."));
  } else if (acao == "reiniciar") {
    responderTexto(200, F("Reiniciando... (nenhum ciclo se perde)"));
    reiniciarEmMs = millis() + 1500;
  } else if (acao == "fechar_ap") {
    pedidoFecharAp = true;
    responderTexto(200, F("A rede própria vai desligar (quem estiver nela cai)."));
  } else {
    responderTexto(400, F("Ação inválida."));
  }
}

bool hex64(const String &s);

// POST /provisionar (JSON) - so pela rede de socorro. O painel do computador da
// fabrica entra nela e grava tudo de uma vez (o que a USB fazia).
void responderProvisionar() {
  if (!pedidoPelaRedeDeSocorro()) {
    servidorWeb.send(403, F("application/json"), F("{\"ok\":false,\"erro\":\"so pela rede de socorro\"}"));
    return;
  }
  String c = servidorWeb.arg("plain");
  String ssid = jsonTexto(c, "ssid"), senha = jsonTexto(c, "senha"), srv = jsonTexto(c, "servidor");
  String chave = jsonTexto(c, "chave"), apsenha = jsonTexto(c, "apsenha");
  chave.toLowerCase();
  long hora = 0;
  jsonNumero(c, "hora", hora);
  while (srv.endsWith("/")) srv.remove(srv.length() - 1);
  if (!ssid.length() || ssid.length() > 32 || senha.length() > 63 || !srv.startsWith("http://") || !hex64(chave) ||
      (apsenha.length() && (apsenha.length() < 8 || apsenha.length() > 63))) {
    servidorWeb.send(400, F("application/json"), F("{\"ok\":false,\"erro\":\"dados invalidos\"}"));
    return;
  }
  prefs.putString("ssid", ssid);
  prefs.putString("senha", senha);
  prefs.putString("servidor", srv);
  prefs.putString("chave", chave);
  prefs.putBool("chloc", false);  // chave do painel (derivada da mestra): nada a aprovar
  prefs.putBool("chapr", true);
  if (apsenha.length()) prefs.putString("apsenha", apsenha);
  if (hora > 1700000000L) definirHora((uint32_t)hora, "painel pelo Wi-Fi");
  String r = F("{\"ok\":true,\"dispositivo\":\"");
  r += idDispositivo;
  r += F("\",\"etiqueta\":\"");
  r += etiqueta;
  r += F("\"}");
  servidorWeb.send(200, F("application/json"), r);
  Serial.println(F("# Configurado pelo painel (Wi-Fi) - reiniciando"));
  reiniciarEmMs = millis() + 1500;
}

void iniciarServidorWeb() {
  servidorWeb.on("/", HTTP_GET, responderPagina);
  servidorWeb.on("/info", HTTP_GET, []() { servidorWeb.send(200, F("application/json"), infoJson()); });
  servidorWeb.on("/config", HTTP_POST, responderConfig);
  servidorWeb.on("/acao", HTTP_POST, responderAcao);
  servidorWeb.on("/provisionar", HTTP_POST, responderProvisionar);
  servidorWeb.onNotFound([]() { servidorWeb.send(404, F("text/plain"), F("nao encontrado")); });
  servidorWeb.begin();
}

// =====================================================================
// Serial: provisionamento e bancada (115200)
// =====================================================================
String linhaSerial;

bool hex64(const String &s) {
  if (s.length() != 64) return false;
  for (size_t i = 0; i < s.length(); i++)
    if (!isxdigit(s[i])) return false;
  return true;
}

void tratarComando(String cmd) {
  cmd.trim();
  if (!cmd.length()) return;
  int esp = cmd.indexOf(' ');
  String nome = esp < 0 ? cmd : cmd.substring(0, esp);
  String valor = esp < 0 ? String("") : cmd.substring(esp + 1);
  nome.toUpperCase();
  if (nome == "ID") {
    Serial.print(F("ID "));
    Serial.println(idDispositivo);
  } else if (nome == "STATUS") {
    Serial.print(F("STATUS "));
    Serial.println(infoJson());
  } else if (nome == "SSID") {
    if (!valor.length() || valor.length() > 32) { Serial.println(F("ERRO SSID")); return; }
    prefs.putString("ssid", valor);
    cfgSsid = valor;
    Serial.println(F("OK SSID"));
  } else if (nome == "SENHA") {
    if (valor.length() > 63) { Serial.println(F("ERRO SENHA")); return; }
    prefs.putString("senha", valor);
    cfgSenha = valor;
    Serial.println(F("OK SENHA"));
  } else if (nome == "SSID2") {  // 4.1.0: rede reserva (vazio = apagar)
    if (valor.length() > 32 || (valor.length() && valor == cfgSsid)) { Serial.println(F("ERRO SSID2")); return; }
    if (valor.length()) prefs.putString("ssid2", valor);
    else { prefs.remove("ssid2"); prefs.remove("senha2"); cfgSenha2 = ""; }
    cfgSsid2 = valor;
    Serial.println(F("OK SSID2"));
  } else if (nome == "SENHA2") {
    if (valor.length() > 63) { Serial.println(F("ERRO SENHA2")); return; }
    prefs.putString("senha2", valor);
    cfgSenha2 = valor;
    Serial.println(F("OK SENHA2"));
  } else if (nome == "SERVIDOR") {
    valor.trim();
    while (valor.endsWith("/")) valor.remove(valor.length() - 1);
    if (!valor.startsWith("http://")) { Serial.println(F("ERRO SERVIDOR")); return; }
    prefs.putString("servidor", valor);
    cfgServidor = valor;
    Serial.println(F("OK SERVIDOR"));
  } else if (nome == "CHAVE") {
    valor.trim();
    valor.toLowerCase();
    if (!hex64(valor)) { Serial.println(F("ERRO CHAVE")); return; }
    prefs.putString("chave", valor);
    cfgChave = valor;
    Serial.println(F("OK CHAVE"));  // a chave nunca e impressa
  } else if (nome == "APSENHA") {
    if (valor.length() < 8 || valor.length() > 63) { Serial.println(F("ERRO APSENHA")); return; }
    prefs.putString("apsenha", valor);
    cfgApSenha = valor;
    Serial.println(F("OK APSENHA"));
  } else if (nome == "HORA") {
    long epoch = valor.toInt();
    if (epoch < 1700000000L) { Serial.println(F("ERRO HORA")); return; }
    definirHora((uint32_t)epoch, "serial");
    Serial.println(F("OK HORA"));
  } else if (nome == "REINICIAR") {
    Serial.println(F("OK REINICIAR"));
    reiniciarEmMs = millis() + 500;
  } else if (nome == "SIM") {
    valor.trim();
    simulacao = valor == "1" ? 1 : valor == "0" ? 0 : -1;
    Serial.print(F("OK SIM "));
    Serial.println(simulacao);
  } else if (nome == "AP") {
    pedidoAp = true;
    Serial.println(F("OK AP"));
  } else {
    Serial.println(F("ERRO comando desconhecido"));
  }
}

void lerSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (linhaSerial.length()) tratarComando(linhaSerial);
      linhaSerial = "";
    } else if (linhaSerial.length() < 200) {
      linhaSerial += c;
    }
  }
}

// =====================================================================
// setup / loop
// =====================================================================
unsigned long botaoDesde = 0;

void atualizarLed() {
  if (identificarAte && (long)(identificarAte - millis()) > 0) {
    digitalWrite(PINO_LED, (millis() / 125) % 2);  // piscando rapido: "estou aqui"
    return;
  }
  identificarAte = 0;
  digitalWrite(PINO_LED, ligada ? HIGH : LOW);
}

void setup() {
  Serial.begin(115200);
  delay(200);
  pinMode(PINO_ENTRADA, INPUT_PULLUP);
  pinMode(PINO_BOTAO, INPUT_PULLUP);
  pinMode(PINO_LED, OUTPUT);
  mutexFlash = xSemaphoreCreateMutex();
  motivoReset = esp_reset_reason();
  verificarImagemNoBoot();  // 4.0.0-alfa.5: imagem nova aguardando confirmacao?

  prefs.begin("coletor", false);
  contagemBoots = prefs.getUInt("boots", 0) + 1;
  prefs.putUInt("boots", contagemBoots);
  iniciarIdentidade();
  carregarConfig();

  Serial.print(F("Coletor Individual - firmware "));
  Serial.print(FIRMWARE_VERSAO);
  Serial.print(F(" - "));
  Serial.print(idDispositivo);
  Serial.print(F(" ("));
  Serial.print(etiqueta);
  Serial.println(')');

  iniciarArmazenamento();
  iniciarRelogio();
  registrarBoot();
  recuperarEstado();
  atualizarLed();

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(false);  // a tarefa de rede escolhe o AP de melhor sinal
  iniciarServidorWeb();
  if (!provisionado()) Serial.println(F("# Aparelho NAO provisionado: rode ferramentas/provisionar_coletor.py com ele na USB"));
  xTaskCreatePinnedToCore(tarefaRede, "rede", 10240, nullptr, 1, &tarefaRedeHandle, 0);
  iniciarNuvem();  // 4.0.0-alfa.10: caminho duplo
}

void loop() {
  bool bruta = lerContatoLigado();
  if (bruta != leituraEstavel) {
    instanteMudanca = millis();
    leituraEstavel = bruta;
  }
  if (millis() - instanteMudanca > cfgDebounceMs && leituraEstavel != ligada) mudarEstado(leituraEstavel, simulacao >= 0);
  if (ligada && millis() - ultimoSalvamentoMs >= INTERVALO_SALVAMENTO_MS) {
    salvarEstado(true, (millis() - instanteInicioCiclo) / 1000UL);
    ultimoSalvamentoMs = millis();
  }
  if (horaValida && rtcPresente && millis() - ultimoResyncRtcMs >= INTERVALO_RESYNC_RTC_MS) ressincronizarRtc();

  if (digitalRead(PINO_BOTAO) == LOW) {
    if (!botaoDesde) botaoDesde = millis();
    else if (millis() - botaoDesde >= BOTAO_AP_MS) {
      pedidoAp = true;
      botaoDesde = 0;
      identificarAte = millis() + 3000;  // pisca para confirmar
    }
  } else {
    botaoDesde = 0;
  }

  atualizarLed();
  vigiarOtaPendente();
  servidorWeb.handleClient();
  lerSerial();
  if (ESP.getFreeHeap() < HEAP_MINIMO_SEGURO && !ligada) {
    Serial.println(F("# Memoria livre baixa - reiniciando com seguranca"));
    reiniciarEmMs = millis() + 500;
  }
  if (reiniciarEmMs && (long)(millis() - reiniciarEmMs) >= 0) {
    if (ligada) salvarEstado(true, (millis() - instanteInicioCiclo) / 1000UL);
    delay(100);
    ESP.restart();
  }
  delay(2);
}
