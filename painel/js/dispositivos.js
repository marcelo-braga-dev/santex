/*
 * Painel 2.0 - Coletores (Configuracoes -> Maquinas -> Coletores).
 * Usa o que o index.html expoe em window.PainelNucleo.
 *
 * Dois tipos de coletor:
 *   - Coletor Central   (perfil "multi"): um ESP32 com varias maquinas
 *     ligadas nele por fio (as Enfestadeiras, firmware 3.x). Entra sozinho.
 *   - Coletor Individual (perfil "unitario"): um ESP32 em cada maquina
 *     (firmware 4.0). Aparece como "Novo" no primeiro contato e so grava
 *     dados depois de ADOTADO numa maquina de um setor.
 *
 * GET /dispositivos a cada 10 s enquanto o cartao esta na tela. Acoes
 * (POST /dispositivos) so no computador da fabrica - na VPS e so leitura.
 *
 * 2.0.0-alfa.6:
 *   - "+ Novo coletor (USB)": depois de gravar o firmware, a placa ainda na
 *     USB deste computador e preparada por aqui (rede Wi-Fi, servidor, chave,
 *     hora) e ja sai adotada na maquina - sem terminal (/coletores/usb);
 *   - firmware pelo Wi-Fi: envia-se o .bin uma vez (/coletores/firmware) e
 *     "Atualizar firmware" (um) ou "Atualizar todos": o aparelho baixa,
 *     confere o SHA-256 e reinicia na versao nova.
 *
 * 2.0.0-alfa.8 (cadastro sem USB):
 *   - "Procurar coletores pelo Wi-Fi": acha as redes COLETOR-xxxxxx; o
 *     computador entra na escolhida por ~30 s, grava tudo e volta (/coletores/wifi);
 *   - placa configurada pelo celular aparece "aguardando aprovacao": adotar aprova.
 */
