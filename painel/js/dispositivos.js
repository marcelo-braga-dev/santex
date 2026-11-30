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
    ].filter(Boolean).join(" · ");
    let acoes = "";
    if (podeAlterar()) {
      if (individual && (d.situacao === "novo" || d.situacao === "reserva")) acoes += botao("adotar", d.dispositivo, "Adotar", { primario: true });
      if (individual && d.situacao === "ativo") acoes += botao("trocar", d.dispositivo, "Trocar", { titulo: "Outro aparelho assume esta máquina (aparelho com defeito)" }) + botao("liberar", d.dispositivo, "Liberar", { titulo: "Tira o aparelho da máquina (vira reserva)" });
      if (individual && d.situacao !== "bloqueado") acoes += botao("identificar", d.dispositivo, d.comandoPendente === "identificar" ? "Identificando…" : "Identificar", { titulo: "Faz o LED do aparelho piscar por 30 s" }) + botao("reiniciar", d.dispositivo, "Reiniciar");
      acoes += botao("renomear", d.dispositivo, "Apelido");
      if (individual) acoes += d.situacao === "bloqueado" ? botao("desbloquear", d.dispositivo, "Desbloquear") : botao("bloquear", d.dispositivo, "Bloquear", { titulo: "Recusa os envios deste aparelho (perdido ou estranho)" });
    }
    const form = aberto && aberto.id === d.dispositivo
      ? (aberto.tipo === "adotar" ? formAdotar(d) : aberto.tipo === "trocar" ? formTrocar(d) : formRenomear(d)) : "";
    return `<div class="dv-linha${d.semSinal && d.situacao === "ativo" ? " dv-alerta" : ""}">` +
      `<div class="dv-topo"><span class="dv-etiqueta">${esc(etiqueta(d.dispositivo))}</span>${d.apelido ? `<span class="dv-apelido">${esc(d.apelido)}</span>` : ""}` +
      `<span class="dv-onde">${onde}</span><span class="dv-contato">${contato} · ${sinal(d.rssi)}</span></div>` +
      `<div class="dv-detalhes">${detalhes}<span class="dv-id">${esc(d.dispositivo)}</span></div>` +
      (acoes ? `<div class="dv-acoes">${acoes}</div>` : "") + form + `</div>`;
  }

  let ultimoHtml = "";
  function render(forcar) {
    const corpo = $("cfg-dispositivos-corpo");
    if (!corpo) return;
    if (aberto && forcar !== true) return; // formulario aberto (adotar/trocar/apelido): so a propria acao redesenha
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
      html = htmlAlertas + grupos + vazio + `<div class="st-erro" id="dv-erro" role="alert"></div><div class="cfg-nota">${nota}</div>`;
    }
    if (html === ultimoHtml && corpo.innerHTML) return;
    ultimoHtml = html;
    corpo.innerHTML = html;
  }

  function erro(texto) { const e = $("dv-erro"); if (e) e.textContent = texto || ""; }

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
  document.addEventListener("change", (ev) => {
    if (ev.target.id === "dv-setor") { const m = $("dv-maquina"); if (m) m.value = maquinaLivre(ev.target.value); }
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
})();