(function () {
  "use strict";
  const N = window.PainelNucleo;
  if (!N) return;
  const esc = N.escaparHtml;
  const NOME_TIPO = { multi: "Coletor Central", unitario: "Coletor Individual" };
  const NOME_SITUACAO = { novo: "Novos — aguardando adoção", ativo: "Em uso", reserva: "Reservas", bloqueado: "Bloqueados" };
  const ORDEM = ["novo", "ativo", "reserva", "bloqueado"];
  let estado = null; // resposta do GET /dispositivos
  let aberto = null; // {tipo: "adotar"|"trocar"|"renomear", id}
  let ocupado = false;
  let timer = null;
  // "+ Novo coletor (USB)": {portas, servidores, rede, leituraPeloCabo, placa, ocupado, msg, ok}
  let usb = null;
  // "Procurar coletores pelo Wi-Fi": {coletores, conexao, servidores, rede, alvo, ocupado, msg, ok}
  let wifi = null;

  function $(id) { return document.getElementById(id); }

  function etiqueta(id) {
    if (/^esp-[0-9A-F]{12}$/.test(id)) return "CI-" + id.slice(-6);
    return "CC-" + id.split("-").pop().slice(-6);
  }

  function nomeSetor(slug) {
    const s = N.setores.find((x) => x.id === slug);
    return s ? s.nome : slug || "—";
  }

  function haQuanto(iso) {
    if (!iso) return "nunca";
    const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
    if (s < 60) return `há ${s} s`;
    if (s < 3600) return `há ${Math.round(s / 60)} min`;
    if (s < 86400) return `há ${Math.round(s / 3600)} h`;
    return `há ${Math.round(s / 86400)} dia(s)`;
  }

  function sinal(rssi) {
    if (typeof rssi !== "number" || rssi >= 0) return "—";
    const nivel = rssi >= -60 ? "bom" : rssi >= -70 ? "ok" : rssi >= -75 ? "fraco" : "ruim";
    return `<span class="dv-sinal dv-${nivel}">${rssi} dBm</span>`;
  }

  async function buscar() {
    try {
      const res = await fetch(N.CONTROLE_URL + "/dispositivos", { cache: "no-store", headers: N.cabecalhosControle() });
      if (!res.ok) return null;
      return await res.json();
    } catch (e) { return null; }
  }

  function podeAlterar() { return !!(estado && estado.podeAlterar && N.podeEditar); }

  function botao(acao, id, texto, op) {
    op = op || {};
    return `<button class="btn small${op.primario ? " primary" : ""}" type="button" data-dv="${acao}" data-id="${esc(id)}"` +
      `${op.titulo ? ` title="${esc(op.titulo)}"` : ""}>${texto}</button>`;
  }

  // proxima maquina livre do setor (nenhum aparelho ativo nela)
  function maquinaLivre(slug) {
    const ocupadas = new Set((estado?.dispositivos || []).filter((d) => d.situacao === "ativo" && d.setor === slug && d.maquina).map((d) => d.maquina));
    for (let m = 1; m <= 64; m++) if (!ocupadas.has(m)) return m;
    return 1;
  }

  function formAdotar(d) {
    const setores = N.setores.filter((s) => s.ativo);
    const preferido = setores.find((s) => s.tipoColeta === "unitario") || setores[0];
    const opcoes = setores.map((s) => `<option value="${esc(s.id)}"${s === preferido ? " selected" : ""}>${esc(s.nome)}</option>`).join("");
    return `<div class="dv-form"><label class="config-field">Setor<select class="select" id="dv-setor">${opcoes}</select></label>` +
      `<label class="config-field">Máquina nº<input class="input" id="dv-maquina" type="number" min="1" max="64" step="1" value="${preferido ? maquinaLivre(preferido.id) : 1}" /></label>` +
      `<label class="config-field">Apelido (opcional)<input class="input" id="dv-apelido" maxlength="40" value="${esc(d.apelido || "")}" placeholder="Ex.: Reta 12" /></label>` +
      `<span class="dv-form-acoes">${botao("confirmar-adotar", d.dispositivo, "Adotar", { primario: true })}${botao("cancelar", d.dispositivo, "Cancelar")}</span></div>`;
  }

  function formTrocar(d) {
    const candidatos = (estado.dispositivos || []).filter((x) => x.perfil === "unitario" && (x.situacao === "novo" || x.situacao === "reserva"));
    if (!candidatos.length) {
      return `<div class="dv-form"><span class="cfg-nota">Nenhum aparelho novo ou reserva disponível. Ligue o aparelho substituto (provisionado) e espere ele aparecer em “Novos”.</span>` +
        `<span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Fechar")}</span></div>`;
    }
    const opcoes = candidatos.map((x) => `<option value="${esc(x.dispositivo)}">${esc(etiqueta(x.dispositivo))}${x.apelido ? " · " + esc(x.apelido) : ""}${x.semSinal ? " (sem sinal)" : ""}</option>`).join("");
    return `<div class="dv-form"><label class="config-field">Aparelho que assume a máquina<select class="select" id="dv-novo">${opcoes}</select></label>` +
      `<span class="dv-form-acoes">${botao("confirmar-trocar", d.dispositivo, "Trocar", { primario: true })}${botao("cancelar", d.dispositivo, "Cancelar")}</span></div>`;
  }

  function formRenomear(d) {
    return `<div class="dv-form"><label class="config-field">Apelido<input class="input" id="dv-apelido" maxlength="40" value="${esc(d.apelido || "")}" /></label>` +
      `<span class="dv-form-acoes">${botao("confirmar-renomear", d.dispositivo, "Salvar", { primario: true })}${botao("cancelar", d.dispositivo, "Cancelar")}</span></div>`;
  }

  function linha(d) {
    const s = d.saude || {};
    const individual = d.perfil === "unitario";
    const onde = d.situacao === "ativo"
      ? (individual ? `${esc(nomeSetor(d.setor))} · Máquina ${esc(String(d.maquina))}` : `${esc(nomeSetor(d.setor))} · várias máquinas`)
      : "—";
    const contato = d.semSinal ? `<span class="dv-semsinal">sem sinal · ${haQuanto(d.ultimo_contato)}</span>` : `<span class="dv-ok">${haQuanto(d.ultimo_contato)}</span>`;
    const detalhes = [
      `${NOME_TIPO[d.perfil] || d.perfil}`,
      d.firmware ? `firmware ${esc(d.firmware)}` : "",
      d.ip ? `IP ${esc(d.ip)}` : "",
      d.bssid ? `AP ${esc(d.bssid)}` : "",
      typeof s.flash_uso_pct === "number" ? `memória ${s.flash_uso_pct}%` : "",
      typeof s.resets_1h === "number" && s.resets_1h ? `${s.resets_1h} reinício(s) na última hora` : "",
      s.hora_valida === false ? "relógio sem hora" : "",
      s.ota ? `última atualização: ${esc(s.ota)}` : "",
      d.aguardandoAprovacao ? "cadastrado pelo celular — confira a etiqueta na placa antes de adotar" : "",
    ].filter(Boolean).join(" · ");
    const fw = estado && estado.firmwareColetor;
    // 2.0: acao principal a vista; o resto no menu "Mais" (lista com 50 coletores)
    let principais = "", mais = "";
    if (podeAlterar()) {
      if (individual && (d.situacao === "novo" || d.situacao === "reserva")) principais += botao("adotar", d.dispositivo, "Adotar", { primario: true });
      if (individual && d.aguardandoAprovacao && d.situacao === "ativo") principais += botao("aprovar", d.dispositivo, "Aprovar chave nova", { primario: true, titulo: "A placa foi regravada e pediu uma chave nova pelo celular" });
      if (individual && fw && d.firmware !== fw.versao && d.situacao !== "bloqueado") {
        principais += botao("atualizar", d.dispositivo, d.comandoPendente === "ota" ? "Atualizando…" : `Atualizar → ${esc(fw.versao)}`,
          { titulo: "O aparelho baixa o firmware deste computador pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde)" });
      }
      if (individual && d.situacao !== "bloqueado") principais += botao("identificar", d.dispositivo, d.comandoPendente === "identificar" ? "Identificando…" : "Identificar", { titulo: "Faz o LED do aparelho piscar por 30 s" });
      if (individual && d.situacao === "ativo") mais += botao("trocar", d.dispositivo, "Trocar de aparelho", { titulo: "Outro aparelho assume esta máquina (aparelho com defeito)" }) + botao("liberar", d.dispositivo, "Liberar da máquina", { titulo: "Tira o aparelho da máquina (vira reserva)" });
      if (individual && d.situacao !== "bloqueado") mais += botao("reiniciar", d.dispositivo, "Reiniciar");
      mais += botao("renomear", d.dispositivo, "Apelido");
      if (individual) mais += d.situacao === "bloqueado" ? botao("desbloquear", d.dispositivo, "Desbloquear") : botao("bloquear", d.dispositivo, "Bloquear", { titulo: "Recusa os envios deste aparelho (perdido ou estranho)" });
    }
    const menu = mais ? `<details class="dv-mais"><summary class="btn small" title="Mais ações">Mais<svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg></summary><div class="dv-menu">${mais}</div></details>` : "";
    const acoes = principais + menu;
    const form = aberto && aberto.id === d.dispositivo
      ? (aberto.tipo === "adotar" ? formAdotar(d) : aberto.tipo === "trocar" ? formTrocar(d) : formRenomear(d)) : "";
    const st = d.situacao === "bloqueado" ? "bloqueado" : d.semSinal ? "semsinal" : d.situacao === "ativo" ? "ok" : "espera";
    return `<div class="dv-linha dv-st-${st}${d.semSinal && d.situacao === "ativo" ? " dv-alerta" : ""}">` +
      `<div class="dv-topo"><span class="dv-ponto" title="${d.semSinal ? "Sem sinal" : "Com sinal"}"></span><span class="dv-etiqueta">${esc(etiqueta(d.dispositivo))}</span>${d.aguardandoAprovacao ? `<span class="st-selo">aguardando aprovação</span>` : ""}${d.apelido ? `<span class="dv-apelido">${esc(d.apelido)}</span>` : ""}` +
      `<span class="dv-onde">${onde}</span><span class="dv-contato">${contato} · ${sinal(d.rssi)}</span>` +
      (acoes ? `<div class="dv-acoes">${acoes}</div>` : "") + `</div>` +
      `<div class="dv-detalhes">${detalhes}<span class="dv-id">${esc(d.dispositivo)}</span></div>` + form + `</div>`;
  }

  let ultimoHtml = "";
  function render(forcar) {
    const corpo = $("cfg-dispositivos-corpo");
    if (!corpo) return;
    if ((aberto || usb || wifi) && forcar !== true) return; // formulario aberto: so a propria acao redesenha
    if (forcar !== true && corpo.querySelector(".dv-mais[open]")) return; // menu "Mais" aberto: espera fechar
    let html;
    if (!estado) {
      html = `<div class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</div>`;
    } else {
      const lista = estado.dispositivos || [];
      const alertas = (estado.alertas || []).filter((a) => a.tipo !== "novo");
      const htmlAlertas = alertas.length
        ? `<div class="dv-alertas">${alertas.map((a) => `<div class="dv-aviso dv-${esc(a.nivel)}">${esc(a.texto)}</div>`).join("")}</div>` : "";
      const grupos = ORDEM.map((sit) => {
        const itens = lista.filter((d) => d.situacao === sit);
        if (!itens.length) return "";
        return `<div class="dv-grupo"><div class="dv-grupo-titulo">${NOME_SITUACAO[sit]} <span>${itens.length}</span></div>${itens.map(linha).join("")}</div>`;
      }).join("");
      const vazio = lista.length ? "" : `<div class="cfg-nota">Nenhum coletor ainda. O Coletor Central das Enfestadeiras aparece no primeiro contato; um Coletor Individual aparece em “Novos” quando é ligado já provisionado.</div>`;
      const nota = podeAlterar()
        ? "Coletor Individual: adote numa máquina para começar a gravar — antes disso, os ciclos ficam guardados no próprio aparelho. “Trocar” passa a máquina para outro aparelho sem mexer no histórico."
        : (N.modoNuvem ? "Somente leitura: os coletores são gerenciados no computador da fábrica." : "Somente leitura: gerencie no computador do painel (ou com o PIN).");
      html = barraFerramentas() + (usb ? formUsb() : "") + (wifi ? formWifi() : "") + htmlAlertas + grupos + vazio +
        `<div class="st-erro" id="dv-erro" role="alert"></div><div class="cfg-nota">${nota}</div>`;
    }
    if (html === ultimoHtml && corpo.innerHTML) return;
    ultimoHtml = html;
    corpo.innerHTML = html;
  }

  function erro(texto) { const e = $("dv-erro"); if (e) e.textContent = texto || ""; }

  // --- barra: novo coletor pela USB e firmware pelo Wi-Fi ---------------------
  function barraFerramentas() {
    if (!podeAlterar()) return "";
    const fw = estado.firmwareColetor;
    const desatualizados = fw ? (estado.dispositivos || []).filter((d) => d.perfil === "unitario" && d.situacao !== "bloqueado" && d.firmware !== fw.versao).length : 0;
    const novo = estado.esteComputador
      ? botao("usb-abrir", "", usb ? "Fechar o preparo pela USB" : "+ Novo coletor (USB)", { primario: !usb, titulo: "Preparar uma placa com o firmware já gravado, ligada na USB deste computador" }) +
        botao("wifi-abrir", "", wifi ? "Fechar a busca pelo Wi-Fi" : "Procurar coletores pelo Wi-Fi", { titulo: "Cadastrar uma placa ligada na fonte, sem USB (pela rede de socorro COLETOR-xxxxxx)" })
      : "";
    const textoFw = fw
      ? `Firmware para atualizar pelo Wi-Fi: <strong>${esc(fw.versao)}</strong> <span class="dv-fw-data">(enviado ${esc(String(fw.enviadoEm || "").replace("T", " ").slice(0, 16))})</span>`
      : "Nenhum firmware enviado para atualizar pelo Wi-Fi.";
    // o cartao "Coletor Central (ESP32)" saiu: o diagnostico abre por aqui
    const diag = !N.modoNuvem ? `<button class="btn small" type="button" data-cfg-ir="esp" title="Relógio, rede, memória, eventos, ações e a conexão (Wi-Fi ou cabo) do Coletor Central">Diagnóstico do Coletor Central</button>` : "";
    return `<div class="dv-barra"><div class="dv-barra-acoes">${novo}${diag}</div>` +
      `<div class="dv-fw"><span>${textoFw}</span>` +
      `<label class="btn small" title="O .bin do sketch firmware/coletor_individual (Arduino IDE: Sketch → Exportar binário compilado)">Enviar firmware (.bin)` +
      `<input type="file" id="dv-fw-arquivo" accept=".bin" hidden /></label>` +
      (desatualizados ? botao("atualizar-todos", "", `Atualizar todos (${desatualizados})`, { titulo: "Pede a atualização a todos os Coletores Individuais em outra versão" }) : "") +
      `</div></div>`;
  }

  function formUsb() {
    if (!usb.portas) return `<div class="dv-usb"><div class="cfg-nota">Procurando as portas USB…</div></div>`;
    const dis = usb.ocupado ? " disabled" : "";
    const opcoesPorta = usb.portas.length
      ? usb.portas.map((p) => `<option value="${esc(p.porta)}"${p.porta === usb.porta ? " selected" : ""}>${esc(p.porta)} — ${esc(p.descricao)}${p.provavelEsp ? "" : " (não parece ESP32)"}</option>`).join("")
      : `<option value="">nenhuma placa na USB</option>`;
    const placa = usb.placa
      ? `<div class="dv-usb-placa">Placa: <strong>${esc(usb.placa.etiqueta)}</strong> · ${esc(usb.placa.dispositivo)} · firmware ${esc(usb.placa.firmware)}` +
        `${usb.placa.provisionado ? " · já estava preparada (será preparada de novo)" : ""}${usb.cadastro ? ` · já conhecida pelo painel (${esc(usb.cadastro.situacao)})` : ""}</div>` : "";
    const setores = N.setores.filter((s) => s.ativo);
    const opSetor = `<option value="">— adotar depois —</option>` + setores.map((s) =>
      `<option value="${esc(s.id)}"${s.id === usb.setor ? " selected" : ""}>${esc(s.nome)}</option>`).join("");
    const opServidor = (usb.servidores || []).map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("") || `<option value="">(sem rede)</option>`;
    const msg = usb.msg ? `<div class="${usb.ok ? "dv-usb-ok" : "st-erro"}">${esc(usb.msg)}</div>` : "";
    const aviso = usb.leituraPeloCabo ? `<div class="st-erro">A leitura do Coletor Central está ligada pelo cabo USB: pause a leitura antes de preparar um coletor.</div>` : "";
    return `<div class="dv-usb">
      <div class="dv-usb-titulo">Preparar um Coletor Individual pela USB <span>(firmware já gravado; a placa ligada neste computador)</span></div>
      ${aviso}
      <div class="dv-usb-grade">
        <label class="config-field">1. Porta USB<span class="dv-usb-linha"><select class="select" id="dvu-porta"${dis}>${opcoesPorta}</select>${botao("usb-procurar", "", "Procurar")}${botao("usb-ler", "", "Ler placa")}</span></label>
        <label class="config-field">2. Rede Wi-Fi (SSID)<input class="input" id="dvu-ssid" maxlength="32" value="${esc(usb.ssid ?? (usb.rede.ssid || ""))}" placeholder="nome da rede"${dis} /></label>
        <label class="config-field">Senha da rede<input class="input" id="dvu-senha" type="password" maxlength="63" placeholder="${usb.rede.temSenha ? "guardada neste computador" : "senha do Wi-Fi"}"${dis} /></label>
        <label class="config-field dv-usb-check"><input type="checkbox" id="dvu-lembrar" checked${dis} /> lembrar a rede neste computador</label>
        <label class="config-field">3. Servidor (este computador)<select class="select" id="dvu-servidor"${dis}>${opServidor}</select></label>
        <label class="config-field">4. Adotar em<select class="select" id="dvu-setor"${dis}>${opSetor}</select></label>
        <label class="config-field">Máquina nº<input class="input" id="dvu-maquina" type="number" min="1" max="64" value="${usb.maquina || (usb.setor ? maquinaLivre(usb.setor) : 1)}"${dis} /></label>
        <label class="config-field">Apelido (opcional)<input class="input" id="dvu-apelido" maxlength="40" placeholder="Ex.: Tear 5"${dis} /></label>
      </div>
      ${placa}${msg}
      <div class="dv-form-acoes">${botao("usb-preparar", "", usb.ocupado ? "Preparando… não desconecte a placa" : "Preparar coletor", { primario: true })}</div>
    </div>`;
  }

  function formWifi() {
    if (!wifi.coletores) return `<div class="dv-usb"><div class="cfg-nota">Procurando as redes dos coletores…</div></div>`;
    const dis = wifi.ocupado ? " disabled" : "";
    const lista = wifi.coletores.length
      ? wifi.coletores.map((c) => `<label class="dv-wifi-item"><input type="radio" name="dvw-alvo" value="${esc(c.ssid)}"${c.ssid === wifi.alvo ? " checked" : ""}${dis} />` +
        `<strong>${esc(c.etiqueta)}</strong> <span>${esc(c.ssid)} · sinal ${c.sinal}%</span></label>`).join("")
      : `<div class="cfg-nota">Nenhuma placa sem configuração por perto. A placa precisa estar ligada (fonte ou USB) com a rede de socorro COLETOR-xxxxxx no ar — sem configuração ela liga sozinha; configurada, segure o botão BOOT por 5 s.${wifi.erro ? " (" + esc(wifi.erro) + ")" : ""}</div>`;
    const setores = N.setores.filter((s) => s.ativo);
    const opSetor = `<option value="">— adotar depois —</option>` + setores.map((s) => `<option value="${esc(s.id)}"${s.id === wifi.setor ? " selected" : ""}>${esc(s.nome)}</option>`).join("");
    const opServidor = (wifi.servidores || []).map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("") || `<option value="">(sem rede)</option>`;
    const msg = wifi.msg ? `<div class="${wifi.ok ? "dv-usb-ok" : "st-erro"}">${esc(wifi.msg)}</div>` : "";
    const rede = wifi.conexao && wifi.conexao.conectado ? `Este computador está em <strong>${esc(wifi.conexao.ssid)}</strong>` : "Este computador não está numa rede Wi-Fi";
    return `<div class="dv-usb">
      <div class="dv-usb-titulo">Cadastrar um Coletor Individual pelo Wi-Fi <span>(placa com o firmware 4.0.0-alfa.4 ou mais novo, ligada, sem USB)</span></div>
      <div class="dv-wifi-lista">${lista}</div>
      <div class="dv-form-acoes">${botao("wifi-procurar", "", "Procurar de novo")}</div>
      <div class="dv-usb-grade">
        <label class="config-field">Rede Wi-Fi da fábrica (SSID)<input class="input" id="dvw-ssid" maxlength="32" value="${esc(wifi.ssid ?? (wifi.rede.ssid || (wifi.conexao && wifi.conexao.ssid) || ""))}"${dis} /></label>
        <label class="config-field">Senha da rede<input class="input" id="dvw-senha" type="password" maxlength="63" placeholder="${wifi.rede.temSenha ? "guardada neste computador" : "senha do Wi-Fi"}"${dis} /></label>
        <label class="config-field dv-usb-check"><input type="checkbox" id="dvw-lembrar" checked${dis} /> lembrar a rede neste computador</label>
        <label class="config-field">Servidor (este computador)<select class="select" id="dvw-servidor"${dis}>${opServidor}</select></label>
        <label class="config-field">Adotar em<select class="select" id="dvw-setor"${dis}>${opSetor}</select></label>
        <label class="config-field">Máquina nº<input class="input" id="dvw-maquina" type="number" min="1" max="64" value="${wifi.maquina || (wifi.setor ? maquinaLivre(wifi.setor) : 1)}"${dis} /></label>
        <label class="config-field">Apelido (opcional)<input class="input" id="dvw-apelido" maxlength="40" placeholder="Ex.: Tear 5"${dis} /></label>
      </div>
      <div class="cfg-nota">${rede}. Para cadastrar, ele entra na rede da placa por ~30 s e volta sozinho: nesse intervalo o painel e a VPS ficam sem dados novos (nada se perde).</div>
      ${msg}
      <div class="dv-form-acoes">${botao("wifi-cadastrar", "", wifi.ocupado ? "Cadastrando… o computador volta para a rede sozinho" : "Cadastrar pelo Wi-Fi", { primario: true })}</div>
    </div>`;
  }

  async function wifiBuscar() {
    try {
      const res = await fetch(N.CONTROLE_URL + "/coletores/wifi", { cache: "no-store", headers: N.cabecalhosControle() });
      const dados = await res.json();
      if (!res.ok || !dados.ok) throw new Error(dados.erro || "erro");
      Object.assign(wifi, { coletores: dados.coletores, conexao: dados.conexao, servidores: dados.servidores, rede: dados.rede, erro: dados.erro });
      if (!wifi.alvo || !dados.coletores.some((c) => c.ssid === wifi.alvo)) wifi.alvo = (dados.coletores[0] || {}).ssid || "";
    } catch (e) {
      Object.assign(wifi, { coletores: [], servidores: [], rede: { ssid: "", temSenha: false }, msg: "Não consegui procurar as redes Wi-Fi.", ok: false });
    }
  }

  async function acaoWifi(tipo) {
    if (tipo === "wifi-abrir") {
      wifi = wifi ? null : { rede: { ssid: "", temSenha: false } };
      render(true);
      if (wifi) { await wifiBuscar(); render(true); }
      return;
    }
    const marcado = document.querySelector('input[name="dvw-alvo"]:checked');
    if (marcado) wifi.alvo = marcado.value;
    if ($("dvw-ssid")) { wifi.ssid = $("dvw-ssid").value.trim(); wifi.setor = $("dvw-setor").value; wifi.maquina = Math.round(Number($("dvw-maquina").value)) || 1; }
    if (tipo === "wifi-procurar") { wifi.msg = ""; wifi.coletores = null; render(true); await wifiBuscar(); render(true); return; }
    if (tipo === "wifi-cadastrar") {
      const senha = $("dvw-senha").value;
      const corpo = { acao: "cadastrar", ssidColetor: wifi.alvo, ssid: wifi.ssid, senha, lembrar: $("dvw-lembrar").checked,
        servidor: $("dvw-servidor").value, setor: wifi.setor || undefined, maquina: wifi.setor ? wifi.maquina : undefined,
        apelido: $("dvw-apelido").value.trim() || undefined };
      if (!corpo.ssidColetor) { Object.assign(wifi, { msg: "Escolha a placa (rede COLETOR-xxxxxx).", ok: false }); render(true); return; }
      if (!corpo.ssid) { Object.assign(wifi, { msg: "Informe a rede Wi-Fi da fábrica.", ok: false }); render(true); return; }
      if (!senha && !(wifi.rede.temSenha && wifi.rede.ssid === corpo.ssid)) { Object.assign(wifi, { msg: "Informe a senha da rede Wi-Fi.", ok: false }); render(true); return; }
      Object.assign(wifi, { ocupado: true, msg: `Entrando em ${corpo.ssidColetor} e gravando a configuração… (até ~1 min)`, ok: true }); render(true);
      let r;
      try {
        const res = await N.postControle("/coletores/wifi", corpo);
        r = await res.json().catch(() => ({}));
        if (!res.ok) r = { ok: false, erro: r.erro || "Não foi possível cadastrar." };
      } catch (e) { r = { ok: false, erro: "O painel perdeu o contato durante a troca de rede: confira se o computador voltou para a rede da fábrica." }; }
      if (!r.ok) { Object.assign(wifi, { ocupado: false, msg: r.erro, ok: false }); render(true); return; }
      if (Array.isArray(r.dispositivos)) estado = { ...estado, dispositivos: r.dispositivos };
      const onde = r.dispositivo && r.dispositivo.situacao === "ativo" ? ` e adotado em ${nomeSetor(r.dispositivo.setor)} · Máquina ${r.dispositivo.maquina}` : "";
      Object.assign(wifi, { ocupado: false, ok: !r.aviso, coletores: (wifi.coletores || []).filter((c) => c.ssid !== corpo.ssidColetor),
        msg: `${etiqueta(r.aparelho.dispositivo)} cadastrado${onde}. Ele reinicia, entra na rede da fábrica e aparece aqui em poucos segundos.${r.aviso ? " " + r.aviso : ""}` });
      if (onde && r.dispositivo.setor === N.setorAtual.id) N.recarregarConfig();
      if (onde && window.PainelSetores) window.PainelSetores.recarregar();
      render(true);
    }
  }

  async function usbBuscar() {
    try {
      const res = await fetch(N.CONTROLE_URL + "/coletores/usb", { cache: "no-store", headers: N.cabecalhosControle() });
      const dados = await res.json();
      if (!res.ok || !dados.ok) throw new Error(dados.erro || "erro");
      Object.assign(usb, { portas: dados.portas, servidores: dados.servidores, rede: dados.rede, leituraPeloCabo: dados.leituraPeloCabo });
      if (!usb.porta || !dados.portas.some((p) => p.porta === usb.porta)) usb.porta = (dados.portas.find((p) => p.provavelEsp) || dados.portas[0] || {}).porta || "";
      if (!dados.temChaveMestra) Object.assign(usb, { msg: "Este computador não tem a chave-mestra dos coletores (COLETOR_CHAVE_MESTRA): gere o aplicativo de novo.", ok: false });
    } catch (e) {
      Object.assign(usb, { portas: [], servidores: [], rede: { ssid: "", temSenha: false }, msg: "Não consegui consultar as portas USB.", ok: false });
    }
  }

  async function usbPost(corpo) {
    let res, dados;
    try {
      res = await N.postControle("/coletores/usb", corpo);
      dados = await res.json().catch(() => ({}));
    } catch (e) { return { ok: false, erro: e && e.somenteLeitura ? "Sem permissão." : "Servidor indisponível." }; }
    return res.ok && dados.ok ? dados : { ok: false, erro: dados.erro || "Não foi possível." };
  }

  function lerCamposUsb() {
    if (!usb || !$("dvu-porta")) return;
    usb.porta = $("dvu-porta").value;
    usb.ssid = $("dvu-ssid").value.trim();
    usb.setor = $("dvu-setor").value;
    usb.maquina = Math.round(Number($("dvu-maquina").value)) || 1;
  }

  async function acaoUsb(tipo) {
    if (tipo === "usb-abrir") {
      usb = usb ? null : { rede: { ssid: "", temSenha: false } };
      render(true);
      if (usb) { await usbBuscar(); render(true); }
      return;
    }
    lerCamposUsb();
    if (tipo === "usb-procurar") { usb.msg = ""; await usbBuscar(); render(true); return; }
    if (tipo === "usb-ler") {
      if (!usb.porta) { Object.assign(usb, { msg: "Nenhuma placa na USB: conecte e clique em Procurar.", ok: false }); render(true); return; }
      Object.assign(usb, { ocupado: true, msg: "Lendo a placa…", ok: true }); render(true);
      const r = await usbPost({ acao: "ler", porta: usb.porta });
      Object.assign(usb, { ocupado: false, placa: r.ok ? r.aparelho : null, cadastro: r.ok ? r.cadastro : null, msg: r.ok ? "" : r.erro, ok: r.ok });
      render(true);
      return;
    }
    if (tipo === "usb-preparar") {
      const senha = $("dvu-senha").value;
      const corpo = { acao: "preparar", porta: usb.porta, ssid: usb.ssid, senha, lembrar: $("dvu-lembrar").checked,
        servidor: $("dvu-servidor").value, setor: usb.setor || undefined, maquina: usb.setor ? usb.maquina : undefined,
        apelido: $("dvu-apelido").value.trim() || undefined };
      if (!corpo.porta) { Object.assign(usb, { msg: "Nenhuma placa na USB: conecte e clique em Procurar.", ok: false }); render(true); return; }
      if (!corpo.ssid) { Object.assign(usb, { msg: "Informe a rede Wi-Fi.", ok: false }); render(true); return; }
      if (!senha && !(usb.rede.temSenha && usb.rede.ssid === corpo.ssid)) { Object.assign(usb, { msg: "Informe a senha da rede Wi-Fi.", ok: false }); render(true); return; }
      if (corpo.setor && !(corpo.maquina >= 1 && corpo.maquina <= 64)) { Object.assign(usb, { msg: "Máquina de 1 a 64.", ok: false }); render(true); return; }
      Object.assign(usb, { ocupado: true, msg: "Gravando a rede, o servidor, a chave e a hora na placa…", ok: true }); render(true);
      const r = await usbPost(corpo);
      if (!r.ok) { Object.assign(usb, { ocupado: false, msg: r.erro, ok: false }); render(true); return; }
      if (Array.isArray(r.dispositivos)) estado = { ...estado, dispositivos: r.dispositivos };
      const onde = r.dispositivo && r.dispositivo.situacao === "ativo" ? ` e adotado em ${nomeSetor(r.dispositivo.setor)} · Máquina ${r.dispositivo.maquina}` : "";
      Object.assign(usb, { ocupado: false, placa: r.aparelho, cadastro: r.dispositivo, ok: !r.aviso,
        msg: `${r.aparelho.etiqueta} pronto${onde}. Desconecte a placa e instale na máquina: ela aparece aqui sozinha em poucos segundos.${r.aviso ? " " + r.aviso : ""}` });
      if (onde && r.dispositivo.setor === N.setorAtual.id) N.recarregarConfig();
      if (onde && window.PainelSetores) window.PainelSetores.recarregar();
      render(true);
    }
  }

  async function enviarFirmware(arquivo) {
    if (!arquivo) return;
    erro("");
    try {
      const res = await fetch(N.CONTROLE_URL + "/coletores/firmware", {
        method: "POST", headers: N.cabecalhosControle({ "Content-Type": "application/octet-stream" }), body: await arquivo.arrayBuffer() });
      const dados = await res.json().catch(() => ({}));
      if (!res.ok || !dados.ok) { erro(dados.erro || "Não foi possível enviar o firmware."); return; }
      estado = { ...estado, firmwareColetor: dados.firmwareColetor };
      N.avisoFlutuante(`Firmware ${dados.firmwareColetor.versao} pronto para atualizar pelo Wi-Fi.`);
      ultimoHtml = ""; render(true);
    } catch (e) { erro("Servidor indisponível."); }
  }

  async function atualizar() {
    const dados = await buscar();
    if (dados && Array.isArray(dados.dispositivos)) estado = dados;
    render();
  }

  async function enviar(corpo) {
    let res, dados;
    try {
      res = await N.postControle("/dispositivos", corpo);
      dados = await res.json().catch(() => ({}));
    } catch (e) {
      erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível.");
      return null;
    }
    if (!res.ok || !dados.ok) { erro(dados.erro || "Não foi possível salvar."); return null; }
    if (Array.isArray(dados.dispositivos)) estado = { ...estado, dispositivos: dados.dispositivos };
    return dados;
  }

  async function acao(tipo, id) {
    if (tipo.startsWith("usb-")) { await acaoUsb(tipo); return; }
    if (tipo.startsWith("wifi-")) { await acaoWifi(tipo); return; }
    if (tipo === "atualizar-todos") {
      const fw = estado && estado.firmwareColetor;
      if (!fw || !confirm(`Atualizar para o firmware ${fw.versao} todos os Coletores Individuais em outra versão?\n\nCada um baixa pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde).`)) return;
      const r = await enviar({ acao: "atualizar_todos" });
      if (r) { N.avisoFlutuante(`Atualização pedida a ${r.pedidos} coletor(es): vai no próximo contato de cada um.`); ultimoHtml = ""; render(true); }
      return;
    }
    const d = (estado?.dispositivos || []).find((x) => x.dispositivo === id);
    if (!d) return;
    if (tipo === "adotar" || tipo === "trocar" || tipo === "renomear") { aberto = { tipo, id }; ultimoHtml = ""; render(true); return; }
    if (tipo === "cancelar") { aberto = null; ultimoHtml = ""; render(true); return; }
    let r = null;
    if (tipo === "confirmar-adotar") {
      const setor = $("dv-setor").value, maquina = Math.round(Number($("dv-maquina").value));
      const apelido = ($("dv-apelido").value || "").trim();
      if (!setor || !(maquina >= 1 && maquina <= 64)) { erro("Escolha o setor e uma máquina de 1 a 64."); return; }
      if (apelido !== (d.apelido || "") && !(await enviar({ acao: "renomear", dispositivo: id, apelido }))) return;
      r = await enviar({ acao: "adotar", dispositivo: id, setor, maquina });
      if (r) {
        N.avisoFlutuante(`${etiqueta(id)} adotado: ${nomeSetor(setor)} · Máquina ${maquina}.`);
        if (setor === N.setorAtual.id) N.recarregarConfig(); // a maquina nova aparece na tela
        if (window.PainelSetores) window.PainelSetores.recarregar();
      }
    } else if (tipo === "confirmar-trocar") {
      const novo = $("dv-novo").value;
      if (!confirm(`O aparelho ${etiqueta(novo)} assume a máquina de ${etiqueta(id)}.\n\nO histórico continua na mesma máquina. Confirmar?`)) return;
      r = await enviar({ acao: "trocar", antigo: id, novo });
      if (r) N.avisoFlutuante(`${etiqueta(novo)} assumiu a máquina.`);
    } else if (tipo === "confirmar-renomear") {
      r = await enviar({ acao: "renomear", dispositivo: id, apelido: ($("dv-apelido").value || "").trim() });
    } else if (tipo === "liberar") {
      if (!confirm(`Liberar ${etiqueta(id)}? Ele sai da máquina e vira reserva. O histórico da máquina continua.`)) return;
      r = await enviar({ acao: "liberar", dispositivo: id });
    } else if (tipo === "bloquear") {
      if (!confirm(`Bloquear ${etiqueta(id)}? Os envios dele passam a ser recusados (e ele sai da máquina, se estiver em uma).`)) return;
      r = await enviar({ acao: "bloquear", dispositivo: id });
    } else if (tipo === "aprovar") {
      if (!confirm(`Aprovar a chave nova de ${etiqueta(id)}? Confira se a etiqueta na placa é ${etiqueta(id)}.`)) return;
      r = await enviar({ acao: "aprovar", dispositivo: id });
    } else if (tipo === "atualizar") {
      const fw = estado && estado.firmwareColetor;
      if (!fw || !confirm(`Atualizar ${etiqueta(id)} para o firmware ${fw.versao}?\n\nEle baixa pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde).`)) return;
      r = await enviar({ acao: "atualizar", dispositivo: id });
      if (r) N.avisoFlutuante("Atualização pedida: começa no próximo contato do aparelho (até ~10 s).");
    } else if (tipo === "desbloquear" || tipo === "identificar" || tipo === "reiniciar") {
      if (tipo === "reiniciar" && !confirm(`Reiniciar ${etiqueta(id)}? Nenhum ciclo se perde.`)) return;
      r = await enviar({ acao: tipo, dispositivo: id });
      if (r && tipo !== "desbloquear") N.avisoFlutuante(`Pedido enviado: vai no próximo contato do aparelho (até ~10 s).`);
    }
    if (r) { aberto = null; erro(""); ultimoHtml = ""; render(true); atualizar(); }
  }

  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("#cfg-dispositivos-corpo [data-dv]");
    if (!b || b.disabled || ocupado) return;
    ocupado = true;
    try { await acao(b.dataset.dv, b.dataset.id); } finally { ocupado = false; }
  });
  // menu "Mais": um aberto por vez, fecha ao clicar fora ou numa acao
  document.addEventListener("click", (ev) => {
    document.querySelectorAll("#cfg-dispositivos-corpo .dv-mais[open]").forEach((m) => {
      if (!m.contains(ev.target) || ev.target.closest(".dv-menu [data-dv]")) m.open = false;
    });
  }, true);
  document.addEventListener("change", (ev) => {
    if (ev.target.id === "dv-setor") { const m = $("dv-maquina"); if (m) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvu-setor") { const m = $("dvu-maquina"); if (m && ev.target.value) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvw-setor") { const m = $("dvw-maquina"); if (m && ev.target.value) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dv-fw-arquivo") { enviarFirmware(ev.target.files && ev.target.files[0]); ev.target.value = ""; }
  });

  // consulta so com o cartao visivel (a aba Sistema das Configuracoes aberta)
  function visivel() { const c = $("cfg-dispositivos"); return !!(c && c.offsetParent); }
  function vigiar() {
    if (timer) return;
    timer = setInterval(() => { if (visivel()) atualizar(); }, 10000);
  }

  window.PainelDispositivos = {
    recarregar() { atualizar(); vigiar(); },
    render() { render(); },
  };
  // o painel pode abrir direto em Configuracoes (ultima tela usada) antes de
  // este arquivo carregar: sem isto o cartao ficava em "Carregando…"
  vigiar();
  atualizar();
})();
