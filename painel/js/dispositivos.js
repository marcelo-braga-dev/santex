/*
 * Painel 2.0 - Coletores (Configuracoes -> Maquinas -> Coletores).
 * Usa o que o index.html expoe em window.PainelNucleo.
 *
 * Dois tipos de coletor:
 *   - Coletor Coletivo   (perfil "multi"): um ESP32 com varias maquinas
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
 * 2.0.0-alfa.14: cartao "Firmware dos coletores" (mesma aba Maquinas, mesmo
 * GET /dispositivos): versao deste computador, versao de cada coletor,
 * desatualizados, ultimas atualizacoes, ondas e envio de outro .bin.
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
  const NOME_TIPO = { multi: "Coletor Coletivo", unitario: "Coletor Individual" };
  const NOME_SITUACAO = { novo: "Novos — aguardando adoção", ativo: "Em uso", reserva: "Reservas", bloqueado: "Bloqueados" };
  let estado = null; // resposta do GET /dispositivos
  let aberto = null; // {tipo: "adotar"|"trocar"|"renomear"|"rede", id}
  const FIRMWARE_TROCA_REDE = "4.0.0-alfa.7"; // 2.0.0-alfa.24: troca da rede Wi-Fi pelo painel
  const FIRMWARE_REDE_PROPRIA = "4.0.0-alfa.8"; // 2.0.0-alfa.26: abrir a rede do coletor pelo painel
  // 2.0.0-alfa.25: cadastro das redes Wi-Fi (so neste computador; sem as senhas)
  let redesWifi = null;        // [{id, ssid, temSenha, emUso}] ou null (nao carregado / sem acesso)
  let redeEditando = null;     // null | "nova" | id da rede em edicao
  let msgRedes = null;         // {texto, ok}
  async function buscarRedes() {
    if (N.modoNuvem || !(estado && estado.esteComputador)) { redesWifi = null; return; }
    try {
      const res = await fetch(N.CONTROLE_URL + "/redes-wifi", { cache: "no-store", headers: N.cabecalhosControle() });
      const d = await res.json();
      if (res.ok && d.ok) redesWifi = d.redes || [];
    } catch (e) { /* sem servidor: fica a ultima lista */ }
  }
  const redePorSsid = (ssid) => (redesWifi || []).find((r) => r.ssid === ssid);
  // select "rede salva | outra rede" dos formularios (pre: dvu, dvw, dv-rede)
  function seletorRede(pre, ssidAtual, dis, excluir) {
    const lista = (redesWifi || []).filter((r) => r.ssid !== excluir);
    const sel = lista.find((r) => r.ssid === ssidAtual) || (ssidAtual === undefined || ssidAtual === null ? lista[0] : null);
    const ops = lista.map((r) => `<option value="${esc(r.ssid)}"${sel && sel.id === r.id ? " selected" : ""}>${esc(r.ssid)}${r.temSenha ? "" : " (rede aberta)"}</option>`).join("") +
      `<option value=""${sel ? "" : " selected"}>Outra rede (digitar)…</option>`;
    return { html: `<select class="select" id="${pre}-rede-sel"${dis}>${ops}</select>`, salva: !!sel };
  }
  // 2.2.0: rede reserva - so do cadastro de redes (a senha fica no servidor); o
  // coletor so usa se a principal cair e volta sozinho quando ela voltar
  const FIRMWARE_RESERVA = "4.1.0", FIRMWARE_RESERVA_CC = "3.5.0";
  function seletorReserva(id, atual, dis, excluir) {
    const lista = (redesWifi || []).filter((r) => r.ssid !== excluir);
    if (!lista.length) return "";
    const ops = `<option value="">— sem rede reserva —</option>` + lista.map((r) =>
      `<option value="${esc(r.ssid)}"${r.ssid === atual ? " selected" : ""}>${esc(r.ssid)}${r.temSenha ? "" : " (rede aberta)"}</option>`).join("");
    return `<label class="config-field c-4" title="Usada só se a principal cair (não conecta por 1 min, ou sem acesso ao painel e à VPS por 2 min). O coletor volta sozinho para a principal quando ela voltar.">` +
      `Rede reserva <em>(só se a principal cair)</em><select class="select" id="${id}"${dis}>${ops}</select></label>`;
  }
  function ssidDoForm(pre) {
    const sel = $(`${pre}-rede-sel`);
    if (sel && sel.value) return sel.value;
    const campo = $(`${pre}-ssid`);
    return campo ? campo.value.trim() : "";
  }
  let ocupado = false;
  let timer = null;
  // "+ Novo coletor (USB)": {portas, servidores, rede, leituraPeloCabo, placa, ocupado, msg, ok}
  let usb = null;
  // "Procurar coletores pelo Wi-Fi": {coletores, conexao, servidores, rede, alvo, ocupado, msg, ok}
  let wifi = null;

  function $(id) { return document.getElementById(id); }
  const SPIN = `<span class="dv-spin" aria-hidden="true"></span>`;

  // 2.0.0-alfa.22: no painel o codigo tem 3 digitos (CI-XXX); internamente (firmware, banco,
  // registro, rede de socorro) continua com 6. Se outro coletor terminar igual, mostra os 6.
  const caudaId = (id) => (/^esp-[0-9A-F]{12}$/.test(id) ? id.slice(4) : String(id).split("-").pop()).toUpperCase();
  const prefixoId = (id) => (/^esp-[0-9A-F]{12}$/.test(id) ? "CI-" : "CC-");
  function etiqueta(id) {
    const cauda = caudaId(id), curta = cauda.slice(-3);
    const repetida = (estado.dispositivos || []).some((x) => x.dispositivo !== id && prefixoId(x.dispositivo) === prefixoId(id) && caudaId(x.dispositivo).slice(-3) === curta);
    return prefixoId(id) + (repetida ? cauda.slice(-6) : curta);
  }
  // etiqueta que vem pronta da placa ou da rede de socorro ("CI-C4C01C") -> "CI-01C"
  function etiquetaCurta(etq) { const m = /^(C[IC]-)([0-9A-F]+)$/i.exec(etq || ""); return m ? m[1].toUpperCase() + m[2].slice(-3).toUpperCase() : (etq || ""); }
  // 2.0.0-alfa.21: o coletor e chamado pelo Nome (campo "apelido" no banco); sem nome, pela etiqueta
  // a etiqueta (CI-xxxxxx) so aparece quando o coletor ainda nao tem nome; senao, so na dica do mouse e na busca
  function nomeColetor(d) { return (d && d.apelido) || (d && d.perfil === "multi" ? "Coletor Coletivo" : etiqueta(d.dispositivo)); }
  function chamar(id) { const d = (estado.dispositivos || []).find((x) => x.dispositivo === id); return d ? nomeColetor(d) : etiqueta(id); }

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

  // 2.0.0-alfa.27: "3 d 4 h", "2 h 10 min", "5 min"
  function duracaoCurta(seg) {
    const s = Math.max(0, Math.round(seg)), d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
  }

  // 2.0.0-alfa.27: Coletor Coletivo - versao mais antiga que a que veio com o app
  function coletivoDesatualizado(d) {
    const atual = estado && estado.firmwareColetivo;
    return !!(atual && d.perfil === "multi" && d.firmware && compararVersao(d.firmware, atual) < 0);
  }

  // 2.0.0-alfa.17: icone de barrinhas (4 bom, 3 ok, 2 fraco, 1 ruim) e icone "sem sinal"
  const BARRAS = { bom: 4, ok: 3, fraco: 2, ruim: 1, sem: 0 };
  const NOME_NIVEL = { bom: "sinal bom", ok: "sinal razoável", fraco: "sinal fraco", ruim: "sinal ruim", sem: "sem sinal" };
  function iconeSinal(nivel) {
    const n = BARRAS[nivel] ?? 0;
    const barras = [0, 1, 2, 3].map((i) => {
      const h = 4 + i * 3.4;
      return `<rect x="${1 + i * 4.2}" y="${15 - h}" width="3" height="${h}" rx="0.8" class="${i < n ? "on" : "off"}"/>`;
    }).join("");
    const corte = nivel === "sem" ? `<path d="M1.5 1.5l15 13" class="corte"/>` : "";
    return `<svg class="dv-barras sinal-${nivel}" width="18" height="16" viewBox="0 0 18 16" aria-hidden="true">${barras}${corte}</svg>`;
  }
  function nivelRssi(ref) { return ref >= -60 ? "bom" : ref >= -70 ? "ok" : ref >= -75 ? "fraco" : "ruim"; }
  function nivelPct(pct) { return pct >= 70 ? "bom" : pct >= 50 ? "ok" : pct >= 30 ? "fraco" : "ruim"; }
  function sinal(rssi, media, amostras, semSinal) {
    if (semSinal) return `<span class="dv-sinal sinal-sem" title="Sem sinal: o coletor não envia há mais de 30 s">${iconeSinal("sem")}</span>`;
    if (typeof rssi !== "number" || rssi >= 0) return `<span class="dv-sinal sinal-nada" title="Ainda sem medida de sinal">${iconeSinal("sem")}</span>`;
    // 2.0.0-alfa.12: com historico, a cor segue a media dos ultimos 10 min
    const usaMedia = typeof media === "number" && amostras >= 3;
    const nivel = nivelRssi(usaMedia ? media : rssi);
    const titulo = `${NOME_NIVEL[nivel]}: ${rssi} dBm agora${usaMedia ? ` · média de 10 min ${media} dBm (${amostras} leituras)` : ""}`;
    return `<span class="dv-sinal sinal-${nivel}" title="${esc(titulo)}">${iconeSinal(nivel)}</span>`;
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
      `${op.titulo ? ` title="${esc(op.titulo)}"` : ""}${op.desabilitado ? " disabled" : ""}>${texto}</button>`;
  }

  // proxima maquina livre do setor (nenhum aparelho ativo nela)
  function maquinaLivre(slug) {
    const ocupadas = new Set((estado?.dispositivos || []).filter((d) => d.situacao === "ativo" && d.setor === slug && d.maquina).map((d) => d.maquina));
    for (let m = 1; m <= 64; m++) if (!ocupadas.has(m)) return m;
    return 1;
  }

  function formAdotar(d) {
    const setores = N.setores.filter((s) => s.ativo);
    if (d.perfil === "multi") {  // 2.1.0: Coletor Coletivo = um setor inteiro
      const multi = setores.filter((s) => s.tipoColeta === "multi");
      const ops = (multi.length ? multi : setores).map((s) => `<option value="${esc(s.id)}">${esc(s.nome)}</option>`).join("");
      const emUso = (estado.dispositivos || []).filter((x) => x.perfil === "multi" && x.situacao === "ativo" && x.dispositivo !== d.dispositivo);
      return `<div class="dv-form"><div class="dv-form-titulo">Instalar ${esc(nomeColetor(d))} num setor</div>` +
        `<div class="dv-campos"><label class="config-field c-6">Setor<select class="select" id="dv-setor">${ops}</select></label>` +
        `<label class="config-field c-6"><span>Nome do coletor <em>(recomendado)</em></span><input class="input" id="dv-apelido" maxlength="40" value="${esc(d.apelido || "")}" placeholder="Ex.: Coletivo Enfestadeiras" /></label></div>` +
        `<div class="dv-form-rodape"><span class="dv-form-dica">${emUso.length ? `${esc(emUso.map(nomeColetor).join(", "))} vira reserva (o painel lê um Coletor Coletivo por vez).` : "As entradas 1 a 4 da placa são as máquinas 1 a 4 do setor."}</span>` +
        `<span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-adotar", d.dispositivo, "Instalar", { primario: true })}</span></div></div>`;
    }
    const preferido = setores.find((s) => s.tipoColeta === "unitario") || setores[0];
    const opcoes = setores.map((s) => `<option value="${esc(s.id)}"${s === preferido ? " selected" : ""}>${esc(s.nome)}</option>`).join("");
    return `<div class="dv-form"><div class="dv-form-titulo">Adotar ${esc(nomeColetor(d))} numa máquina</div>` +
      `<div class="dv-campos"><label class="config-field c-5">Setor<select class="select" id="dv-setor">${opcoes}</select></label>` +
      `<label class="config-field c-2">Máquina nº<input class="input" id="dv-maquina" type="number" min="1" max="64" step="1" value="${preferido ? maquinaLivre(preferido.id) : 1}" /></label>` +
      `<label class="config-field c-5"><span>Nome do coletor <em>(recomendado)</em></span><input class="input" id="dv-apelido" maxlength="40" value="${esc(d.apelido || "")}" placeholder="Ex.: Reta 12" /></label></div>` +
      `<div class="dv-form-rodape"><span class="dv-form-dica">A máquina sugerida é a próxima livre do setor.</span><span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-adotar", d.dispositivo, "Adotar", { primario: true })}</span></div></div>`;
  }

  function formTrocar(d) {
    const candidatos = (estado.dispositivos || []).filter((x) => x.perfil === "unitario" && (x.situacao === "novo" || x.situacao === "reserva"));
    if (!candidatos.length) {
      return `<div class="dv-form"><div class="dv-form-titulo">Trocar o aparelho de ${esc(nomeColetor(d))}</div>` +
        `<div class="dv-form-rodape"><span class="dv-form-dica">Nenhum aparelho novo ou reserva disponível. Ligue o substituto já preparado (ou prepare pela USB, que já substitui) e espere ele aparecer em “Novos”.</span>` +
        `<span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Fechar")}</span></div></div>`;
    }
    const opcoes = candidatos.map((x) => `<option value="${esc(x.dispositivo)}">${esc(nomeColetor(x))}${x.semSinal ? " (sem sinal)" : ""}</option>`).join("");
    return `<div class="dv-form"><div class="dv-form-titulo">Trocar o aparelho de ${esc(nomeColetor(d))}</div>` +
      `<div class="dv-campos"><label class="config-field c-6">Aparelho que assume a máquina<select class="select" id="dv-novo">${opcoes}</select></label></div>` +
      `<div class="dv-form-rodape"><span class="dv-form-dica">O histórico continua na mesma máquina; ${esc(nomeColetor(d))} vira reserva.</span><span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-trocar", d.dispositivo, "Trocar", { primario: true })}</span></div></div>`;
  }

  // 2.0.0-alfa.24: trocar a rede Wi-Fi do coletor (ele testa por 3 min e volta para a antiga se falhar)
  function formRede(d) {
    const atual = (d.saude || {}).rede || "";
    const s = d.saude || {};
    const podeReserva = compararVersao(d.firmware, FIRMWARE_RESERVA) >= 0;
    const reserva = podeReserva ? seletorReserva("dv-rede-reserva", s.rede_reserva || "", "") : "";
    return `<div class="dv-form"><div class="dv-form-titulo">Trocar a rede Wi-Fi de ${esc(nomeColetor(d))}${atual ? ` <small>(hoje: ${esc(s.rede_principal || atual)}${s.rede_reserva ? ` · reserva ${esc(s.rede_reserva)}` : ""})</small>` : ""}</div>` +
      camposTrocaRede(s.rede_principal || atual) + (reserva ? `<div class="dv-campos">${reserva}</div>` : "") +
      `<div class="dv-form-rodape"><span class="dv-form-dica">O coletor testa a rede nova por até 3 min e só fica nela se conseguir falar com este computador por ela. Senão, volta sozinho para a rede de hoje. Nenhum ciclo se perde.</span>` +
      `<span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-rede", d.dispositivo, "Enviar a rede nova", { primario: true })}</span></div></div>`;
  }
  // 2.2.1: so a rede reserva - a principal fica como esta (o firmware 4.1.0 recebe a
  // mesma principal e grava so a reserva, sem testar nem trocar nada)
  const principalDe = (d) => { const s = d.saude || {}; return s.rede_principal || s.rede || ""; };
  function aptoReserva(d, reserva) {
    // motivo para NAO por a reserva (ou "" se pode)
    if (d.perfil !== "unitario" || d.situacao === "bloqueado" || d.situacao === "arquivado") return "tipo";
    if (compararVersao(d.firmware, FIRMWARE_RESERVA) < 0) return "firmware";
    if (d.semSinal) return "sinal";
    const p = principalDe(d);
    if (!p) return "sinal";
    if (p === reserva) return "principal";
    if (!redePorSsid(p)) return "cadastro";
    if ((d.saude || {}).rede_reserva === reserva) return "ja";
    return "";
  }
  function formReserva(d) {
    const s = d.saude || {}, p = principalDe(d);
    const semCadastro = p && !redePorSsid(p);
    return `<div class="dv-form"><div class="dv-form-titulo">Rede reserva de ${esc(nomeColetor(d))} <small>(principal: ${esc(p || "?")}, não muda)</small></div>` +
      `<div class="dv-campos">${seletorReserva("dv-res-sel", s.rede_reserva || "", semCadastro ? " disabled" : "", p) || `<div class="cfg-nota">Cadastre as redes em Redes Wi-Fi para escolher aqui.</div>`}</div>` +
      (semCadastro ? `<div class="dv-form-dica st-erro">Cadastre antes a rede principal “${esc(p)}” (com a senha) em Redes Wi-Fi: o painel precisa dela para mudar só a reserva.</div>` : "") +
      `<div class="dv-form-rodape"><span class="dv-form-dica">A principal continua a mesma. A reserva só é usada se a principal cair, e o coletor volta sozinho quando ela voltar.</span>` +
      `<span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-reserva", d.dispositivo, "Gravar a reserva", { primario: true, desabilitado: !!semCadastro })}</span></div></div>`;
  }

  // 2.0.0-alfa.25: escolhe no cadastro de redes (ou digita outra)
  let trocaOutra = false;
  function camposTrocaRede(atual) {
    const seletor = redesWifi && redesWifi.length ? seletorRede("dv-rede", trocaOutra ? "" : undefined, "", atual) : null;
    const digitar = !seletor || !seletor.salva;
    return `<div class="dv-campos">${seletor ? `<label class="config-field c-4">Rede Wi-Fi nova${seletor.html}</label>` : ""}` +
      (digitar ? `<label class="config-field c-4">Nome da rede (SSID)<input class="input" id="dv-rede-ssid" maxlength="32" autocomplete="off" placeholder="nome da rede do repetidor" /></label>` +
        `<label class="config-field c-4">Senha da rede<input class="input" id="dv-rede-senha" type="password" maxlength="63" autocomplete="new-password" placeholder="senha do Wi-Fi" /></label>` : "") +
      `</div>` + (!redesWifi || !redesWifi.length ? `<div class="dv-form-dica dv-dica-redes">Dica: cadastre as redes no card <strong>Redes Wi-Fi dos coletores</strong> para só escolher aqui.</div>` : "");
  }

  // 2.0.0-alfa.25: coluna "Rede Wi-Fi" (a que o coletor informa: firmware 4.0.0-alfa.7 ou mais nova)
  function colunaRede(d) {
    const rede = (d.saude || {}).rede;
    if (d.perfil !== "unitario" && !rede) return `<span class="dv-rede-nd" title="A rede aparece na próxima leitura do Coletor Coletivo">—</span>`;
    if (!rede) return `<span class="dv-rede-nd" title="A rede aparece com o firmware ${FIRMWARE_TROCA_REDE} ou mais nova">—</span>`;
    const t = d.trocaRede;
    const trocando = t && (t.estado === "enviando" || t.estado === "testando") ? ` <span class="dv-rede-seta" title="Trocando para ${esc(t.ssid)}">→ ${esc(t.ssid)}</span>` : "";
    const s = d.saude || {};
    if (s.na_reserva) {  // 2.2.0: na rede reserva (a principal caiu)
      const min = Math.floor((s.reserva_s || 0) / 60);
      return `<span class="dv-rede reserva" title="Na rede reserva há ${min} min${s.reserva_motivo ? ` (${esc(s.reserva_motivo)})` : ""} · principal: ${esc(s.rede_principal || "?")} · volta sozinho quando ela voltar">⚠ ${esc(rede)} <small>reserva</small></span>${trocando}`;
    }
    const titulo = `${rede}${s.rede_reserva ? ` · reserva: ${s.rede_reserva}` : ""}${redesWifi && !redePorSsid(rede) ? " · não está no cadastro de redes Wi-Fi" : ""}`;
    return `<span class="dv-rede" title="${esc(titulo)}">${esc(rede)}${s.rede_reserva ? ` <small class="dv-rede-res">+ reserva</small>` : ""}</span>${trocando}`;
  }

  // situacao da troca de rede (na linha do coletor)
  // 2.0.0-alfa.26: rede propria do coletor ligada (aberta pelo painel ou de socorro)
  function htmlRedePropria(d) {
    const s = d.saude || {};
    if (d.perfil !== "unitario" || !s.ap || d.semSinal) return "";
    const nome = s.ap_nome || `COLETOR-${String(d.dispositivo).slice(-6).toUpperCase()}`;
    const senhaCfg = estado && estado.senhaRedePropria;
    const senha = senhaCfg === null || senhaCfg === undefined ? ""
      : ` · senha <code>${esc(senhaCfg || `coletor-${String(d.dispositivo).slice(-6).toUpperCase()}`)}</code>`;
    const ip = s.ap_ip || "";
    const pagina = ip ? ` · página <code>http://${esc(ip)}</code> (no aparelho conectado nela)` : "";
    const resta = s.ap_painel && s.ap_resta_s ? ` · fecha sozinha em ${Math.max(1, Math.ceil(s.ap_resta_s / 60))} min` : "";
    const quem = s.ap_conectados ? ` · <strong>${s.ap_conectados}</strong> conectado(s)` : "";
    const fechar = podeAlterar() && s.ap_painel ? botao("ap_fechar", d.dispositivo, d.comandoPendente === "ap_fechar" ? "Fechando…" : "Fechar") : "";
    return `<div class="dv-rede-troca dv-rede-propria"><span>📶 Rede do coletor ligada${s.ap_painel ? "" : " (de socorro)"}: <strong>${esc(nome)}</strong>${senha}${pagina}${resta}${quem}</span>${fechar}</div>`;
  }

  function htmlTrocaRede(d) {
    const t = d.trocaRede;
    if (!t) return "";
    const rede = `<strong>${esc(t.ssid)}</strong>`;
    if (t.estado === "enviando") return `<div class="dv-rede-troca">${SPIN}Enviando a rede ${rede} ao coletor (no próximo contato, até ~10 s)…</div>`;
    if (t.estado === "testando") return `<div class="dv-rede-troca">${SPIN}Testando a rede ${rede} (até 3 min). Se não funcionar, o coletor volta sozinho para a rede antiga.</div>`;
    if (t.estado === "ok") return `<div class="dv-rede-troca ok">✓ Rede trocada para ${rede}: o coletor está enviando por ela.</div>`;
    return `<div class="dv-rede-troca ruim">✗ Não trocou para ${rede}: ${esc(t.motivo || "não conseguiu")}. O coletor continua na rede antiga.</div>`;
  }

  function formRenomear(d) {
    return `<div class="dv-form"><div class="dv-form-titulo">${d.apelido ? `Mudar o nome de ${esc(d.apelido)}` : "Dar um nome ao coletor"}</div>` +
      `<div class="dv-campos"><label class="config-field c-6">Nome<input class="input" id="dv-apelido" maxlength="40" value="${esc(d.apelido || "")}" placeholder="Ex.: Reta 12" /></label></div>` +
      `<div class="dv-form-rodape"><span class="dv-form-dica">É como o coletor é chamado nas listas e nas máquinas. Use o nome escrito na caixa do coletor.</span><span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-renomear", d.dispositivo, "Salvar", { primario: true })}</span></div></div>`;
  }

  // 2.1.0: a versao sempre com a sigla do firmware (CI = Coletor Individual,
  // CC = Coletor Coletivo): so o numero confunde (4.0.0 e 3.4.0 sao de firmwares diferentes)
  const siglaFw = (perfilOuTipo) => (perfilOuTipo === "multi" || perfilOuTipo === "coletivo" ? "CC" : "CI");
  function rotFw(versao, perfilOuTipo) {
    const s = siglaFw(perfilOuTipo);
    return `<b class="dv-sigla ${s.toLowerCase()}" title="${s === "CC" ? "Coletor Coletivo" : "Coletor Individual"}">${s}</b>${esc(versao || "—")}`;
  }
  const txtFw = (versao, perfilOuTipo) => `${siglaFw(perfilOuTipo)} ${versao || "—"}`;

  // 2.0.0-alfa.13: versao do firmware de cada coletor, comparada com a deste computador
  // 2.0.0-alfa.14: compacto (coluna "Firmware" da lista); o texto completo vai no title
  function seloFirmware(d) {
    if (!d.firmware) return "";
    if (d.perfil !== "unitario") {  // 2.0.0-alfa.27: Coletor Coletivo com o mesmo selo
      const atual = estado && estado.firmwareColetivo;
      const comp = (d.saude || {}).firmware_compilado ? ` · compilado em ${esc(d.saude.firmware_compilado)}` : "";
      if (!atual || chaveVersao(d.firmware)[0] < 0) return `<span class="dv-fwv${atual ? " velho" : ""}" title="Firmware do aparelho${atual ? ` (anterior ao ${esc(atual)}: atualize em Diagnóstico do Coletor Coletivo → Atualizar firmware)` : ""}${comp}">${rotFw(d.firmware, d.perfil)}${atual ? " ⚠" : ""}</span>`;
      if (compararVersao(d.firmware, atual) === 0) return `<span class="dv-fwv em-dia" title="Em dia: firmware ${esc(atual)} do Coletor Coletivo${comp}">${rotFw(d.firmware, d.perfil)} ✓</span>`;
      if (compararVersao(d.firmware, atual) > 0) return `<span class="dv-fwv" title="Mais nova que a conhecida por este aplicativo (${esc(atual)})${comp}">${rotFw(d.firmware, d.perfil)} ↑</span>`;
      return `<span class="dv-fwv velho" title="Desatualizado: a versão atual é a ${esc(atual)} (botão Atualizar, ou aba Coletor Coletivo → Atualizar firmware)${comp}">${rotFw(d.firmware, d.perfil)} ⚠</span>`;
    }
    const fw = estado && estado.firmwareColetor;
    if (!fw) return `<span class="dv-fwv" title="Firmware do aparelho">${rotFw(d.firmware, d.perfil)}</span>`;
    if (d.firmware === fw.versao) return `<span class="dv-fwv em-dia" title="Em dia: mesma versão do firmware guardado neste computador">${rotFw(d.firmware, d.perfil)} ✓</span>`;
    if (compararVersao(d.firmware, fw.versao) > 0) return `<span class="dv-fwv" title="Mais nova que a deste computador (${esc(fw.versao)})">${rotFw(d.firmware, d.perfil)} ↑</span>`;
    return `<span class="dv-fwv velho" title="Desatualizado: o firmware deste computador é o ${esc(fw.versao)}">${rotFw(d.firmware, d.perfil)} ⚠</span>`;
  }

  // 2.0.0-alfa.14: mesma ordem de ferramentas/firmware_coletor.chave_versao
  // (alfa < beta < rc < final); texto ilegivel perde de qualquer versao
  const ETAPAS_VERSAO = { alfa: 0, alpha: 0, beta: 1, rc: 2 };
  function chaveVersao(v) {
    const m = /^(\d+)\.(\d+)\.(\d+)(?:-([a-z]+)\.?(\d+)?)?$/.exec(String(v || "").trim());
    if (!m) return [-1];
    return [+m[1], +m[2], +m[3], m[4] ? (ETAPAS_VERSAO[m[4]] ?? -1) : 9, +(m[5] || 0)];
  }
  function compararVersao(a, b) {
    const x = chaveVersao(a), y = chaveVersao(b);
    for (let i = 0; i < Math.max(x.length, y.length); i++) {
      const d = (x[i] ?? -2) - (y[i] ?? -2);
      if (d) return d > 0 ? 1 : -1;
    }
    return 0;
  }
  // mesmo criterio de ferramentas/campanha_ota (ERROS_DO_FIRMWARE / TEXTO_VOLTOU)
  function erroOta(texto) {
    const t = String(texto || "").toLowerCase();
    return !!t && !t.includes("voltou para esta versao") && ["falhou", "falha", "nao confere", "incompleto", "sem espaco", "invalido"].some((p) => t.includes(p));
  }
  // para o cartao Firmware: erro, ou a versao nova falhou e o aparelho voltou para a anterior
  function falhouOta(s) { const t = String((s || {}).ota || "").toLowerCase(); return erroOta(t) || t.includes("voltou para esta versao") || !!(s && s.ota_voltou); }
  function ondeEsta(d) {
    if (d.situacao === "ativo") return d.perfil === "unitario" ? `${nomeSetor(d.setor)} · Máquina ${d.maquina}` : `${nomeSetor(d.setor)} · várias máquinas`;
    return { novo: "novo (sem máquina)", reserva: "reserva", bloqueado: "bloqueado" }[d.situacao] || d.situacao;
  }
  // os que a atualizacao em ondas pega: mesmo criterio de campanha_ota.iniciar
  function alvosOndas() {
    const fw = estado && estado.firmwareColetor;
    return fw ? (estado.dispositivos || []).filter((d) => d.perfil === "unitario" && ["ativo", "reserva", "novo"].includes(d.situacao) && !d.semSinal && d.firmware !== fw.versao) : [];
  }

  // 2.0.0-alfa.14: lista compacta, agrupada por setor, com busca e filtros
  let filtroLista = "todos";   // todos | atencao | desatualizados | novo | ativo | reserva | bloqueado
  let buscaLista = "";
  let agruparPor = "setor";    // setor | situacao
  const gruposAbertos = {};    // <details data-grupo> abertos/fechados pelo usuario
  const expandidos = new Set(); // linhas com os detalhes abertos

  function desatualizado(d) {
    const fw = estado && estado.firmwareColetor;
    return !!(fw && d.perfil === "unitario" && d.firmware && d.firmware !== fw.versao && compararVersao(d.firmware, fw.versao) < 0);
  }
  function precisaAtencao(d) {
    return d.situacao !== "bloqueado" && ((d.semSinal && d.situacao === "ativo") || d.aguardandoAprovacao || falhouOta(d.saude) || d.situacao === "novo");
  }
  const FILTROS = [
    ["todos", "Todos", () => true],
    ["atencao", "Precisam de atenção", precisaAtencao],
    ["semsinal", "Sem sinal", (d) => d.semSinal && d.situacao !== "bloqueado"],
    ["desatualizados", "Desatualizados", desatualizado],
    ["novo", "Novos", (d) => d.situacao === "novo"],
    ["ativo", "Em uso", (d) => d.situacao === "ativo"],
    ["reserva", "Reservas", (d) => d.situacao === "reserva"],
    ["bloqueado", "Bloqueados", (d) => d.situacao === "bloqueado"],
  ];
  function casaBusca(d, q) {
    if (!q) return true;
    const alvo = [etiqueta(d.dispositivo), d.dispositivo, d.apelido, d.ip, d.firmware, nomeSetor(d.setor), d.maquina ? `maquina ${d.maquina} maq ${d.maquina} m${d.maquina}` : ""]
      .join(" ").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    return q.split(/\s+/).every((p) => alvo.includes(p));
  }
  function normalizarBusca(t) { return String(t || "").trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }

  function linha(d, ctx) {
    ctx = ctx || {};
    const s = d.saude || {};
    const individual = d.perfil === "unitario";
    let onde;
    if (d.situacao === "ativo") {
      onde = individual
        ? (ctx.semSetor ? `<strong>Máquina ${esc(String(d.maquina))}</strong>` : `${esc(nomeSetor(d.setor))} · <strong>Máquina ${esc(String(d.maquina))}</strong>`)
        : (ctx.semSetor ? "várias máquinas" : `${esc(nomeSetor(d.setor))} · várias máquinas`);
    } else onde = `<span class="dv-sem-maquina">${d.situacao === "novo" ? "sem máquina" : d.situacao === "reserva" ? "reserva" : "bloqueado"}</span>`;
    // 2.0.0-alfa.27: sem o texto "sem sinal" - o icone ja diz (pedido do usuario)
    const contato = d.semSinal ? `<span class="dv-semsinal" title="Sem sinal desde ${esc(haQuanto(d.ultimo_contato))}">${haQuanto(d.ultimo_contato)}</span>` : `<span class="dv-ok">${haQuanto(d.ultimo_contato)}</span>`;
    const detalhes = [
      `${NOME_TIPO[d.perfil] || d.perfil}`,
      d.ip ? `IP ${esc(d.ip)}` : "",
      s.rede ? `rede ${esc(s.rede)}` : "",
      d.bssid ? `AP ${esc(d.bssid)}` : "",
      typeof s.flash_uso_pct === "number" ? `memória ${s.flash_uso_pct}%` : "",
      typeof s.resets_1h === "number" && s.resets_1h ? `${s.resets_1h} reinício(s) na última hora` : "",
      typeof s.uptime_s === "number" ? `ligado há ${duracaoCurta(s.uptime_s)}` : "",
      s.reset ? `último reinício: ${esc(s.reset)}` : "",
      // 2.0.0-alfa.30 (firmware 4.0.0-alfa.10): caminho direto para a VPS
      s.nuvem_desconhecido ? "VPS: esperando o cadastro deste coletor"
        : typeof s.nuvem_ok_s === "number" ? `VPS direto: ok há ${duracaoCurta(s.nuvem_ok_s)}${s.nuvem_pendentes ? ` · ${s.nuvem_pendentes} na fila` : ""}`
        : s.nuvem_erro ? `VPS direto: ${esc(s.nuvem_erro)}` : "",
      typeof s.quedas_wifi === "number" && s.quedas_wifi ? `${s.quedas_wifi} queda(s) do Wi-Fi` : "",
      !individual && (s.radio_reiniciado || s.reconexoes_forcadas || s.recuperacoes_caminho)
        ? `autocorreções: ${s.reconexoes_forcadas || 0} reconexão(ões), ${s.radio_reiniciado || 0} reinício(s) do rádio, ${s.recuperacoes_caminho || 0} recuperação(ões) do caminho` : "",
      !individual && s.firmware_compilado ? `firmware compilado em ${esc(s.firmware_compilado)}` : "",
      s.hora_valida === false ? "relógio sem hora" : "",
      // 2.0.0-alfa.27 (firmware 4.0.0-alfa.9): servidor achado sozinho
      s.servidor && s.servidor_origem && s.servidor_origem !== "configurado"
        ? `servidor ${esc(s.servidor)} (${s.servidor_origem === "farol" ? "achado pelo aviso do painel" : s.servidor_origem === "mdns" ? "achado pelo nome na rede" : s.servidor_origem === "teste" ? "procurando o servidor" : esc(s.servidor_origem)})` : "",
      s.ota ? `última atualização: ${esc(s.ota)}` : "",
      d.aguardandoAprovacao ? "cadastrado pelo celular — confira a etiqueta na placa antes de adotar" : "",
      `<span class="dv-id">${esc(d.dispositivo)}</span>`,
    ].filter(Boolean).join(" · ");
    const fw = estado && estado.firmwareColetor;
    // acao principal a vista; o resto no menu "Mais"
    let principais = "", mais = "";
    if (podeAlterar()) {
      if (individual && (d.situacao === "novo" || d.situacao === "reserva")) principais += botao("adotar", d.dispositivo, "Adotar", { primario: true });
      // 2.1.0: Coletor Coletivo com o mesmo ciclo de vida (instalar, retirar, remover da lista)
      if (!individual && (d.situacao === "novo" || d.situacao === "reserva") && !N.modoNuvem) principais += botao("adotar", d.dispositivo, "Instalar num setor", { primario: true });
      if (!individual && d.situacao === "ativo" && !N.modoNuvem) mais += botao("liberar", d.dispositivo, "Retirar do setor (reserva)", { titulo: "O painel para de ler este Coletor Coletivo; o histórico fica" });
      if (!individual && (d.situacao === "novo" || d.situacao === "reserva") && d.semSinal && !N.modoNuvem) mais += botao("arquivar", d.dispositivo, "Remover da lista", { titulo: "Placa que saiu (defeito, substituída): some do painel; volta sozinha se der sinal de novo" });
      if (individual && d.aguardandoAprovacao && d.situacao === "ativo") principais += botao("aprovar", d.dispositivo, "Aprovar chave nova", { primario: true, titulo: "A placa foi regravada e pediu uma chave nova pelo celular" });
      if (individual && fw && desatualizado(d) && d.situacao !== "bloqueado") {
        principais += botao("atualizar", d.dispositivo, d.comandoPendente === "ota" ? "Atualizando…" : "Atualizar",
          { titulo: `Atualiza para o firmware ${fw.versao}: o aparelho baixa pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde)` });
      }
      if (individual && d.situacao !== "bloqueado") mais += botao("identificar", d.dispositivo, d.comandoPendente === "identificar" ? "Identificando…" : "Identificar (piscar o LED)", { titulo: "Faz o LED do aparelho piscar por 30 s" });
      if (individual && d.situacao === "ativo") mais += botao("trocar", d.dispositivo, "Trocar de aparelho", { titulo: "Outro aparelho assume esta máquina (aparelho com defeito)" }) + botao("liberar", d.dispositivo, "Liberar da máquina", { titulo: "Tira o aparelho da máquina (vira reserva)" });
      if (individual && d.situacao !== "bloqueado") mais += botao("reiniciar", d.dispositivo, "Reiniciar");
      if (individual && d.situacao !== "bloqueado" && estado.esteComputador) {
        const podeRede = compararVersao(d.firmware, FIRMWARE_TROCA_REDE) >= 0;
        mais += botao("rede", d.dispositivo, "Trocar a rede Wi-Fi", podeRede
          ? { titulo: "Manda outra rede e senha: o coletor testa por até 3 min e volta para a antiga se não funcionar" }
          : { titulo: `Precisa do firmware ${FIRMWARE_TROCA_REDE} ou mais nova (atualize o coletor antes)`, desabilitado: true });
        const podeRes = compararVersao(d.firmware, FIRMWARE_RESERVA) >= 0;
        mais += botao("reserva", d.dispositivo, "Rede reserva", podeRes
          ? { titulo: "Escolhe a rede reserva sem mudar a principal (usada só se a principal cair)" }
          : { titulo: `Precisa do firmware ${FIRMWARE_RESERVA} ou mais nova (atualize o coletor antes)`, desabilitado: true });
      }
      if (individual && d.situacao !== "bloqueado" && d.ip && !d.semSinal) {
        // a pagina interna pelo IP na rede da fabrica (sem precisar da rede propria)
        mais += `<a class="btn small" href="http://${esc(d.ip)}/" target="_blank" rel="noopener" data-dv="pagina" data-id="${esc(d.dispositivo)}" title="Página com o diagnóstico do coletor (sinal, reinícios, envios, memória…), pela rede da fábrica">Abrir a página do coletor ↗</a>`;
      }
      if (individual && d.situacao !== "bloqueado") {
        const podeAp = compararVersao(d.firmware, FIRMWARE_REDE_PROPRIA) >= 0;
        const s2 = d.saude || {};
        if (s2.ap && s2.ap_painel) mais += botao("ap_fechar", d.dispositivo, d.comandoPendente === "ap_fechar" ? "Fechando a rede…" : "Fechar a rede do coletor");
        else mais += botao("ap_abrir", d.dispositivo, d.comandoPendente === "ap_abrir" ? "Abrindo a rede…" : "Abrir a rede do coletor (30 min)", podeAp
          ? { titulo: "Liga a rede própria do coletor (COLETOR-xxxxxx) por 30 min para ver a página dele pelo celular ou notebook perto da máquina" }
          : { titulo: `Precisa do firmware ${FIRMWARE_REDE_PROPRIA} ou mais nova (atualize o coletor antes)`, desabilitado: true });
      }
      // 2.0.0-alfa.27: as mesmas acoes para o Coletor Coletivo (pela leitura do notebook; so neste computador)
      if (!individual && estado.esteComputador && !N.modoNuvem) {
        if (coletivoDesatualizado(d) && estado.firmwareColetivoEmbutido) {
          principais += botao("coletivo_atualizar", d.dispositivo, atualizandoColetivo ? "Atualizando…" : "Atualizar",
            { titulo: `Atualiza para o firmware ${estado.firmwareColetivo} (veio com o aplicativo): grava pelo Wi-Fi em ~30 s e reinicia. Os ciclos guardados e o Wi-Fi são mantidos.`, desabilitado: atualizandoColetivo || d.semSinal });
        }
        mais += botao("coletivo_reconectar", d.dispositivo, "Reconectar o Wi-Fi", { titulo: "O controlador sai e volta para a rede (resolve a maioria das falhas de comunicação com o repetidor)", desabilitado: d.semSinal });
        mais += botao("coletivo_reiniciar", d.dispositivo, "Reiniciar", { titulo: "Reinicia o controlador (como o botão EN; nenhum ciclo se perde)", desabilitado: d.semSinal });
        if (d.ip && !d.semSinal) {
          mais += `<a class="btn small" href="http://${esc(d.ip)}/" target="_blank" rel="noopener" data-dv="pagina" data-id="${esc(d.dispositivo)}" title="Página do controlador (situação, relógio, rede, máquinas e configuração do Wi-Fi), pela rede da fábrica">Abrir a página do coletor ↗</a>`;
        }
        mais += `<button class="btn small" type="button" data-dv="ver-coletivo" data-id="${esc(d.dispositivo)}" title="Relógio, rede, memória, eventos, ações, atualização por arquivo e a conexão (Wi-Fi ou cabo) deste Coletor Coletivo">Diagnóstico completo</button>`;
      }
      mais += botao("renomear", d.dispositivo, d.apelido ? "Mudar o nome" : "Dar um nome");
      if (individual && (d.situacao === "novo" || d.situacao === "reserva") && d.semSinal) {
        mais += botao("arquivar", d.dispositivo, "Remover da lista", { titulo: "Placa que saiu (bancada, defeito): some do painel; volta sozinha se der sinal de novo" });
      }
      if (individual) mais += d.situacao === "bloqueado" ? botao("desbloquear", d.dispositivo, "Desbloquear") : botao("bloquear", d.dispositivo, "Bloquear", { titulo: "Recusa os envios deste aparelho (perdido ou estranho)" });
    }
    const menu = mais ? `<details class="dv-mais"><summary class="btn small" title="Mais ações">Mais<svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg></summary><div class="dv-menu">${mais}</div></details>` : "";
    const aberta = expandidos.has(d.dispositivo);
    const seta = `<button class="dv-expandir${aberta ? " aberto" : ""}" type="button" data-dv="detalhes" data-id="${esc(d.dispositivo)}" title="${aberta ? "Esconder" : "Ver"} detalhes (IP, rede, memória, última atualização)" aria-expanded="${aberta}"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg></button>`;
    const form = aberto && aberto.id === d.dispositivo
      ? (aberto.tipo === "adotar" ? formAdotar(d) : aberto.tipo === "trocar" ? formTrocar(d) : aberto.tipo === "rede" ? formRede(d) : aberto.tipo === "reserva" ? formReserva(d) : formRenomear(d)) : "";
    const st = d.situacao === "bloqueado" ? "bloqueado" : d.semSinal ? "semsinal" : d.situacao === "ativo" ? "ok" : "espera";
    return `<div class="dv-linha dv-st-${st}${d.semSinal && d.situacao === "ativo" ? " dv-alerta" : ""}${aberta ? " dv-aberta" : ""}">` +
      `<div class="dv-topo">${seta}` +
      `<span class="dv-ident"><span class="dv-ponto" title="${d.semSinal ? "Sem sinal" : "Com sinal"}"></span>${d.apelido
        ? `<span class="dv-apelido" title="${esc(d.apelido)}">${esc(d.apelido)}</span>`
        : d.perfil === "multi" ? `<span class="dv-apelido">Coletor Coletivo</span>`
        : `<span class="dv-sem-nome" title="Dê um nome em Mais → Dar um nome">sem nome</span>`}` +
      `${d.aguardandoAprovacao ? `<span class="st-selo">aguardando aprovação</span>` : ""}</span>` +
      `<span class="dv-codigo" title="Código da placa (${esc(d.dispositivo)})">${esc(etiqueta(d.dispositivo))}</span>` +
      `<span class="dv-onde">${onde}</span>` +
      `<span class="dv-redecol">${colunaRede(d)}</span>` +
      `<span class="dv-fwcol">${seloFirmware(d) || `<span class="dv-fwv">—</span>`}</span>` +
      `<span class="dv-contato">${sinal(d.rssi, d.rssiMedio, d.rssiAmostras, d.semSinal)}${contato}</span>` +
      `<span class="dv-acoes">${principais}${menu}</span></div>` +
      htmlTrocaRede(d) + htmlRedePropria(d) + (aberta ? `<div class="dv-detalhes">${detalhes}</div>` : "") + form + `</div>`;
  }

  function cabecalhoGrupo(titulo, itens, extra) {
    const semSinal = itens.filter((d) => d.semSinal && d.situacao !== "bloqueado").length;
    const desat = itens.filter(desatualizado).length;
    const novos = itens.filter((d) => d.situacao === "novo").length;
    const selos = [
      semSinal ? `<span class="dv-gsel ruim">${semSinal} sem sinal</span>` : "",
      desat ? `<span class="dv-gsel aviso">${desat} desatualizado${desat === 1 ? "" : "s"}</span>` : "",
      extra || "",
      !semSinal && !desat && !novos && itens.some((d) => d.situacao === "ativo") ? `<span class="dv-gsel ok">tudo certo</span>` : "",
    ].join("");
    return `<summary class="dv-grupo-titulo"><svg class="dv-gseta" width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>` +
      `${titulo} <span>${itens.length}</span><em class="dv-gselos">${selos}</em></summary>`;
  }

  function grupos(lista, forcarAbertos) {
    const blocos = []; // {chave, titulo, itens, abertoPadrao, semSetor}
    const porMaquina = (a, b) => (a.maquina || 0) - (b.maquina || 0) || nomeColetor(a).localeCompare(nomeColetor(b), "pt-BR", { numeric: true });
    const ordemSetor = (slug) => { const i = N.setores.findIndex((x) => x.id === slug); return i < 0 ? 999 : i; };
    const novos = lista.filter((d) => d.situacao === "novo");
    if (novos.length) blocos.push({ chave: "novo", titulo: NOME_SITUACAO.novo, itens: novos, abertoPadrao: true });
    const ativos = lista.filter((d) => d.situacao === "ativo");
    if (agruparPor === "setor") {
      const setoresUsados = [...new Set(ativos.map((d) => d.setor))].sort((a, b) => ordemSetor(a) - ordemSetor(b));
      setoresUsados.forEach((slug) => {
        const itens = ativos.filter((d) => d.setor === slug).sort(porMaquina);
        blocos.push({ chave: "setor:" + slug, titulo: esc(nomeSetor(slug)), itens, semSetor: true,
          abertoPadrao: itens.length <= 12 || itens.some((d) => d.semSinal || d.aguardandoAprovacao) });
      });
    } else if (ativos.length) {
      blocos.push({ chave: "ativo", titulo: NOME_SITUACAO.ativo, itens: ativos.sort((a, b) => ordemSetor(a.setor) - ordemSetor(b.setor) || porMaquina(a, b)), abertoPadrao: true });
    }
    ["reserva", "bloqueado"].forEach((sit) => {
      const itens = lista.filter((d) => d.situacao === sit);
      if (itens.length) blocos.push({ chave: sit, titulo: NOME_SITUACAO[sit], itens, abertoPadrao: false });
    });
    return blocos.map((b) => {
      const aberto = forcarAbertos || (gruposAbertos[b.chave] ?? b.abertoPadrao);
      const rotulo = b.chave.startsWith("setor:") ? `<span class="dv-gtipo">Em uso</span>` : "";
      return `<details class="dv-grupo" data-grupo="${esc(b.chave)}"${aberto ? " open" : ""}>${cabecalhoGrupo(rotulo + b.titulo, b.itens)}` +
        `<div class="dv-grupo-cols"><span></span><span>Coletor</span><span>Código</span><span>Onde</span><span>Rede Wi-Fi</span><span>Firmware</span><span>Sinal · contato</span><span></span></div>` +
        b.itens.map((d) => linha(d, { semSetor: b.semSetor })).join("") + `</details>`;
    }).join("");
  }

  function filtrosLista(lista) {
    const rotFiltro = (FILTROS.find((x) => x[0] === filtroLista) || FILTROS[0])[1];
    return `<div class="dv-filtros" id="dv-filtros"><div class="dv-filtros-linha">` +
      `<label class="dv-busca"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/><path d="M20 20l-3.5-3.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>` +
      `<input class="input" id="dv-busca" type="search" placeholder="Buscar: nome, etiqueta, máquina, setor, IP…" value="${esc(buscaLista)}" autocomplete="off" /></label>` +
      `<label class="dv-agrupar">Agrupar<select class="select" id="dv-agrupar"><option value="setor"${agruparPor === "setor" ? " selected" : ""}>por setor</option><option value="situacao"${agruparPor === "situacao" ? " selected" : ""}>por situação</option></select></label>` +
      `<span class="dv-abrir-todos">${botao("grupos-abrir", "", "Abrir todos")}${botao("grupos-fechar", "", "Fechar todos")}</span>${atualizarAgora()}</div>` +
      (filtroLista !== "todos" || buscaLista.trim() ? `<div class="dv-chips"><span class="dv-filtro-ativo">Mostrando: <strong>${esc([filtroLista !== "todos" ? rotFiltro : "", buscaLista.trim() ? `“${buscaLista.trim()}”` : ""].filter(Boolean).join(" · "))}</strong></span>${botao("filtro-limpar", "", "Mostrar todos")}</div>` : "") + `</div>`;
  }

  function htmlLista(lista) {
    const q = normalizarBusca(buscaLista);
    const f = (FILTROS.find((x) => x[0] === filtroLista) || FILTROS[0])[2];
    const visiveis = lista.filter((d) => f(d) && casaBusca(d, q));
    if (!visiveis.length) return `<div class="dv-vazio">Nenhum coletor ${q ? `com “${esc(buscaLista.trim())}”` : "neste filtro"}.</div>`;
    return grupos(visiveis, !!q || filtroLista !== "todos");
  }

  // 2.0.0-alfa.14: o cartao e dividido em areas que se atualizam sozinhas
  // (antes, com o formulario USB/Wi-Fi aberto, NADA era redesenhado: avisos e
  // lista ficavam velhos ate fechar o formulario)
  let ultimoHtml = "";             // zerado pelas acoes: forca redesenhar tudo
  const ultimoArea = {};
  let atualizadoEm = 0;            // ultimo GET /dispositivos que deu certo
  function trocarArea(id, html, forcar) {
    const el = $(id);
    if (!el || (!forcar && ultimoArea[id] === html && el.innerHTML === html)) return;
    ultimoArea[id] = html;
    const senhas = ["dvu-senha", "dvw-senha"].map((x) => [x, $(x) ? $(x).value : ""]); // a senha nunca vai para o HTML
    el.innerHTML = html;
    senhas.forEach(([x, v]) => { if (v && $(x)) $(x).value = v; });
  }
  function htmlAvisos() {
    // 2.0.0-alfa.29: "sem sinal" vira uma linha so (as linhas vermelhas da lista e o
    // numero do resumo ja mostram quem e); os outros avisos continuam um por um
    const todos = (estado.alertas || []).filter((a) => a.tipo !== "novo");
    const sem = todos.filter((a) => a.tipo === "sem_sinal");
    const alertas = todos.filter((a) => a.tipo !== "sem_sinal");
    if (sem.length) {
      const nomes = sem.map((a) => a.dispositivo ? chamar(a.dispositivo) : "").filter(Boolean);
      const lista = nomes.slice(0, 4).join(", ") + (nomes.length > 4 ? ` e mais ${nomes.length - 4}` : "");
      alertas.unshift({ nivel: sem[0].nivel, texto: `${sem.length === 1 ? "1 coletor sem sinal" : `${sem.length} coletores sem sinal`}: ${lista}. As máquinas deles ficam sem dados até o sinal voltar.`, grupoSemSinal: true });
    }
    // 2.1.0: coletor sem sinal numa rede que este computador não alcança
    // (outra faixa de IP, ex. um roteador TP-LINK separado): diz o que fazer
    const ips = estado.ipsLocais || [];
    if (ips.length) {
      const faixa = (ip) => String(ip || "").split(".").slice(0, 3).join(".");
      const locais = new Set(ips.map(faixa));
      (estado.dispositivos || []).filter((d) => d.semSinal && d.situacao === "ativo" && /^\d+\.\d+\.\d+\.\d+$/.test(d.ip || "") && !locais.has(faixa(d.ip)))
        .forEach((d) => alertas.unshift({ nivel: "aviso", dispositivo: d.dispositivo, texto:
          `${chamar(d.dispositivo)} está em outra rede${d.saude && d.saude.rede ? ` (${d.saude.rede}` : " ("}, ${d.ip}), que este computador (${ips.join(", ")}) não alcança. ` +
          `Ligue este computador a essa rede (ou deixe as duas redes na mesma faixa de endereços) e o coletor volta sozinho; depois, troque a rede dele para a dos outros coletores. Nada se perde: os ciclos ficam guardados nele.` }));
    }
    if (!alertas.length) return "";
    const porId = Object.fromEntries((estado.dispositivos || []).map((d) => [d.dispositivo, d]));
    const aviso = (a) => {
      if (a.grupoSemSinal) return `<div class="dv-aviso dv-${esc(a.nivel)}"><span>${esc(a.texto)}</span><span class="dv-aviso-acoes">${filtroLista === "semsinal" ? "" : botao("filtro", "semsinal", "Mostrar só eles")}</span></div>`;
      const d = a.dispositivo && porId[a.dispositivo];
      const acoes = d ? `<span class="dv-aviso-acoes">${botao("ver", d.dispositivo, "Ver na lista")}` +
        (podeAlterar() && d.situacao === "ativo" && d.perfil === "unitario" && a.tipo === "sem_sinal"
          ? botao("liberar", d.dispositivo, "Liberar da máquina", { titulo: "Placa retirada de vez: ela sai da máquina (vira reserva) e o aviso some" }) : "") + `</span>` : "";
      return `<div class="dv-aviso dv-${esc(a.nivel)}"><span>${esc(a.texto)}</span>${acoes}</div>`;
    };
    return `<div class="dv-alertas">${alertas.slice(0, 3).map(aviso).join("")}` +
      (alertas.length > 3 ? `<details class="dv-alertas-mais" data-grupo="alertas"${gruposAbertos.alertas ? " open" : ""}><summary>mais ${alertas.length - 3} aviso(s)</summary>${alertas.slice(3).map(aviso).join("")}</details>` : "") + `</div>`;
  }

  function render(forcar) {
    renderResumo();
    renderRodape();
    renderFirmware();
    // 2.0.0-alfa.23: a tabela "Setores e máquinas" acompanha a lista de coletores
    if (estado && window.PainelSetores && window.PainelSetores.atualizarColetores) window.PainelSetores.atualizarColetores(estado.dispositivos || []);
    renderNovo(forcar === true || ultimoHtml === "");
    renderRedes();
    if (N.colAba && N.renderAbasCol) N.renderAbasCol(); // na VPS, Gravar e Redes Wi-Fi somem: as abas acompanham
    const corpo = $("cfg-dispositivos-corpo");
    if (!corpo) return;
    forcar = forcar === true || ultimoHtml === "";
    if (!estado) {
      const html = `<div class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</div>`;
      if (corpo.innerHTML !== html) corpo.innerHTML = html;
      ultimoHtml = "";
      return;
    }
    if (!$("dv-area-lista")) {
      corpo.innerHTML = `<div id="dv-area-barra"></div><div id="dv-area-avisos"></div>` +
        `<div id="dv-area-filtros"></div><div id="dv-area-lista"></div><div class="st-erro" id="dv-erro" role="alert"></div><div class="cfg-nota" id="dv-area-nota"></div>`;
      ["dv-area-barra", "dv-area-avisos", "dv-area-filtros", "dv-area-lista", "dv-area-nota"].forEach((k) => delete ultimoArea[k]);
      forcar = true;
    }
    ultimoHtml = "pronto";
    const lista = estado.dispositivos || [];
    // barra e avisos: sempre (nao tem campos)
    trocarArea("dv-area-barra", barraFerramentas());
    trocarArea("dv-area-avisos", htmlAvisos());
    // lista: espera um formulario em linha ou o menu "Mais" fecharem
    const listaPresa = aberto || $("dv-area-lista").querySelector(".dv-mais[open]");
    const busca = $("dv-busca");
    const digitando = busca && document.activeElement === busca;
    if (!digitando) trocarArea("dv-area-filtros", lista.length ? filtrosLista(lista) : "");
    if (forcar || !listaPresa) {
      trocarArea("dv-area-lista", lista.length ? `<div id="dv-lista">${htmlLista(lista)}</div>`
        : `<div class="cfg-nota">Nenhum coletor ainda. Um Coletor Individual aparece em “Novos” quando é ligado já gravado (aba Gravar e cadastrar); um Coletor Coletivo aparece no primeiro contato.</div>`, forcar);
    }
    trocarArea("dv-area-nota", podeAlterar()
      ? "Coletor Individual: adote numa máquina para começar a gravar — antes disso, os ciclos ficam guardados no próprio aparelho. Placa retirada de vez: “Liberar da máquina” e, sem sinal, “Remover da lista” (volta sozinha se der sinal de novo)."
      : (N.modoNuvem ? "Somente leitura: os coletores são gerenciados no computador da fábrica." : "Somente leitura: gerencie no computador do painel (ou com o PIN)."));
  }

  function erro(texto) {
    ["dv-erro", "fw-erro"].forEach((id) => { const e = $(id); if (e) e.textContent = texto || ""; }); // 2.0.0-alfa.14: os dois cartoes
  }

  // --- 2.0.0-alfa.25: cartao "Redes Wi-Fi dos coletores" -------------------------
  let ultimoHtmlRedes = "";
  function renderRedes() {
    const card = $("cfg-redes-wifi"), corpo = $("cfg-redes-wifi-corpo");
    if (!card || !corpo) return;
    card.hidden = !!N.modoNuvem;
    if (N.modoNuvem) return;
    const digitando = corpo.contains(document.activeElement) && document.activeElement.tagName === "INPUT";
    if (digitando) return; // nao apaga o que esta sendo digitado
    let html;
    if (!estado) html = `<div class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</div>`;
    else if (!estado.esteComputador || !podeAlterar()) html = `<div class="cfg-nota">As redes Wi-Fi (com as senhas) ficam só no computador da fábrica.</div>`;
    else if (redesWifi === null) html = `<div class="cfg-nota">Carregando…</div>`;
    else {
      const linhas = redesWifi.map((r) => redeEditando === r.id ? formRedeWifi(r) :
        `<div class="rw-linha"><span class="rw-nome">${esc(r.ssid)}</span>` +
        `<span class="rw-senha">${r.temSenha ? "•••••••• guardada" : "rede aberta (sem senha)"}</span>` +
        `<span class="rw-uso">${r.emUso ? `<strong>${r.emUso}</strong> coletor${r.emUso === 1 ? "" : "es"} usando` : "nenhum coletor usando"}</span>` +
        `<span class="rw-acoes">${botao("rw-reserva-todos", r.id, "Usar como reserva", { titulo: "Põe esta rede como reserva em todos os Coletores Individuais (firmware 4.1.0), sem mudar a rede principal deles" })}` +
        `${botao("rw-editar", r.id, "Editar")}${botao("rw-remover", r.id, "Remover")}</span></div>`).join("");
      const vazio = redesWifi.length ? "" : `<div class="cfg-nota">Nenhuma rede cadastrada. Cadastre a rede do repetidor (a mesma do Coletor Coletivo) para escolhê-la ao gravar ou trocar a rede de um coletor.</div>`;
      const msg = msgRedes ? `<div class="dv-msg ${msgRedes.ok ? "dv-usb-ok" : "st-erro"}"><span>${esc(msgRedes.texto)}</span><button class="dv-msg-x" type="button" data-dv="rw-limpar" title="Fechar">×</button></div>` : "";
      html = `<div class="dv-barra dv-barra-novo"><div class="dv-barra-acoes">${redeEditando === "nova" ? "" : botao("rw-nova", "", "+ Cadastrar rede", { primario: true })}</div>` +
        `<span class="dv-form-dica">A senha fica só neste computador e nunca aparece na tela: ela vai direto para o coletor.</span></div>` +
        (redeEditando === "nova" ? formRedeWifi(null) : "") + msg +
        (redesWifi.length ? `<div class="rw-tabela"><div class="rw-linha rw-cab"><span>Rede (SSID)</span><span>Senha</span><span>Em uso</span><span></span></div>${linhas}</div>` : "") + vazio;
    }
    if (html === ultimoHtmlRedes && corpo.innerHTML) return;
    ultimoHtmlRedes = html;
    corpo.innerHTML = html;
  }
  function formRedeWifi(r) {
    return `<div class="dv-form rw-form"><div class="dv-form-titulo">${r ? `Editar a rede ${esc(r.ssid)}` : "Cadastrar rede Wi-Fi"}</div>` +
      `<div class="dv-campos"><label class="config-field c-5">Nome da rede (SSID)<input class="input" id="rw-ssid" maxlength="32" autocomplete="off" value="${esc(r ? r.ssid : "")}" placeholder="Ex.: o Wi-Fi do repetidor" /></label>` +
      `<label class="config-field c-5">Senha<input class="input" id="rw-senha" type="password" maxlength="63" autocomplete="new-password" placeholder="${r && r.temSenha ? "deixe vazio para manter a guardada" : "senha do Wi-Fi (vazia = rede aberta)"}" /></label></div>` +
      `<div class="dv-form-rodape"><span class="dv-form-dica">${r && r.emUso ? `Mudar aqui não muda os coletores que já usam esta rede: para isso, use “Trocar a rede Wi-Fi” em cada um.` : "Confira a senha: um coletor com a senha errada não entra na rede (na troca pelo painel ele volta sozinho para a antiga)."}</span>` +
      `<span class="dv-form-acoes">${botao("rw-cancelar", "", "Cancelar")}${botao("rw-salvar", r ? r.id : "", "Salvar", { primario: true })}</span></div></div>`;
  }
  async function acaoRedes(tipo, id) {
    if (tipo === "rw-nova") { redeEditando = "nova"; msgRedes = null; ultimoHtmlRedes = ""; renderRedes(); const c = $("rw-ssid"); if (c) c.focus(); return; }
    if (tipo === "rw-editar") { redeEditando = id; msgRedes = null; ultimoHtmlRedes = ""; renderRedes(); return; }
    if (tipo === "rw-cancelar") { redeEditando = null; ultimoHtmlRedes = ""; document.activeElement && document.activeElement.blur(); renderRedes(); return; }
    if (tipo === "rw-limpar") { msgRedes = null; ultimoHtmlRedes = ""; renderRedes(); return; }
    if (tipo === "rw-reserva-todos") {  // 2.2.1: a mesma reserva em todos, sem mudar a principal
      const r = (redesWifi || []).find((x) => x.id === id);
      if (!r) return;
      const todos = (estado.dispositivos || []).filter((d) => d.perfil === "unitario" && !["bloqueado", "arquivado"].includes(d.situacao));
      const motivos = {};
      todos.forEach((d) => { const m = aptoReserva(d, r.ssid); motivos[m] = (motivos[m] || []).concat(d); });
      const aptos = motivos[""] || [];
      const fora = [["firmware", "com firmware anterior ao 4.1.0 (atualize antes)"], ["sinal", "sem sinal agora"],
        ["principal", `que já têm ${r.ssid} como principal`], ["cadastro", "com a rede principal fora do cadastro de redes"],
        ["ja", "que já têm esta reserva"]].filter(([k]) => motivos[k]).map(([k, t]) => `${motivos[k].length} ${t}: ${motivos[k].map(nomeColetor).join(", ")}`);
      if (!aptos.length) { await Dialogo.aviso(`Nenhum coletor para receber a reserva ${r.ssid}.\n\n${fora.join("\n")}`, { titulo: "Rede reserva" }); return; }
      if (!await Dialogo.confirmar(`Usar ${r.ssid} como rede reserva em ${aptos.length} coletor(es)?\n\n${aptos.map(nomeColetor).join(", ")}\n\n` +
        `A rede principal de cada um continua a mesma. ${r.ssid} só é usada se a principal cair, e o coletor volta sozinho quando ela voltar.` +
        (fora.length ? `\n\nFicam de fora:\n${fora.join("\n")}` : ""), { ok: "Usar como reserva", titulo: "Rede reserva" })) return;
      let ok = 0;
      const falhas = [];
      for (const d of aptos) {
        try {
          const res = await N.postControle("/dispositivos", { acao: "rede", dispositivo: d.dispositivo, ssid: principalDe(d), senha: "", reserva: r.ssid });
          const dados = await res.json().catch(() => ({}));
          if (res.ok && dados.ok) ok++; else falhas.push(`${nomeColetor(d)}: ${dados.erro || "recusado"}`);
        } catch (e) { falhas.push(`${nomeColetor(d)}: servidor indisponível`); }
      }
      msgRedes = { texto: `Reserva ${r.ssid} enviada a ${ok} coletor(es): cada um grava no próximo envio (alguns segundos).` +
        (falhas.length ? ` Falharam: ${falhas.join("; ")}.` : ""), ok: !falhas.length };
      ultimoHtmlRedes = ""; renderRedes(); await atualizar(); return;
    }
    let corpo;
    if (tipo === "rw-salvar") {
      const ssid = ($("rw-ssid").value || "").trim(), senha = $("rw-senha").value || "";
      if (!ssid) { msgRedes = { texto: "Informe o nome da rede.", ok: false }; ultimoHtmlRedes = ""; document.activeElement.blur(); renderRedes(); return; }
      if (senha && senha.length < 8) { msgRedes = { texto: "A senha do Wi-Fi tem de 8 a 63 caracteres.", ok: false }; document.activeElement.blur(); ultimoHtmlRedes = ""; renderRedes(); return; }
      corpo = { acao: "salvar", id: id || undefined, ssid, senha };
    } else if (tipo === "rw-remover") {
      const r = (redesWifi || []).find((x) => x.id === id);
      if (!r || !await Dialogo.confirmar(`Remover a rede “${r.ssid}” do cadastro?${r.emUso ? `\n\n${r.emUso} coletor(es) estão usando esta rede: eles continuam nela (só sai da lista de escolha).` : ""}`)) return;
      corpo = { acao: "remover", id };
    } else return;
    let res, dados;
    try {
      res = await N.postControle("/redes-wifi", corpo);
      dados = await res.json().catch(() => ({}));
    } catch (e) { dados = { erro: "Servidor indisponível." }; }
    if (res && res.ok && dados.ok) {
      redesWifi = dados.redes || [];
      redeEditando = null;
      msgRedes = { texto: tipo === "rw-remover" ? "Rede removida do cadastro." : "Rede salva.", ok: true };
    } else msgRedes = { texto: dados.erro || "Não foi possível salvar.", ok: false };
    if (document.activeElement) document.activeElement.blur();
    ultimoHtmlRedes = ""; renderRedes(); render(true);
  }

  // --- 2.0.0-alfa.23: cartao "Gravar e cadastrar coletores" (separado da lista) ---
  function barraNovo() {
    return `<div class="dv-barra dv-barra-novo"><div class="dv-barra-acoes">` +
      botao("usb-abrir", "", usb ? "Fechar a gravação pela USB" : "+ Gravar coletor pela USB", { primario: !usb, titulo: "Placa nova, troca ou manutenção: ligue na USB deste computador — o painel grava o firmware, a rede e a chave e já adota na máquina" }) +
      botao("wifi-abrir", "", wifi ? "Fechar a busca pelo Wi-Fi" : "Cadastrar pelo Wi-Fi (sem USB)", { titulo: "Cadastrar uma placa já gravada e ligada na fonte, pela rede de socorro COLETOR-xxxxxx" }) +
      `</div><span class="dv-form-dica">${usb || wifi ? "" : "Placa nova ou trocada: grave pela USB. Placa já gravada, ligada só na fonte: cadastre pelo Wi-Fi."}</span></div>`;
  }
  function renderNovo(forcar) {
    const card = $("cfg-coletor-novo"), corpo = $("cfg-coletor-novo-corpo");
    if (!card || !corpo) return;
    card.hidden = !!N.modoNuvem; // a placa vai na USB do computador da fabrica
    if (N.modoNuvem) return;
    if (!estado) {
      const html = `<div class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</div>`;
      if (corpo.innerHTML !== html) corpo.innerHTML = html;
      return;
    }
    if (!podeAlterar() || !estado.esteComputador) {
      const html = `<div class="cfg-nota">${!podeAlterar() ? "Somente leitura: grave e cadastre coletores no computador do painel (ou com o PIN)."
        : "Gravar e cadastrar coletores só no computador da fábrica: a placa é ligada na USB dele."}</div>`;
      if (corpo.innerHTML !== html) { corpo.innerHTML = html; delete ultimoArea["dvn-barra"]; delete ultimoArea["dv-area-form"]; }
      return;
    }
    if (!$("dvn-barra")) {
      corpo.innerHTML = `<div id="dvn-barra"></div><div id="dv-area-form"></div>`;
      delete ultimoArea["dvn-barra"]; delete ultimoArea["dv-area-form"];
      forcar = true;
    }
    trocarArea("dvn-barra", barraNovo());
    // formulario USB/Wi-Fi: so pelas proprias acoes (nao apaga o que esta sendo digitado)
    const form = usb ? formUsb() : wifi ? formWifi() : "";
    if (forcar || !form || !$("dv-area-form").innerHTML) trocarArea("dv-area-form", form, forcar);
  }

  // --- barra: novo coletor pela USB e firmware pelo Wi-Fi ---------------------
  // 2.0.0-alfa.29: o diagnostico do Coletor Coletivo e o firmware viraram abas
  // da pagina Coletores; "Atualizar agora" fica na linha da busca
  function atualizarAgora() {
    return `<span class="dv-atualizar"><span class="dv-atualizado" title="A lista se atualiza sozinha a cada 10 s">${atualizando ? `${SPIN}atualizando…` : atualizadoEm ? `atualizado às ${new Date(atualizadoEm).toLocaleTimeString("pt-BR")}` : ""}</span>` +
      `<button class="btn small" type="button" data-dv="recarregar"${atualizando ? " disabled" : ""} title="Buscar agora a situação dos coletores">Atualizar agora</button></span>`;
  }
  function barraFerramentas() {
    return (estado.dispositivos || []).length ? "" : `<div class="dv-barra"><div class="dv-barra-acoes"></div><div class="dv-fw">${atualizarAgora()}</div></div>`;
  }

  // --- 2.0.0-alfa.29: resumo da fabrica no topo da pagina Coletores ----------
  // Os numeros sao tambem o filtro da lista (a antiga fileira de filtros saiu).
  function contagens(lista) {
    const vivos = lista.filter((d) => d.situacao !== "bloqueado");
    return {
      total: lista.length,
      comSinal: lista.filter((d) => d.situacao === "ativo" && !d.semSinal).length,
      semSinal: vivos.filter((d) => d.semSinal).length,
      desat: vivos.filter((d) => desatualizado(d) || coletivoDesatualizado(d)).length,
      novos: lista.filter((d) => d.situacao === "novo").length,
      reserva: lista.filter((d) => d.situacao === "reserva").length,
      bloqueado: lista.filter((d) => d.situacao === "bloqueado").length,
      atencao: lista.filter(precisaAtencao).length,
    };
  }
  // --- 2.0.0-alfa.29: rodape no setor de Coletores Individuais ----------------
  function doSetor(slug) { return ((estado && estado.dispositivos) || []).filter((d) => d.situacao === "ativo" && d.perfil === "unitario" && d.setor === slug); }
  function semSinalNoSetor(slug) {
    return doSetor(slug).filter((d) => d.semSinal).sort((a, b) => (a.maquina || 0) - (b.maquina || 0))
      .map((d) => ({ dispositivo: d.dispositivo, nome: nomeColetor(d), maquina: d.maquina }));
  }
  function verSetor(slug) {
    filtroLista = "todos"; buscaLista = nomeSetor(slug); ultimoHtml = "";
    if (N.abrirColetores) N.abrirColetores("lista");
    render(true);
  }
  function renderRodape() {
    const bt = $("coleta-setor"), txt = $("coleta-setor-txt");
    if (!bt || !txt) return;
    const setor = N.setorAtual || {};
    if (setor.tipoColeta !== "unitario") return;
    const itens = doSetor(setor.id), sem = itens.filter((d) => d.semSinal);
    let texto, classe, dica;
    if (!estado) { texto = N.servidorOnline ? "Coletores…" : "Coletores"; classe = ""; dica = "Situação dos coletores deste setor"; }
    else if (!itens.length) { texto = "Nenhum coletor"; classe = ""; dica = "Nenhum coletor adotado neste setor — clique para gravar ou adotar"; }
    else {
      texto = sem.length ? `${sem.length} sem sinal · ${itens.length - sem.length} de ${itens.length}` : `${itens.length} de ${itens.length} coletores`;
      classe = sem.length ? "erro" : "ok";
      dica = sem.length ? `Sem sinal: ${sem.map((d) => `${nomeColetor(d)} (máquina ${d.maquina})`).join(", ")}` : "Todos os coletores deste setor com sinal";
    }
    if (txt.textContent !== texto) txt.textContent = texto;
    bt.className = "coleta-setor" + (classe ? " " + classe : "");
    bt.title = dica + " — clique para ver";
  }
  document.addEventListener("click", (ev) => {
    if (!ev.target.closest("#coleta-setor")) return;
    const setor = N.setorAtual || {};
    if (doSetor(setor.id).length) verSetor(setor.id); else if (N.abrirColetores) N.abrirColetores(estado && estado.esteComputador ? "gravar" : "lista");
  });

  function renderResumo() {
    const alvo = $("col-resumo");
    const lista = (estado && estado.dispositivos) || [];
    const c = contagens(lista);
    if (alvo) {
      if (!estado) { const h = `<span class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</span>`; if (alvo.innerHTML !== h) alvo.innerHTML = h; }
      else {
        const kpi = (filtro, n, rot, tipo, dica) => `<button type="button" class="col-kpi ${n ? tipo : "zero"}${filtroLista === filtro && !buscaLista.trim() ? " ativo" : ""}" data-dv="filtro" data-id="${filtro}" title="${esc(dica)}"><strong>${n}</strong><span>${rot}</span></button>`;
        const kpis = [
          kpi("todos", c.total, c.total === 1 ? "coletor" : "coletores", "", "Mostrar todos"),
          kpi("ativo", c.comSinal, "com sinal", "ok", "Em uso e falando com o painel"),
          kpi("semsinal", c.semSinal, "sem sinal", "erro", "Sem contato há mais de alguns minutos: a máquina fica sem dados"),
          kpi("desatualizados", c.desat, c.desat === 1 ? "desatualizado" : "desatualizados", "aviso", "Firmware mais antigo que o deste computador"),
          c.novos ? kpi("novo", c.novos, c.novos === 1 ? "novo" : "novos", "aviso", "Ligados e esperando adoção numa máquina") : "",
          c.reserva ? kpi("reserva", c.reserva, c.reserva === 1 ? "reserva" : "reservas", "", "Fora das máquinas") : "",
          c.bloqueado ? kpi("bloqueado", c.bloqueado, c.bloqueado === 1 ? "bloqueado" : "bloqueados", "", "Recusados pelo painel") : "",
        ].join("");
        // saude por setor: quantos coletores em uso estao com sinal
        const ordem = (slug) => { const k = N.setores.findIndex((x) => x.id === slug); return k < 0 ? 999 : k; };
        const setores = [...new Set(lista.filter((d) => d.situacao === "ativo" && d.setor).map((d) => d.setor))].sort((a, b) => ordem(a) - ordem(b));
        const chips = setores.map((slug) => {
          const doSetor = lista.filter((d) => d.situacao === "ativo" && d.setor === slug);
          const ok = doSetor.filter((d) => !d.semSinal).length;
          const soColetivo = doSetor.every((d) => d.perfil === "multi");
          const valor = soColetivo ? (ok ? "com sinal" : "sem sinal") : `${ok} de ${doSetor.length}`;
          return `<button type="button" class="col-setor${ok < doSetor.length ? " erro" : ""}" data-dv="ver-setor" data-id="${esc(slug)}" title="${soColetivo ? "Coletor Coletivo" : "Coletores com sinal"} — ver só este setor">` +
            `<i></i>${esc(nomeSetor(slug))} <b>${valor}</b></button>`;
        }).join("");
        const h = kpis + (chips ? `<div class="col-setores">${chips}</div>` : "");
        if (alvo.innerHTML !== h) alvo.innerHTML = h;
      }
    }
    // contadores nas abas e no menu
    const marca = (id, txt, tipo) => { const e = $(id); if (e) { e.textContent = txt || ""; e.className = "col-aba-n" + (tipo ? " " + tipo : ""); } };
    marca("col-n-lista", c.atencao ? String(c.atencao) : "", "erro");
    const multi = lista.filter((d) => d.perfil === "multi" && d.situacao !== "bloqueado");
    marca("col-n-coletivo", multi.some((d) => d.semSinal) ? "sem sinal" : multi.some(coletivoDesatualizado) ? "↑" : "", multi.some((d) => d.semSinal) ? "erro" : "aviso");
    marca("col-n-firmware", c.desat ? String(c.desat) : "", "aviso");
    renderColetivoSel(multi);
    const badge = $("col-badge-item");
    if (badge) { badge.hidden = !c.semSinal; badge.textContent = c.semSinal ? String(c.semSinal) : ""; badge.title = c.semSinal ? `${c.semSinal} sem sinal` : ""; }
    const sub = $("col-menu-sub");
    if (sub && estado) sub.textContent = c.semSinal ? `${c.semSinal} sem sinal · ${c.total} no total` : c.total ? `${c.total} coletores · todos com sinal` : "Situação, firmware e cadastro de todos os coletores";
    // aba Coletor Coletivo: so no computador da fabrica e com um Coletor Coletivo registrado
    const sec = $("col-coletivo");
    if (sec && estado) { const sem = N.modoNuvem || !multi.length; if (sec.hidden !== sem) { sec.hidden = sem; if (N.renderAbasCol) N.renderAbasCol(); } }
  }

  // --- 2.0.0-alfa.14: cartao "Firmware dos coletores" --------------------------
  const detalhesFw = {}; // <details data-fw> abertos/fechados pelo usuario (sobrevivem ao redesenho)
  function abertoFw(chave, padrao) { return (detalhesFw[chave] ?? padrao) ? " open" : ""; }
  function kb(bytes) { return typeof bytes === "number" ? `${Math.round(bytes / 1024)} KB` : ""; }
  function dataCurta(iso) {
    const t = Date.parse(iso || "");
    return Number.isFinite(t) ? new Date(t).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  }

  // 2.0.0-alfa.14: resumo numa faixa; listas recolhidas (abrem no clique)
  function linhasVersoes(lista, fw) {
    const grupos = new Map();
    lista.forEach((d) => { const v = d.firmware || ""; if (!grupos.has(v)) grupos.set(v, []); grupos.get(v).push(d); });
    const total = lista.length || 1;
    return [...grupos.entries()].sort((a, b) => compararVersao(b[0], a[0])).map(([v, ds]) => {
      let cls = "", rot = "";
      if (fw && v === fw.versao) { cls = "atual"; rot = "a deste computador"; }
      else if (!v) rot = "ainda não informou";
      else if (fw && compararVersao(v, fw.versao) < 0) { cls = "velha"; rot = "desatualizada"; }
      else if (fw) rot = "mais nova";
      const quem = ds.sort((a, b) => nomeColetor(a).localeCompare(nomeColetor(b), "pt-BR", { numeric: true })).map((d) =>
        `<span class="${d.semSinal ? "fw-mudo" : ""}" title="${esc(ondeEsta(d))}${d.semSinal ? " · sem sinal" : ""}">${esc(nomeColetor(d))}</span>`).join("");
      return `<div class="fw-versao ${cls}"><span class="fw-versao-nome">${v ? rotFw(v, ds[0] && ds[0].perfil) : "—"}${rot ? `<small>${rot}</small>` : ""}</span>` +
        `<span class="fw-versao-barra"><i style="width:${Math.max(3, Math.round((ds.length / total) * 100))}%"></i></span><span class="fw-versao-qtd">${ds.length}</span>` +
        `<div class="fw-versao-quem">${quem}</div></div>`;
    }).join("");
  }

  function htmlFirmware() {
    const fw = estado.firmwareColetor, emb = estado.firmwareEmbutido;
    const todos = estado.dispositivos || [];
    const ind = todos.filter((d) => d.perfil === "unitario" && d.situacao !== "bloqueado");
    const coletivos = todos.filter((d) => d.perfil === "multi");
    const emDia = fw ? ind.filter((d) => d.firmware === fw.versao) : [];
    const desat = ind.filter(desatualizado);
    const falhas = ind.filter((d) => falhouOta(d.saude));
    const semSinal = ind.filter((d) => d.semSinal);
    const alvos = alvosOndas();
    const editar = podeAlterar();
    const pct = ind.length ? Math.round((emDia.length / ind.length) * 100) : 0;

    // 1) faixa de resumo: versao | andamento | acoes
    let versao;
    if (fw) {
      const detalhe = [fw.origem === "embutido" ? "veio com o aplicativo" : "enviado pelo painel", dataCurta(fw.enviadoEm) ? "desde " + dataCurta(fw.enviadoEm) : "",
        kb(fw.tamanho), fw.sha256 ? "SHA-256 " + fw.sha256 : ""].filter(Boolean).join(" · ");
      const novaNoApp = emb && emb.versao !== fw.versao && compararVersao(emb.versao, fw.versao) > 0;
      versao = `<div class="fw-r-versao" title="${esc(detalhe)}"><span class="fw-r-rot">Neste computador</span><strong>${esc(txtFw(fw.versao, "unitario"))}</strong>` +
        `<span class="fw-r-sub">${fw.origem === "embutido" ? "veio com o aplicativo" : "enviado pelo painel"} · ${fw.usb ? "USB e Wi-Fi" : `<span class="dv-semsinal">só Wi-Fi</span>`}` +
        `${novaNoApp ? ` · <span class="fw-r-nova">o aplicativo traz a ${esc(emb.versao)}</span>` : ""}</span></div>`;
    } else {
      versao = `<div class="fw-r-versao"><span class="fw-r-rot">Neste computador</span><strong class="fw-r-nenhum">${N.modoNuvem ? "no computador da fábrica" : "nenhum firmware"}</strong>` +
        `<span class="fw-r-sub">${N.modoNuvem ? "o firmware fica no computador da fábrica" : "vem com o aplicativo (ou envie um .bin)"}</span></div>`;
    }
    const pilula = (n, txt, cls) => n ? `<span class="dv-gsel ${cls}">${n} ${txt}</span>` : "";
    const situacao = !ind.length ? `<span class="fw-r-sub">Nenhum Coletor Individual ainda.</span>`
      : `<div class="fw-r-andamento"><div class="fw-r-linha"><span><strong>${emDia.length} de ${ind.length}</strong> em dia</span>` +
        `<span class="fw-r-pilulas">${pilula(desat.length, desat.length === 1 ? "desatualizado" : "desatualizados", "aviso")}${pilula(falhas.length, falhas.length === 1 ? "com falha" : "com falha", "ruim")}` +
        `${pilula(semSinal.length, "sem sinal", "ruim")}${!desat.length && !falhas.length && fw ? `<span class="dv-gsel ok">todos em dia</span>` : ""}</span></div>` +
        (fw ? `<div class="dv-cp-barra fw-r-barra"><i style="width:${pct}%"></i></div>` : "") + `</div>`;
    const acoes = editar ? `<div class="fw-r-acoes">` +
      (alvos.length && !campanhaAtiva() ? botao("campanha-iniciar", "", `Atualizar ${alvos.length} em ondas`, { primario: true, titulo: "Primeiro 2 coletores; se voltarem bem em 10 min, ondas de 10. Para sozinha se algum falhar. Os sem sinal ficam de fora." }) : "") +
      `<label class="btn small" title="Só se precisar de uma versão diferente da que veio com o aplicativo (Arduino IDE: Sketch → Exportar binário compilado)">Enviar .bin<input type="file" id="dv-fw-arquivo" accept=".bin" hidden /></label></div>` : "";
    const resumo = `<div class="fw-tipo"><div class="fw-tipo-cab"><strong>Coletor Individual</strong><span>1 máquina por placa · ${ind.length} coletor(es)</span></div>` +
      `<div class="fw-resumo">${versao}${situacao}${acoes}</div></div>`;

    // 2) desatualizados e falhas (recolhido)
    const atencao = [...new Set([...falhas, ...desat])];
    const itemPend = (d) => {
      const s = d.saude || {};
      const pendente = d.comandoPendente === "ota";
      const btn = editar && fw && desatualizado(d) && !d.semSinal && !pendente ? botao("atualizar", d.dispositivo, "Atualizar", { titulo: `Baixa a ${fw.versao} pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde)` }) : "";
      return `<div class="fw-item"><strong class="dv-apelido">${esc(nomeColetor(d))}</strong><span class="dv-onde">${esc(ondeEsta(d))}</span>` +
        `<span class="fw-seta">${rotFw(d.firmware, d.perfil)}${fw && desatualizado(d) ? ` → <strong>${esc(txtFw(fw.versao, "unitario"))}</strong>` : ""}</span>` +
        (d.semSinal ? `<span class="dv-semsinal">sem sinal</span>` : pendente ? `<span class="dv-cp-etapa aviso">atualizando…</span>` : "") +
        (btn ? `<span class="dv-acoes">${btn}</span>` : "") +
        (falhouOta(s) && s.ota ? `<span class="fw-ota-texto erro">última tentativa: ${esc(s.ota)}</span>` : "") + `</div>`;
    };
    const listaAtencao = atencao.length
      ? `<details class="fw-dobra" data-fw="atencao"${abertoFw("atencao", false)}><summary>Desatualizados e falhas <span>${atencao.length}</span></summary>` +
        atencao.sort((a, b) => falhouOta(b.saude) - falhouOta(a.saude) || compararVersao(a.firmware, b.firmware)).map(itemPend).join("") + `</details>` : "";

    // 3) versoes em uso (recolhido; o resumo ja aparece no titulo)
    const contagem = new Map();
    ind.forEach((d) => contagem.set(d.firmware || "—", (contagem.get(d.firmware || "—") || 0) + 1));
    const resumoVersoes = [...contagem.entries()].sort((a, b) => compararVersao(b[0], a[0]))
      .map(([v, n]) => `<em class="${fw && v === fw.versao ? "ok" : fw && v !== "—" && compararVersao(v, fw.versao) < 0 ? "velha" : ""}">${esc(v === "—" ? v : txtFw(v, "unitario"))} · ${n}</em>`).join("");
    // 2.1.0: o Coletor Coletivo com o mesmo bloco (versao | andamento | acoes)
    const fwc = estado.firmwareColetivoInfo;
    const colUso = coletivos.filter((d) => d.situacao !== "arquivado");
    const colEmDia = colUso.filter((d) => !coletivoDesatualizado(d));
    const colDesat = colUso.filter((d) => coletivoDesatualizado(d));
    const colPct = colUso.length ? Math.round((colEmDia.length / colUso.length) * 100) : 0;
    const versaoCol = fwc
      ? `<div class="fw-r-versao"><span class="fw-r-rot">Neste computador</span><strong>${esc(txtFw(fwc.versao, "coletivo"))}</strong>` +
        `<span class="fw-r-sub">veio com o aplicativo · ${fwc.usb ? "USB e Wi-Fi" : `<span class="dv-semsinal">só Wi-Fi</span>`}</span></div>`
      : `<div class="fw-r-versao"><span class="fw-r-rot">Versão atual</span><strong>${esc(estado.firmwareColetivo ? txtFw(estado.firmwareColetivo, "coletivo") : "—")}</strong>` +
        `<span class="fw-r-sub">${N.modoNuvem ? "o firmware fica no computador da fábrica" : "este aplicativo não trouxe o firmware"}</span></div>`;
    const situacaoCol = !colUso.length ? `<span class="fw-r-sub">Nenhum Coletor Coletivo ainda.</span>`
      : `<div class="fw-r-andamento"><div class="fw-r-linha"><span><strong>${colEmDia.length} de ${colUso.length}</strong> em dia</span>` +
        `<span class="fw-r-pilulas">${pilula(colDesat.length, colDesat.length === 1 ? "desatualizado" : "desatualizados", "aviso")}` +
        `${!colDesat.length ? `<span class="dv-gsel ok">todos em dia</span>` : ""}</span></div>` +
        `<div class="dv-cp-barra fw-r-barra"><i style="width:${colPct}%"></i></div></div>`;
    const lendo = colDesat.find((d) => d.situacao === "ativo");
    const acoesCol = editar && estado.esteComputador ? `<div class="fw-r-acoes">` +
      (lendo && estado.firmwareColetivoEmbutido ? botao("coletivo_atualizar", lendo.dispositivo, atualizandoColetivo ? "Atualizando…" : `Atualizar ${nomeColetor(lendo)}`,
        { primario: true, desabilitado: atualizandoColetivo || lendo.semSinal, titulo: `Grava o ${estado.firmwareColetivo} pelo Wi-Fi em ~30 s e reinicia. Os ciclos guardados e o Wi-Fi são mantidos.` }) : "") +
      `<label class="btn small" title="Grava outro .bin no Coletor Coletivo em uso, pelo Wi-Fi (coletor_coletivo.ino.bin, não o .merged.bin)">Enviar .bin<input type="file" id="dv-fwc-arquivo" accept=".bin" hidden /></label></div>` : "";
    const coletivo = `<div class="fw-tipo"><div class="fw-tipo-cab"><strong>Coletor Coletivo</strong><span>até 4 máquinas por placa · ${colUso.length} coletor(es)</span></div>` +
      `<div class="fw-resumo">${versaoCol}${situacaoCol}${acoesCol}</div>` +
      (colUso.length ? `<div class="fw-coletivo">${colUso.map((d) => `<strong>${esc(nomeColetor(d))}</strong> ${seloFirmware(d) || "—"} <span class="dv-onde">${esc(d.situacao === "ativo" ? nomeSetor(d.setor) : d.situacao)}</span>`).join(" · ")}</div>` : "") + `</div>`;
    const versoes = ind.length || coletivos.length
      ? `<details class="fw-dobra" data-fw="versoes"${abertoFw("versoes", false)}><summary>Versões em uso <span class="fw-dobra-resumo">${resumoVersoes}</span></summary>${linhasVersoes(ind, fw)}</details>` : "";

    const ajuda = `<details class="fw-dobra fw-ajuda" data-fw="ajuda"${abertoFw("ajuda", false)}><summary>Como atualizar</summary><ul>
      <li><strong>Placa na mão</strong> (nova, troca, manutenção): Gravar e cadastrar → “+ Gravar coletor pela USB”. Escolha <strong>Coletor Individual</strong> ou <strong>Coletor Coletivo</strong>: o painel grava o firmware, a rede e a hora e instala. Placa de fábrica é apagada; a mesma placa e o mesmo tipo mantêm os ciclos; trocar o tipo apaga a placa (com confirmação).</li>
      <li><strong>Coletor Coletivo danificado</strong>: grave uma placa nova pela USB escolhendo Coletor Coletivo e o setor dele. A antiga vira reserva; o histórico fica.</li>
      <li><strong>Instalados</strong>: Individuais em “Atualizar em ondas” — 2 de teste e, se voltarem bem por 10 min, de 10 em 10; para sozinha se algum falhar. Coletivo: “Atualizar”, pelo Wi-Fi.</li>
      <li><strong>Segurança</strong>: o coletor confere o SHA-256; se a versão nova não falar com o servidor, volta sozinho para a anterior; com a máquina ligada, espera ela parar. Nenhum ciclo se perde.</li>
      <li><strong>Versão nova</strong> vem com o aplicativo novo (instalada ao abrir). Só envie um .bin para usar outra versão.</li>
    </ul></details>`;

    // 2.0.0-alfa.27: o Coletor Coletivo a vista (versao, selo e Atualizar), como os individuais
    return resumo + coletivo + `<div class="st-erro" id="fw-erro" role="alert"></div>` + blocoCampanha() + listaAtencao + versoes + ajuda;
  }

  let ultimoHtmlFw = "";
  function renderFirmware() {
    const corpo = $("cfg-firmware-corpo");
    if (!corpo) return;
    const html = !estado
      ? `<div class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</div>`
      : htmlFirmware();
    if (html === ultimoHtmlFw && corpo.innerHTML) return;
    ultimoHtmlFw = html;
    corpo.innerHTML = html;
  }

  // --- 2.0.0-alfa.10: atualizacao em ondas ------------------------------------
  const ETAPA = {
    espera: ["na fila", "neutro"], pedido: ["atualizando", "aviso"], adiada: ["esperando a máquina parar", "aviso"],
    confirmando: ["conferindo (10 min)", "aviso"], ok: ["ok", "ok"], falhou: ["falhou", "erro"], pulado: ["pulado", "neutro"],
  };
  function campanhaAtiva() { const c = estado && estado.campanha; return !!(c && (c.estado === "andando" || c.estado === "parada")); }
  function blocoCampanha() {
    const c = estado && estado.campanha;
    if (!c || !["andando", "parada", "concluida"].includes(c.estado)) return "";
    const n = c.contagem || {};
    const feitos = (n.ok || 0) + (n.pulado || 0);
    const pct = c.total ? Math.round((feitos / c.total) * 100) : 0;
    const titulo = c.estado === "andando" ? `Atualizando para ${esc(c.versao)} — onda ${c.onda + 1} de ${c.totalOndas}${c.onda === 0 ? " (teste com os 2 primeiros)" : ""}`
      : c.estado === "parada" ? `Atualização para ${esc(c.versao)} parada` : `Atualização para ${esc(c.versao)} concluída`;
    const porDisp = Object.fromEntries((estado.dispositivos || []).map((d) => [d.dispositivo, d]));
    const linhas = (c.ondas || []).map((onda, i) => onda.map((id) => {
      const a = c.aparelhos[id] || {};
      const [rot, tipo] = ETAPA[a.etapa] || [a.etapa, "neutro"];
      const d = porDisp[id];
      const onde = d && d.setor ? `${esc(nomeSetor(d.setor))} · Máq. ${d.maquina}` : "reserva";
      return `<div class="dv-cp-item"><span class="dv-cp-onda">${i === 0 ? "teste" : "onda " + (i + 1)}</span><strong>${esc(chamar(id))}</strong>` +
        `<span class="dv-cp-onde">${onde}</span><span class="dv-cp-etapa ${tipo}">${rot}</span>${a.erro ? `<span class="dv-cp-erro">${esc(a.erro)}</span>` : ""}</div>`;
    }).join("")).join("");
    const acoes = podeAlterar() ? (c.estado === "andando" ? botao("campanha-parar", "", "Parar")
      : c.estado === "parada" ? botao("campanha-continuar", "", "Continuar (pula os que falharam)", { primario: true }) + botao("campanha-encerrar", "", "Encerrar")
      : botao("campanha-encerrar", "", "Fechar")) : "";
    return `<div class="dv-campanha dv-cp-${c.estado}"><div class="dv-cp-topo"><strong>${titulo}</strong><div class="dv-acoes">${acoes}</div></div>` +
      (c.estado === "parada" && c.motivo ? `<div class="dv-cp-motivo">Parada: ${esc(c.motivo)}</div>` : "") +
      `<div class="dv-cp-barra"><i style="width:${pct}%"></i></div>` +
      `<div class="dv-cp-resumo">${feitos} de ${c.total} prontos${n.falhou ? ` · ${n.falhou} com falha` : ""}${(c.fora || []).length ? ` · ${c.fora.length} fora (sem sinal no início)` : ""}</div>` +
      `<details class="dv-cp-lista"${c.estado !== "concluida" ? " open" : ""}><summary>Coletores</summary>${linhas}</details></div>`;
  }

  async function acaoCampanha(tipo) {
    const fw = estado && estado.firmwareColetor;
    if (tipo === "iniciar" && !await Dialogo.confirmar(`Atualizar os Coletores Individuais para o firmware ${fw ? fw.versao : "?"} em ondas?\n\n` +
      "1. Primeiro 2 coletores (teste). Só segue se voltarem bem e enviarem normalmente por 10 min.\n" +
      "2. Depois, de 10 em 10.\n3. Para sozinha se algum falhar (o aparelho volta sozinho para a versão anterior).\n\n" +
      "Máquina ligada: o coletor espera ela parar (até 1 h). Nenhum ciclo se perde.")) return;
    if (tipo === "encerrar" && estado.campanha && estado.campanha.estado !== "concluida" &&
      !await Dialogo.confirmar("Encerrar a atualização? Os coletores que ainda não atualizaram ficam na versão atual.")) return;
    try {
      const res = await N.postControle("/coletores/campanha", { acao: tipo });
      const dados = await res.json().catch(() => ({}));
      if (!res.ok || !dados.ok) { erro(dados.erro || "Não foi possível."); return; }
      estado = { ...estado, campanha: dados.campanha };
      erro(""); ultimoHtml = ""; ultimoHtmlFw = ""; render(true);
    } catch (e) { erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível."); }
  }

  // 2.0.0-alfa.13: o que fazer com a placa lida (tipo vem do servidor: individual | coletivo | desconhecida)
  // 2.1.0: os dois firmwares (docs/plano-dois-firmwares.md) - o usuario escolhe
  // qual gravar; o painel sugere pelo que leu da placa
  function fwEscolhido() { return usb.fw || (usb.tipo === "coletivo" ? "coletivo" : "individual"); }
  function fwAlvo() { return fwEscolhido() === "coletivo" ? usb.firmwareColetivo : usb.firmware; }
  function nomeTipo(t) { return t === "coletivo" ? "Coletor Coletivo" : "Coletor Individual"; }
  function trocaDeTipo() {
    return !!usb.tipo && usb.tipo !== "desconhecida" && usb.tipo !== fwEscolhido();
  }
  function precisaGravar() {
    const fw = fwAlvo();
    if (!usb.tipo || !fw) return false;
    if (usb.tipo === "desconhecida" || trocaDeTipo()) return true;
    return !!(usb.placa && usb.placa.firmware !== fw.versao);
  }
  function textoBotaoPreparar() {
    const fw = fwAlvo();
    const quem = fwEscolhido() === "coletivo" ? "Coletor Coletivo" : "coletor";
    return precisaGravar() && fw ? `Gravar ${nomeTipo(fwEscolhido())} ${fw.versao} e preparar` : `Preparar ${quem}`;
  }
  function escolhaFirmware(dis) {
    const opcao = (t, titulo, sub, fw) => `<label class="dv-fw-op${fwEscolhido() === t ? " on" : ""}">` +
      `<input type="radio" name="dvu-fw" value="${t}"${fwEscolhido() === t ? " checked" : ""}${dis} />` +
      `<span class="dv-fw-op-t">${titulo}${fw ? ` <em>${esc(txtFw(fw.versao, t))}</em>` : ` <em class="aviso">sem firmware</em>`}</span><span class="dv-fw-op-s">${sub}</span></label>`;
    const sugerido = usb.tipo === "coletivo" || usb.tipo === "individual" ? `<span class="dv-form-dica">A placa lida é um ${nomeTipo(usb.tipo)}.</span>` : "";
    return `<div class="dv-fw-escolha" role="radiogroup" aria-label="Firmware a usar">` +
      opcao("individual", "Coletor Individual", "1 máquina por placa · envia ao painel e à VPS", usb.firmware) +
      opcao("coletivo", "Coletor Coletivo", "até 4 máquinas na mesma placa · o painel lê pela rede", usb.firmwareColetivo) +
      `</div>${sugerido}`;
  }
  function textoPlaca() {
    if (!usb.tipo) return "";
    if (usb.tipo === "coletivo") {
      const p = usb.placa || {};
      const fwc = usb.firmwareColetivo;
      const id = p.dispositivo ? ` · ${esc(p.dispositivo)}` : "";
      if (fwEscolhido() === "individual") return `<div class="dv-usb-placa perigo">Placa: <strong>Coletor Coletivo</strong>${id}. ` +
        `Gravar o Coletor Individual nela <strong>apaga a memória da placa</strong> (ciclos ainda não lidos se perdem).</div>`;
      const versao = !p.firmware ? "" : fwc && p.firmware !== fwc.versao
        ? ` · firmware ${esc(txtFw(p.firmware, "coletivo"))} → <strong>será atualizado para ${esc(txtFw(fwc.versao, "coletivo"))}</strong> (os ciclos guardados na placa ficam)`
        : ` · firmware ${esc(txtFw(p.firmware, "coletivo"))} (em dia)`;
      return `<div class="dv-usb-placa">Placa: <strong>Coletor Coletivo</strong>${id}${versao}` +
        `${usb.cadastro ? ` · já conhecido pelo painel (${esc(usb.cadastro.situacao)}${usb.cadastro.setor ? ", " + esc(nomeSetor(usb.cadastro.setor)) : ""})` : ""}</div>`;
    }
    if (usb.tipo === "individual" && fwEscolhido() === "coletivo") return `<div class="dv-usb-placa perigo">Placa: <strong>Coletor Individual</strong>` +
      `${usb.placa && usb.placa.dispositivo ? ` · ${esc(usb.placa.dispositivo)}` : ""}. Gravar o Coletor Coletivo nela <strong>apaga a memória da placa</strong> (ciclos ainda não enviados se perdem).</div>`;
    // 2.0.0-alfa.20: muda mesmo depois de reiniciar a porta USB = a placa (nao a porta) esta com problema
    if (usb.tipo === "desconhecida" && usb.muda && usb.portaReiniciada) return `<div class="dv-usb-placa perigo"><strong>Esta placa provavelmente está com defeito.</strong> ` +
      `O chip USB dela funciona (o Windows reconhece e reiniciou a porta), mas o ESP32 não responde: nem a mensagem de partida que todo ESP32 escreve ao reiniciar, mesmo sem programa. ` +
      `Confira: o LED vermelho de energia acende? Há fios ou jumpers nos pinos (EN, GPIO 0, 1, 2, 3, 12, 15)? ` +
      `Teste: segure BOOT, aperte e solte EN, solte BOOT e clique em Ler placa. Se nada mudar, separe a placa (regulador de 3,3 V ou ESP32 danificado) e use outra.</div>`;
    if (usb.tipo === "desconhecida" && usb.muda) return `<div class="dv-usb-placa perigo">A placa não mandou nada pela USB, mesmo depois de tentar de novo. ` +
      `Clique em <strong>↻ Reiniciar porta USB</strong> (ou tire e recoloque o cabo) e espere a leitura automática (resolve quase sempre: a porta trava se for usada enquanto o Windows instala uma placa recém-ligada). ` +
      `Se continuar: feche o monitor serial do Arduino IDE, desligue fios ligados nos pinos, teste outro cabo ou porta USB; por último, segure BOOT ao gravar.</div>`;
    if (usb.tipo === "desconhecida") return `<div class="dv-usb-placa aviso">Placa sem firmware de coletor (nova de fábrica ou com outro programa)` +
      (fwAlvo() ? `: o ${nomeTipo(fwEscolhido())} ${esc(fwAlvo().versao)} será gravado — a placa é apagada antes.` : ": este computador não tem esse firmware.") + `</div>`;
    const p = usb.placa || {};
    const fw = usb.firmware;
    const versao = fw && p.firmware !== fw.versao
      ? ` · firmware ${esc(txtFw(p.firmware, "unitario"))} → <strong>será atualizado para ${esc(txtFw(fw.versao, "unitario"))}</strong> (os ciclos guardados na placa ficam)`
      : ` · firmware ${esc(txtFw(p.firmware, "unitario"))} (em dia)`;
    return `<div class="dv-usb-placa">Placa: <strong>${esc(p.dispositivo ? etiqueta(p.dispositivo) : etiquetaCurta(p.etiqueta))}</strong> · ${esc(p.dispositivo)}${versao}` +
      `${p.provisionado ? " · já estava preparada (será preparada de novo)" : ""}${usb.cadastro ? ` · já conhecida pelo painel (${esc(usb.cadastro.situacao)})` : ""}</div>`;
  }

  // 2.0.0-alfa.14: formularios em etapas numeradas (mesma estrutura no USB e no Wi-Fi)
  // 2.0.0-alfa.14: formulario compacto - cada etapa numa linha (titulo a esquerda, campos a direita)
  function passo(n, titulo, conteudo) {
    return `<section class="dv-passo"><div class="dv-passo-rot"><span class="dv-passo-n">${n}</span>${titulo}</div><div class="dv-passo-corpo">${conteudo}</div></section>`;
  }
  function camposRedeServidor(pre, f, dis, semServidor) {
    // 2.0.0-alfa.27: o nome na rede (*.local) vem primeiro e é o recomendado - não depende do IP deste computador
    const opServidor = (f.servidores || []).map((s) => `<option value="${esc(s)}">${esc(s)}${/\.local(:\d+)?$/.test(s) ? " (recomendado: nome na rede)" : " (IP deste computador)"}</option>`).join("") || `<option value="">(sem rede)</option>`;
    // 2.0.0-alfa.25: escolhe uma rede do cadastro (a senha fica no servidor) ou digita outra
    const ssidPadrao = f.ssid ?? (redesWifi && redesWifi.length ? undefined : (f.rede.ssid || (f.conexao && f.conexao.ssid) || ""));
    const seletor = redesWifi && redesWifi.length ? seletorRede(pre, f.redeOutra ? "" : ssidPadrao, dis) : null;
    const digitar = !seletor || !seletor.salva;
    const campoSel = seletor ? `<label class="config-field c-4">Rede Wi-Fi${seletor.html}</label>` : "";
    const camposDigitar = digitar
      ? `<label class="config-field c-4">${seletor ? "Nome da rede (SSID)" : "Rede Wi-Fi (SSID)"}<input class="input" id="${pre}-ssid" maxlength="32" autocomplete="off" value="${esc(f.redeOutra ? (f.ssid || "") : (ssidPadrao || ""))}" placeholder="nome da rede"${dis} /></label>` +
        `<label class="config-field c-4">Senha da rede<input class="input" id="${pre}-senha" type="password" maxlength="63" autocomplete="new-password" placeholder="senha do Wi-Fi"${dis} /></label>` : "";
    return `<div class="dv-campos">${campoSel}${camposDigitar}` +
      (semServidor ? "" : `<label class="config-field c-4">Servidor (este computador)<select class="select" id="${pre}-servidor"${dis}>${opServidor}</select></label>`) +
      (pre === "dvu" ? seletorReserva("dvu-reserva", f.reserva || "", dis) : "") +
      (digitar ? `<label class="dv-check c-12"><input type="checkbox" id="${pre}-lembrar"${f.lembrar === false ? "" : " checked"}${dis} /> guardar esta rede no cadastro de redes Wi-Fi</label>` : "") + `</div>`;
  }
  function camposDestino(pre, f, dis) {
    const setores = N.setores.filter((s) => s.ativo);
    const opSetor = `<option value="">— adotar depois (reserva) —</option>` + setores.map((s) =>
      `<option value="${esc(s.id)}"${s.id === f.setor ? " selected" : ""}>${esc(s.nome)}</option>`).join("");
    return `<div class="dv-campos"><label class="config-field c-5">Setor<select class="select" id="${pre}-setor"${dis}>${opSetor}</select></label>` +
      `<label class="config-field c-2">Máquina nº<input class="input" id="${pre}-maquina" type="number" min="1" max="64" value="${f.maquina || (f.setor ? maquinaLivre(f.setor) : 1)}"${dis} /></label>` +
      `<label class="config-field c-5"><span>Nome do coletor <em>(recomendado)</em></span><input class="input" id="${pre}-apelido" maxlength="40" value="${esc(f.apelido || "")}" placeholder="Ex.: Tear 5"${dis} /></label></div>`;
  }
  // 2.1.0: Coletor Coletivo = um setor inteiro (até 4 máquinas), sem número de máquina
  function camposDestinoColetivo(pre, f, dis) {
    const setores = N.setores.filter((s) => s.ativo);
    const multi = setores.filter((s) => s.tipoColeta === "multi");
    const opSetor = `<option value="">— instalar depois (reserva) —</option>` + (multi.length ? multi : setores).map((s) =>
      `<option value="${esc(s.id)}"${s.id === f.setor ? " selected" : ""}>${esc(s.nome)}${s.tipoColeta === "multi" ? "" : " (de Coletores Individuais)"}</option>`).join("");
    const emUso = ((estado && estado.dispositivos) || []).filter((d) => d.perfil === "multi" && d.situacao === "ativo" &&
      !(usb.placa && d.dispositivo === usb.placa.dispositivo));
    const nota = emUso.length ? `<span class="dv-form-dica c-12">Em uso agora: ${emUso.map((d) => `<strong>${esc(nomeColetor(d))}</strong> (${esc(nomeSetor(d.setor))})`).join(", ")}. ` +
      `Instalar este o substitui — o antigo vira reserva e o histórico fica (o painel lê um Coletor Coletivo por vez).</span>` : "";
    return `<div class="dv-campos"><label class="config-field c-6">Setor<select class="select" id="${pre}-setor"${dis}>${opSetor}</select></label>` +
      `<label class="config-field c-6"><span>Nome do coletor <em>(recomendado)</em></span><input class="input" id="${pre}-apelido" maxlength="40" value="${esc(f.apelido || "")}" placeholder="Ex.: Coletivo Enfestadeiras"${dis} /></label>${nota}</div>`;
  }
  function cabecalhoForm(titulo, sub, acao) {
    return `<div class="dv-usb-cab"><div class="dv-usb-titulo">${titulo} <span>${sub}</span></div>${botao(acao, "", "Fechar")}</div>`;
  }

  function formUsb() {
    const cab = cabecalhoForm("Gravar coletor pela USB", "Individual ou Coletivo · placa nova, troca ou manutenção, ligada neste computador", "usb-abrir");
    if (!usb.portas) return `<div class="dv-usb">${cab}<div class="dv-usb-status">${SPIN} Procurando as portas USB…</div></div>`;
    const travado = usb.ocupado || usb.acao;
    const dis = travado ? " disabled" : "";
    const opcoesPorta = usb.portas.length
      ? usb.portas.map((p) => `<option value="${esc(p.porta)}"${p.porta === usb.porta ? " selected" : ""}>${esc(p.porta)} — ${esc(p.descricao)}${p.provavelEsp ? "" : " (não parece ESP32)"}</option>`).join("")
      : `<option value="">nenhuma placa na USB</option>`;
    const bProcurar = `<button class="btn small" type="button" data-dv="usb-procurar"${dis}>${usb.acao === "procurar" ? SPIN + "Procurando…" : "Procurar portas"}</button>`;
    const bLer = `<button class="btn small" type="button" data-dv="usb-ler"${dis || (!usb.porta ? " disabled" : "")}>${usb.acao === "ler" ? SPIN + "Lendo…" : "Ler placa"}</button>`;
    // 2.0.0-alfa.18: o mesmo que tirar e recolocar o cabo (destacado quando a placa ficou muda)
    const bReiniciar = `<button class="btn small${usb.muda ? " primary" : ""}" type="button" data-dv="usb-reiniciar"${dis || (!usb.porta ? " disabled" : "")} ` +
      `title="Desativa e reativa a porta USB da placa (o mesmo que tirar e recolocar o cabo). O Windows pode pedir permissão.">${usb.acao === "reiniciar" ? SPIN + "Reiniciando…" : "↻ Reiniciar porta USB"}</button>`;
    // linha de situacao da placa (o que esta acontecendo agora, ou o que foi lido)
    let estadoPlaca;
    if (usb.acao === "procurar") estadoPlaca = `<div class="dv-usb-status">${SPIN} Procurando as portas USB…</div>`;
    else if (usb.esperandoPorta) estadoPlaca = `<div class="dv-usb-status">${SPIN} Placa nova na ${esc(usb.porta)}: aguardando o Windows terminar de instalar a porta (alguns segundos)… depois ela é lida sozinha.</div>`;
    else if (usb.acao === "reiniciar") estadoPlaca = `<div class="dv-usb-status">${SPIN} Reiniciando a porta ${esc(usb.porta)} (se o Windows perguntar, clique em “Sim”)… depois a placa é lida sozinha.</div>`;
    else if (usb.acao === "ler") estadoPlaca = `<div class="dv-usb-status">${SPIN} Lendo a placa na ${esc(usb.porta)}… (até ~15 s: ela reinicia ao abrir a porta)</div>`;
    else estadoPlaca = textoPlaca() || (usb.avisoPortas ? `<div class="dv-usb-placa">${esc(usb.avisoPortas)}</div>` : "");
    // 2.0.0-alfa.19: a versao que sera gravada nao aparece aqui (fica no card "Firmware dos coletores"); so o aviso se faltar
    const fwSel = fwAlvo();
    const fwUsb = !fwSel ? `<span class="fw-chip aviso">sem firmware para gravar</span>`
      : !fwSel.usb ? `<span class="fw-chip aviso" title="Incompleto para a USB: gere o aplicativo de novo">firmware só para Wi-Fi</span>` : "";
    const barra = usb.ocupado && usb.pct ? `<div class="dv-usb-barra"><i style="width:${usb.pct}%"></i></div>` : "";
    const msg = usb.msg ? `<div class="dv-msg ${usb.ok ? "dv-usb-ok" : "st-erro"}"><span>${usb.ocupado ? SPIN : ""}${esc(usb.msg)}</span>` +
      (usb.ocupado ? "" : `<button class="dv-msg-x" type="button" data-dv="usb-limpar" title="Fechar a mensagem">×</button>`) + `</div>` : "";
    const aviso = usb.leituraPeloCabo ? `<div class="st-erro dv-usb-aviso">A leitura do Coletor Coletivo está ligada pelo cabo USB: pause a leitura antes de preparar um coletor.</div>` : "";
    const placaHtml = `<div class="dv-placa-linha"><select class="select" id="dvu-porta"${dis}>${opcoesPorta}</select>${bProcurar}${bLer}${bReiniciar}${fwUsb}</div>${estadoPlaca}`;
    const coletivo = fwEscolhido() === "coletivo";
    const dica = coletivo
      ? "Confere a placa, grava o firmware do Coletor Coletivo se faltar, grava a rede e a hora e instala no setor. Outro Coletivo em uso vira reserva."
      : "Confere a placa, grava o firmware se faltar, grava rede, servidor, chave e hora e adota. Máquina ocupada: o coletor antigo vira reserva.";
    return `<div class="dv-usb">${cab}${aviso}
      ${passo(1, "Placa", placaHtml)}
      ${passo(2, "Firmware", escolhaFirmware(dis))}
      ${passo(3, coletivo ? "Rede Wi-Fi" : "Rede e servidor", camposRedeServidor("dvu", usb, dis, coletivo))}
      ${passo(4, "Onde instalar", coletivo ? camposDestinoColetivo("dvu", usb, dis) : camposDestino("dvu", usb, dis))}
      <div class="dv-usb-rodape">${barra}${msg}
        <div class="dv-form-rodape"><span class="dv-form-dica">${dica}</span>
        <span class="dv-form-acoes">${botao("usb-preparar", "", usb.ocupado ? SPIN + "Trabalhando… não desconecte" : textoBotaoPreparar(), { primario: true })}</span></div>
      </div>
    </div>`;
  }

  function formWifi() {
    const cab = cabecalhoForm("Cadastrar pelo Wi-Fi", "placa ligada na fonte, sem USB (firmware 4.0.0-alfa.4 ou mais novo)", "wifi-abrir");
    if (!wifi.coletores) return `<div class="dv-usb">${cab}<div class="dv-usb-status">${SPIN} Procurando as redes dos coletores… (até ~10 s)</div></div>`;
    const dis = wifi.ocupado || wifi.procurando ? " disabled" : "";
    const lista = wifi.procurando
      ? `<div class="dv-usb-status">${SPIN} Procurando as redes COLETOR-xxxxxx… (até ~10 s)</div>`
      : wifi.coletores.length
        ? `<div class="dv-wifi-lista">` + wifi.coletores.map((c) => `<label class="dv-wifi-item"><input type="radio" name="dvw-alvo" value="${esc(c.ssid)}"${c.ssid === wifi.alvo ? " checked" : ""}${dis} />` +
          `<strong>${esc(etiquetaCurta(c.etiqueta))}</strong><span>${esc(c.ssid)}</span><span class="dv-wifi-sinal dv-sinal sinal-${nivelPct(c.sinal)}" title="${NOME_NIVEL[nivelPct(c.sinal)]} (${c.sinal}%)">${iconeSinal(nivelPct(c.sinal))}</span></label>`).join("") + `</div>`
        : `<div class="dv-usb-placa">Nenhuma placa por perto com a rede COLETOR-xxxxxx no ar. Sem configuração ela liga sozinha; configurada, segure BOOT por 5 s.${wifi.erro ? " (" + esc(wifi.erro) + ")" : ""}</div>`;
    const bProcurar = `<button class="btn small" type="button" data-dv="wifi-procurar"${dis}>${wifi.procurando ? SPIN + "Procurando…" : "Procurar de novo"}</button>`;
    const msg = wifi.msg ? `<div class="${wifi.ok ? "dv-usb-ok" : "st-erro"}">${wifi.ocupado ? SPIN : ""}${esc(wifi.msg)}</div>` : "";
    const rede = wifi.conexao && wifi.conexao.conectado ? `Este computador está em ${esc(wifi.conexao.ssid)}.` : "Este computador não está numa rede Wi-Fi.";
    return `<div class="dv-usb">${cab}
      ${passo(1, "Placa", `<div class="dv-placa-linha dv-placa-topo">${bProcurar}</div>${lista}`)}
      ${passo(2, "Rede e servidor", camposRedeServidor("dvw", wifi, dis))}
      ${passo(3, "Onde instalar", camposDestino("dvw", wifi, dis))}
      <div class="dv-usb-rodape">${msg}
        <div class="dv-form-rodape"><span class="dv-form-dica">${rede} O computador entra na rede da placa por ~30 s e volta sozinho (nada se perde).</span>
        <span class="dv-form-acoes">${botao("wifi-cadastrar", "", wifi.ocupado ? SPIN + "Cadastrando…" : "Cadastrar pelo Wi-Fi", { primario: true })}</span></div>
      </div>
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
    if ($("dvw-setor")) {
      wifi.ssid = ssidDoForm("dvw"); wifi.setor = $("dvw-setor").value; wifi.maquina = Math.round(Number($("dvw-maquina").value)) || 1;
      wifi.apelido = $("dvw-apelido").value; if ($("dvw-lembrar")) wifi.lembrar = $("dvw-lembrar").checked;
    }
    if (tipo === "wifi-procurar") { wifi.msg = ""; wifi.procurando = true; render(true); await wifiBuscar(); wifi.procurando = false; render(true); return; }
    if (tipo === "wifi-cadastrar") {
      const senha = $("dvw-senha") ? $("dvw-senha").value : "";
      const corpo = { acao: "cadastrar", ssidColetor: wifi.alvo, ssid: wifi.ssid, senha, lembrar: !!($("dvw-lembrar") && $("dvw-lembrar").checked),
        servidor: $("dvw-servidor").value, setor: wifi.setor || undefined, maquina: wifi.setor ? wifi.maquina : undefined,
        apelido: $("dvw-apelido").value.trim() || undefined };
      if (!corpo.ssidColetor) { Object.assign(wifi, { msg: "Escolha a placa (rede COLETOR-xxxxxx).", ok: false }); render(true); return; }
      if (!corpo.ssid) { Object.assign(wifi, { msg: "Informe a rede Wi-Fi da fábrica.", ok: false }); render(true); return; }
      if (!senha && !redePorSsid(corpo.ssid) && !(wifi.rede.temSenha && wifi.rede.ssid === corpo.ssid)) { Object.assign(wifi, { msg: "Informe a senha da rede Wi-Fi.", ok: false }); render(true); return; }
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
        msg: `${corpo.apelido || chamar(r.aparelho.dispositivo)} cadastrado${onde}. Ele reinicia, entra na rede da fábrica e aparece aqui em poucos segundos.${r.aviso ? " " + r.aviso : ""}` });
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
      Object.assign(usb, { portas: dados.portas, servidores: dados.servidores, rede: dados.rede, leituraPeloCabo: dados.leituraPeloCabo, firmware: dados.firmware || null,
        firmwareColetivo: dados.firmwareColetivo || null });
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
    usb.ssid = ssidDoForm("dvu");
    usb.setor = $("dvu-setor").value;
    if ($("dvu-maquina")) usb.maquina = Math.round(Number($("dvu-maquina").value)) || 1;
    usb.apelido = $("dvu-apelido").value;
    const fw = document.querySelector('input[name="dvu-fw"]:checked');
    if (fw) usb.fw = fw.value;
    if ($("dvu-lembrar")) usb.lembrar = $("dvu-lembrar").checked;
    if ($("dvu-reserva")) usb.reserva = $("dvu-reserva").value;
  }

  async function lerPlaca() {
    const r = await usbPost({ acao: "ler", porta: usb.porta });
    if (r.ok && r.portaReiniciada && !r.muda) N.avisoFlutuante(`A porta ${usb.porta} estava travada e foi reiniciada automaticamente.`);
    Object.assign(usb, { ocupado: false, tipo: r.ok ? r.tipo : null, muda: !!(r.ok && r.muda), fw: r.ok && (r.tipo === "coletivo" || r.tipo === "individual") ? r.tipo : usb.fw,
      portaReiniciada: !!(r.ok && (r.portaReiniciada || usb.reiniciouAgora)), reiniciouAgora: false, placa: r.ok ? r.aparelho : null, cadastro: r.ok ? r.cadastro : null,
      firmware: r.ok && r.firmware !== undefined ? r.firmware : usb.firmware, msg: r.ok ? "" : r.erro, ok: r.ok });
    return r.ok;
  }

  // acompanha a gravacao (o POST so responde no fim)
  function acompanharProgresso() {
    const NOMES = { "apagando a placa": "Apagando a placa", gravando: "Gravando o firmware", "reiniciando a placa": "Reiniciando a placa", preparando: "Gravando a rede, o servidor, a chave e a hora" };
    const id = setInterval(async () => {
      if (!usb || !usb.ocupado) { clearInterval(id); return; }
      try {
        const res = await fetch(N.CONTROLE_URL + "/coletores/usb?progresso=1", { cache: "no-store", headers: N.cabecalhosControle() });
        const p = await res.json();
        if (!usb || !usb.ocupado || !p.etapa) return;
        Object.assign(usb, { pct: p.pct, msg: `${NOMES[p.etapa] || p.etapa}… ${p.pct}% — não desconecte a placa` });
        render(true);
      } catch (e) { /* tenta de novo */ }
    }, 800);
  }

  // 2.0.0-alfa.14: com o formulario aberto, vigia as portas USB. Placa tirada:
  // limpa o que foi lido; placa nova (outra porta, ou outra placa na mesma
  // porta - "serie" do adaptador): seleciona e le sozinho
  let vigiaUsb = null;
  const assinatura = (p) => `${p.porta}|${p.serie || ""}`;
  async function lerAutomatico() {
    if (ocupado || !usb) return;
    ocupado = true;
    try { await acaoUsb("usb-ler"); } finally { ocupado = false; }
  }
  function vigiarUsb() {
    if (vigiaUsb) return;
    vigiaUsb = setInterval(async () => {
      if (!usb) { clearInterval(vigiaUsb); vigiaUsb = null; return; }
      if (usb.ocupado || usb.acao || ocupado || !usb.portas) return;
      let dados;
      try {
        const res = await fetch(N.CONTROLE_URL + "/coletores/usb", { cache: "no-store", headers: N.cabecalhosControle() });
        dados = await res.json();
        if (!res.ok || !dados.ok) return;
      } catch (e) { return; }
      if (!usb || usb.ocupado || usb.acao) return;
      const agora = dados.portas || [];
      // 2.0.0-alfa.16: placa recem-ligada - espera o Windows terminar de instalar (aguardarS do servidor)
      if (usb.esperandoPorta) {
        const p = agora.find((x) => assinatura(x) === usb.esperandoPorta);
        if (!p) { Object.assign(usb, { esperandoPorta: null, portas: agora, avisoPortas: "A placa foi desconectada antes de terminar de instalar." }); render(true); return; }
        if (p.aguardarS > 0) return;
        usb.esperandoPorta = null; usb.portas = agora; render(true);
        await lerAutomatico();
        return;
      }
      const antes = new Set(usb.portas.map(assinatura));
      if (agora.length === antes.size && agora.every((p) => antes.has(assinatura(p)))) return; // nada mudou
      lerCamposUsb();
      const escolhida = usb.portas.find((p) => p.porta === usb.porta);
      const continua = escolhida && agora.some((p) => assinatura(p) === assinatura(escolhida));
      const nova = agora.find((p) => p.provavelEsp && !antes.has(assinatura(p)));
      usb.portas = agora;
      if (!continua) Object.assign(usb, { tipo: null, placa: null, cadastro: null, muda: false, msg: "",
        avisoPortas: usb.porta ? `Placa desconectada da ${usb.porta}.` : "" });
      if (nova) {
        Object.assign(usb, { porta: nova.porta, tipo: null, placa: null, cadastro: null, muda: false, msg: "", avisoPortas: "" });
        if (nova.aguardarS > 0) { usb.esperandoPorta = assinatura(nova); render(true); return; }
        render(true);
        await lerAutomatico();
        return;
      }
      if (!agora.some((p) => p.porta === usb.porta)) usb.porta = (agora.find((p) => p.provavelEsp) || agora[0] || {}).porta || "";
      render(true);
    }, 1500);
  }

  async function acaoUsb(tipo) {
    if (tipo === "usb-abrir") {
      usb = usb ? null : { rede: { ssid: "", temSenha: false } };
      render(true);
      if (usb) { await usbBuscar(); render(true); vigiarUsb(); }
      return;
    }
    lerCamposUsb();
    if (tipo === "usb-procurar") {
      Object.assign(usb, { msg: "", acao: "procurar", tipo: null, placa: null, cadastro: null, avisoPortas: "" }); render(true);
      const antes = Date.now();
      await usbBuscar();
      await new Promise((ok) => setTimeout(ok, Math.max(0, 500 - (Date.now() - antes)))); // o giro aparece mesmo se for instantaneo
      const n = (usb.portas || []).length, esp = (usb.portas || []).filter((p) => p.provavelEsp).length;
      usb.avisoPortas = !n ? "Nenhuma porta USB encontrada: conecte a placa (cabo de dados, não só de carga) e procure de novo."
        : `${n} porta(s) encontrada(s)${esp ? `, ${esp} parece(m) ESP32` : ", nenhuma parece ESP32"}. Clique em “Ler placa” para conferir.`;
      usb.acao = null; render(true);
      return;
    }
    if (tipo === "usb-reiniciar") {
      if (!usb.porta) return;
      const porta = usb.porta;
      Object.assign(usb, { acao: "reiniciar", msg: "", tipo: null, placa: null, cadastro: null, muda: false, avisoPortas: "" }); render(true);
      const r = await usbPost({ acao: "reiniciar", porta });
      if (!usb) return;
      if (!r.ok) { Object.assign(usb, { acao: null, msg: r.erro || "Não deu para reiniciar a porta.", ok: false }); render(true); return; }
      await usbBuscar();
      if (!usb) return;
      if (!usb.portas.some((p) => p.porta === porta)) { Object.assign(usb, { acao: null, avisoPortas: `A ${porta} não voltou: tire e recoloque o cabo USB.` }); render(true); return; }
      usb.porta = porta;
      usb.reiniciouAgora = true;  // muda de novo depois disso = defeito na placa
      usb.acao = "ler"; render(true);
      await lerPlaca();
      if (usb) { usb.acao = null; render(true); }
      return;
    }
    if (tipo === "usb-ler") {
      if (!usb.porta) { Object.assign(usb, { msg: "Nenhuma placa na USB: conecte e clique em Procurar portas.", ok: false }); render(true); return; }
      Object.assign(usb, { acao: "ler", msg: "", tipo: null, avisoPortas: "" }); render(true);
      await lerPlaca();
      usb.acao = null;
      render(true);
      return;
    }
    if (tipo === "usb-preparar") {
      const coletivo = fwEscolhido() === "coletivo";
      const senha = $("dvu-senha") ? $("dvu-senha").value : "";
      const corpo = { acao: "preparar", firmware: coletivo ? "coletivo" : "individual", porta: usb.porta, ssid: usb.ssid, senha,
        lembrar: !!($("dvu-lembrar") && $("dvu-lembrar").checked), servidor: coletivo ? undefined : $("dvu-servidor").value,
        setor: usb.setor || undefined, maquina: usb.setor && !coletivo ? usb.maquina : undefined,
        apelido: $("dvu-apelido").value.trim() || undefined,
        reserva: $("dvu-reserva") && $("dvu-reserva").value ? $("dvu-reserva").value : undefined };
      if (corpo.reserva && corpo.reserva === corpo.ssid) { Object.assign(usb, { msg: "A rede reserva precisa ser diferente da principal.", ok: false }); render(true); return; }
      if (!corpo.porta) { Object.assign(usb, { msg: "Nenhuma placa na USB: conecte e clique em Procurar.", ok: false }); render(true); return; }
      if (!corpo.ssid) { Object.assign(usb, { msg: "Informe a rede Wi-Fi.", ok: false }); render(true); return; }
      if (!senha && !redePorSsid(corpo.ssid) && !(usb.rede.temSenha && usb.rede.ssid === corpo.ssid)) { Object.assign(usb, { msg: "Informe a senha da rede Wi-Fi.", ok: false }); render(true); return; }
      if (corpo.setor && !coletivo && !(corpo.maquina >= 1 && corpo.maquina <= 64)) { Object.assign(usb, { msg: "Máquina de 1 a 64.", ok: false }); render(true); return; }
      // 2.0.0-alfa.13: confere a placa antes (se ainda nao leu) e decide se grava o firmware
      if (!usb.tipo) {
        Object.assign(usb, { ocupado: true, msg: "Conferindo a placa…", ok: true }); render(true);
        if (!(await lerPlaca())) { render(true); return; }
        usb.fw = coletivo ? "coletivo" : "individual";  // a escolha do usuario vale sobre a sugestao
      }
      const fw = fwAlvo();
      if (usb.tipo === "desconhecida" && !fw) { Object.assign(usb, { msg: `A placa não tem firmware e este computador não tem o do ${nomeTipo(fwEscolhido())} para gravar.`, ok: false }); render(true); return; }
      if (coletivo && usb.tipo === "coletivo" && !fw && usb.placa && compararVersao(usb.placa.firmware, "3.4.0") < 0) {
        Object.assign(usb, { msg: "Este computador não tem o firmware do Coletor Coletivo para atualizar a placa.", ok: false }); render(true); return;
      }
      if (precisaGravar()) {
        if (!fw.usb) { Object.assign(usb, { msg: "O firmware deste computador não está completo para gravar pela USB: gere o aplicativo de novo.", ok: false }); render(true); return; }
        corpo.gravar = true;
        corpo.apagar = usb.tipo === "desconhecida" || trocaDeTipo();
        corpo.trocarTipo = trocaDeTipo();
        const texto = trocaDeTipo()
          ? `Transformar este ${nomeTipo(usb.tipo)} em ${nomeTipo(fwEscolhido())}?\n\nA placa é APAGADA (ciclos guardados nela que ainda não chegaram ao painel se perdem) e recebe o firmware ${fw.versao}. Leva cerca de 1 minuto: não desconecte.`
          : corpo.apagar ? `Gravar o ${nomeTipo(fwEscolhido())} ${fw.versao} nesta placa?\n\nEla é apagada antes (é uma placa nova ou com outro programa). Leva cerca de 1 minuto: não desconecte.` : "";
        if (texto && !await Dialogo.confirmar(texto + (usb.muda ? "\n\nATENÇÃO: a placa não respondeu nada pela USB. Segure o botão BOOT enquanto confirma e solte quando a barra começar a andar." : ""))) { render(true); return; }
      }
      if (coletivo && corpo.setor) {
        const emUso = (estado.dispositivos || []).filter((d) => d.perfil === "multi" && d.situacao === "ativo" && !(usb.placa && d.dispositivo === usb.placa.dispositivo));
        if (emUso.length && !await Dialogo.confirmar(`Instalar este Coletor Coletivo em ${nomeSetor(corpo.setor)}?\n\n${emUso.map(nomeColetor).join(", ")} vira reserva (o histórico fica). O painel lê um Coletor Coletivo por vez.`)) { render(true); return; }
      } else if (corpo.setor) {
        const ocupante = (estado.dispositivos || []).find((d) => d.situacao === "ativo" && d.setor === corpo.setor && d.maquina === corpo.maquina &&
          !(usb.placa && d.dispositivo === usb.placa.dispositivo));
        if (ocupante) {
          if (!await Dialogo.confirmar(`A máquina ${corpo.maquina} já tem o coletor ${nomeColetor(ocupante)}.\n\nSubstituir? O antigo vira reserva e o histórico da máquina fica.`)) { render(true); return; }
          corpo.substituir = true;
        }
      }
      Object.assign(usb, { ocupado: true, pct: 0, msg: corpo.gravar ? "Gravando o firmware… não desconecte a placa" : coletivo ? "Gravando a rede e a hora no Coletor Coletivo…" : "Gravando a rede, o servidor, a chave e a hora na placa…", ok: true }); render(true);
      acompanharProgresso();
      const r = await usbPost(corpo);
      if (!r.ok) { Object.assign(usb, { ocupado: false, pct: 0, tipo: null, msg: r.erro, ok: false }); render(true); return; }
      if (Array.isArray(r.dispositivos)) estado = { ...estado, dispositivos: r.dispositivos };
      let onde;
      if (coletivo) onde = r.dispositivo && r.dispositivo.situacao === "ativo" ? ` e instalado em ${nomeSetor(r.dispositivo.setor)}` : " (reserva: instale num setor quando quiser)";
      else onde = r.dispositivo && r.dispositivo.situacao === "ativo" ? ` e adotado em ${nomeSetor(r.dispositivo.setor)} · Máquina ${r.dispositivo.maquina}` : "";
      const nome = corpo.apelido || (coletivo ? "Coletor Coletivo" : chamar(r.aparelho.dispositivo));
      Object.assign(usb, { ocupado: false, pct: 0, tipo: coletivo ? "coletivo" : "individual", placa: r.aparelho, cadastro: r.dispositivo, ok: !r.aviso,
        msg: `${nome} pronto${onde}. Desconecte a placa e instale` + (coletivo ? " (ligue os relés das máquinas 1 a 4): o painel o acha na rede em poucos segundos." : " na máquina: ela aparece aqui sozinha em poucos segundos.") + `${r.aviso ? " " + r.aviso : ""}` });
      if (r.dispositivo && r.dispositivo.situacao === "ativo" && r.dispositivo.setor === N.setorAtual.id) N.recarregarConfig();
      if (r.dispositivo && r.dispositivo.situacao === "ativo" && window.PainelSetores) window.PainelSetores.recarregar();
      render(true);
    }
  }

  // 2.1.0: .bin do Coletor Coletivo pelo cartão Firmware (antes: só na aba do Coletivo)
  async function enviarFirmwareColetivo(arquivo) {
    if (!arquivo) return;
    erro("");
    if (!await Dialogo.confirmar(`Gravar ${arquivo.name} no Coletor Coletivo em uso, pelo Wi-Fi?\n\nLeva até 2 minutos; os ciclos guardados e o Wi-Fi são mantidos.`)) return;
    atualizandoColetivo = true; render(true);
    let r;
    try {
      const res = await fetch(N.CONTROLE_URL + "/esp/firmware", { method: "POST", body: arquivo,
        headers: N.cabecalhosControle({ "Content-Type": "application/octet-stream", "X-Arquivo": encodeURIComponent(arquivo.name) }) });
      r = await res.json().catch(() => ({ ok: false, mensagem: `O aplicativo respondeu ${res.status}.` }));
    } catch (e) { r = { ok: false, mensagem: "O aplicativo deste computador não respondeu." }; }
    atualizandoColetivo = false;
    if (r.ok) N.avisoFlutuante(r.mensagem || "Firmware gravado no Coletor Coletivo."); else erro(r.mensagem || "Não foi possível gravar.");
    await atualizar(true);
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
      ultimoHtml = ""; ultimoHtmlFw = ""; render(true);
    } catch (e) { erro("Servidor indisponível."); }
  }

  let atualizandoColetivo = false;  // 2.0.0-alfa.27
  let atualizando = false;
  async function atualizar(manual) {
    if (manual) { atualizando = true; render(); }
    const dados = await buscar();
    if (dados && Array.isArray(dados.dispositivos)) { estado = dados; atualizadoEm = Date.now(); }
    await buscarRedes();
    atualizando = false;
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

  // 2.1.0: a aba "Coletor Coletivo" fica ligada a UM coletor (com vários,
  // escolhe-se qual). O diagnóstico ao vivo é o do Coletivo que o painel está lendo.
  let coletivoSel = null;
  function renderColetivoSel(multi) {
    const alvo = $("col-coletivo-sel");
    if (!alvo) return;
    const lista = (multi || []).filter((d) => d.situacao !== "arquivado");
    if (!lista.find((d) => d.dispositivo === coletivoSel)) coletivoSel = (lista.find((d) => d.situacao === "ativo") || lista[0] || {}).dispositivo || null;
    const sel = lista.find((d) => d.dispositivo === coletivoSel);
    const chips = lista.length > 1 ? `<div class="col-coletivo-chips" role="tablist" aria-label="Coletores Coletivos">${lista.map((d) =>
      `<button type="button" class="col-setor${d.dispositivo === coletivoSel ? " on" : ""}${d.semSinal ? " erro" : ""}" data-dv="sel-coletivo" data-id="${esc(d.dispositivo)}">` +
      `<i></i>${esc(nomeColetor(d))} <b>${esc(d.situacao === "ativo" ? nomeSetor(d.setor) : d.situacao)}</b></button>`).join("")}</div>` : "";
    let faixa = "";
    if (sel) {
      const info = `<strong>${esc(nomeColetor(sel))}</strong> · ${esc(etiqueta(sel.dispositivo))} · ${sel.situacao === "ativo" ? esc(nomeSetor(sel.setor)) : esc(sel.situacao)} · firmware ${esc(txtFw(sel.firmware, "coletivo"))}`;
      faixa = sel.situacao === "ativo"
        ? `<div class="col-coletivo-faixa">${info}</div>`
        : `<div class="col-coletivo-faixa aviso">${info}<br>Este Coletor Coletivo não está em uso: o painel não o lê, e o diagnóstico abaixo é o do Coletivo em uso. ` +
          `Para usá-lo, “Instalar num setor” na lista de coletores (o painel lê um Coletor Coletivo por vez).</div>`;
    }
    const h = chips + faixa;
    if (alvo.innerHTML !== h) alvo.innerHTML = h;
  }

  async function acao(tipo, id) {
    if (tipo === "sel-coletivo" || tipo === "ver-coletivo") {
      coletivoSel = id;
      if (tipo === "ver-coletivo") N.abrirColetores("coletivo", "#col-coletivo"); else render(true);
      return;
    }
    if (tipo.startsWith("usb-")) { await acaoUsb(tipo); return; }
    if (tipo.startsWith("rw-")) { await acaoRedes(tipo, id); return; }
    if (tipo.startsWith("wifi-")) { await acaoWifi(tipo); return; }
    if (tipo.startsWith("campanha-")) { await acaoCampanha(tipo.slice(9)); return; }
    if (tipo === "recarregar") { await atualizar(true); return; }
    if (tipo === "usb-limpar") { if (usb) { usb.msg = ""; render(true); } return; }
    if (tipo === "ver") {
      buscaLista = chamar(id); filtroLista = "todos"; ultimoHtml = "";
      if (N.colAba !== "lista" && N.abrirColetores) N.abrirColetores("lista");
      render(true);
      const l = $("dv-area-filtros"); if (l) l.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (tipo === "filtro" || tipo === "filtro-limpar" || tipo === "ver-setor") {
      filtroLista = tipo === "filtro" ? (id || "todos") : "todos";
      buscaLista = tipo === "ver-setor" ? nomeSetor(id) : "";
      if (N.colAba !== "lista" && N.abrirColetores) N.abrirColetores("lista");
      ultimoHtml = ""; render(true); return;
    }
    if (tipo === "grupos-abrir" || tipo === "grupos-fechar") {
      document.querySelectorAll("#dv-lista details.dv-grupo").forEach((g) => { g.open = tipo === "grupos-abrir"; gruposAbertos[g.dataset.grupo] = g.open; });
      ultimoHtml = ""; return;
    }
    if (tipo === "detalhes") { if (expandidos.has(id)) expandidos.delete(id); else expandidos.add(id); ultimoHtml = ""; render(true); return; }
    if (tipo === "fw-ir") { if (N.abrirColetores) N.abrirColetores("firmware"); return; }
    const d = (estado?.dispositivos || []).find((x) => x.dispositivo === id);
    if (!d) return;
    if (tipo === "rede" || tipo === "reserva") { trocaOutra = false; await buscarRedes(); }
    if (tipo === "adotar" || tipo === "trocar" || tipo === "renomear" || tipo === "rede" || tipo === "reserva") { aberto = { tipo, id }; ultimoHtml = ""; render(true); return; }
    if (tipo === "cancelar") { aberto = null; ultimoHtml = ""; render(true); return; }
    let r = null;
    if (tipo === "confirmar-adotar") {
      const coletivoForm = !$("dv-maquina");  // 2.1.0: Coletor Coletivo (setor inteiro, sem máquina)
      const setor = $("dv-setor").value, maquina = coletivoForm ? undefined : Math.round(Number($("dv-maquina").value));
      const apelido = ($("dv-apelido").value || "").trim();
      if (!setor || (!coletivoForm && !(maquina >= 1 && maquina <= 64))) { erro(coletivoForm ? "Escolha o setor." : "Escolha o setor e uma máquina de 1 a 64."); return; }
      if (coletivoForm && (estado.dispositivos || []).some((x) => x.perfil === "multi" && x.situacao === "ativo" && x.dispositivo !== id) &&
        !await Dialogo.confirmar(`Instalar ${chamar(id)} em ${nomeSetor(setor)}?\n\nO Coletor Coletivo em uso vira reserva (o histórico fica). O painel lê um Coletor Coletivo por vez.`)) return;
      if (apelido !== (d.apelido || "") && !(await enviar({ acao: "renomear", dispositivo: id, apelido }))) return;
      r = await enviar({ acao: "adotar", dispositivo: id, setor, maquina });
      if (r) {
        N.avisoFlutuante(coletivoForm ? `${chamar(id)} instalado em ${nomeSetor(setor)}.` : `${chamar(id)} adotado: ${nomeSetor(setor)} · Máquina ${maquina}.`);
        if (setor === N.setorAtual.id) N.recarregarConfig(); // a maquina nova aparece na tela
        if (window.PainelSetores) window.PainelSetores.recarregar();
      }
    } else if (tipo === "confirmar-trocar") {
      const novo = $("dv-novo").value;
      if (!await Dialogo.confirmar(`O aparelho ${chamar(novo)} assume a máquina de ${chamar(id)}.\n\nO histórico continua na mesma máquina. Confirmar?`)) return;
      r = await enviar({ acao: "trocar", antigo: id, novo });
      if (r) N.avisoFlutuante(`${chamar(novo)} assumiu a máquina.`);
    } else if (tipo === "confirmar-rede") {
      const ssid = ssidDoForm("dv-rede"), senha = $("dv-rede-senha") ? $("dv-rede-senha").value : "";
      if (!ssid) { erro("Escolha ou informe a rede Wi-Fi."); return; }
      if (senha && senha.length < 8) { erro("A senha do Wi-Fi tem pelo menos 8 caracteres."); return; }
      if (!await Dialogo.confirmar(`Trocar a rede de ${chamar(id)} para “${ssid}”?

Ele testa por até 3 min; se não conseguir falar com este computador pela rede nova, volta sozinho para a de hoje.`)) return;
      const resSel = $("dv-rede-reserva");
      if (resSel && resSel.value && resSel.value === ssid) { erro("A rede reserva precisa ser diferente da principal."); return; }
      r = await enviar({ acao: "rede", dispositivo: id, ssid, senha, reserva: resSel ? resSel.value : undefined });
      if (r) N.avisoFlutuante(`Rede enviada a ${chamar(id)}: acompanhe na linha dele.`);
    } else if (tipo === "confirmar-reserva") {
      const d = (estado.dispositivos || []).find((x) => x.dispositivo === id);
      const sel = $("dv-res-sel");
      if (!d || !sel) return;
      const p = principalDe(d);
      r = await enviar({ acao: "rede", dispositivo: id, ssid: p, senha: "", reserva: sel.value });
      if (r) N.avisoFlutuante(sel.value ? `Rede reserva ${sel.value} enviada a ${chamar(id)} (a principal ${p} continua).` : `Rede reserva apagada em ${chamar(id)}.`);
    } else if (tipo === "confirmar-renomear") {
      r = await enviar({ acao: "renomear", dispositivo: id, apelido: ($("dv-apelido").value || "").trim() });
    } else if (tipo === "arquivar") {
      if (!await Dialogo.confirmar(`Remover ${chamar(id)} da lista?\n\nNada é apagado: se a placa der sinal de novo, ela volta sozinha em “Novos”.`)) return;
      r = await enviar({ acao: "arquivar", dispositivo: id });
      if (r) { r.dispositivos = (estado.dispositivos || []).filter((x) => x.dispositivo !== id); estado = { ...estado, dispositivos: r.dispositivos }; N.avisoFlutuante(`${chamar(id)} saiu da lista.`); }
    } else if (tipo === "liberar") {
      if (!await Dialogo.confirmar(`Liberar ${chamar(id)}? Ele sai da máquina e vira reserva. O histórico da máquina continua.`)) return;
      r = await enviar({ acao: "liberar", dispositivo: id });
    } else if (tipo === "bloquear") {
      if (!await Dialogo.confirmar(`Bloquear ${chamar(id)}? Os envios dele passam a ser recusados (e ele sai da máquina, se estiver em uma).`)) return;
      r = await enviar({ acao: "bloquear", dispositivo: id });
    } else if (tipo === "aprovar") {
      if (!await Dialogo.confirmar(`Aprovar a chave nova de ${chamar(id)}? Confira se a etiqueta impressa na placa é ${etiqueta(id)}.`)) return;
      r = await enviar({ acao: "aprovar", dispositivo: id });
    } else if (tipo === "atualizar") {
      const fw = estado && estado.firmwareColetor;
      if (!fw || !await Dialogo.confirmar(`Atualizar ${chamar(id)} para o firmware ${fw.versao}?\n\nEle baixa pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde).`)) return;
      r = await enviar({ acao: "atualizar", dispositivo: id });
      if (r) N.avisoFlutuante("Atualização pedida: começa no próximo contato do aparelho (até ~10 s).");
    } else if (tipo === "coletivo_atualizar") {
      if (!await Dialogo.confirmar(`Atualizar ${chamar(id)} para o firmware ${estado.firmwareColetivo}?\n\nA gravação pelo Wi-Fi leva cerca de 30 s e a leitura dos contatos pausa nesse tempo (prefira com as máquinas paradas). Os ciclos guardados e o Wi-Fi são mantidos; se o envio cair, o firmware atual continua.`)) return;
      atualizandoColetivo = true; ultimoHtml = ""; render(true);
      N.avisoFlutuante(`Gravando o firmware ${estado.firmwareColetivo} em ${chamar(id)}… (cerca de 30 s)`);
      try {
        const res = await N.postControle("/esp/firmware/embutido");
        const dados = await res.json().catch(() => ({}));
        if (!res.ok || !dados.ok) erro(dados.mensagem || "Não foi possível atualizar o Coletor Coletivo.");
        else { erro(""); N.avisoFlutuante(dados.mensagem || `${chamar(id)} atualizado.`); }
      } catch (e) { erro("Servidor indisponível."); }
      atualizandoColetivo = false; ultimoHtml = ""; render(true); atualizar();
      return;
    } else if (tipo === "coletivo_reconectar" || tipo === "coletivo_reiniciar") {
      const acaoEsp = tipo === "coletivo_reiniciar" ? "reiniciar" : "reconectar_wifi";
      if (acaoEsp === "reiniciar" && !await Dialogo.confirmar(`Reiniciar ${chamar(id)}? Nenhum ciclo se perde.`)) return;
      try {
        const res = await N.postControle("/esp/acao", { acao: acaoEsp });
        const dados = await res.json().catch(() => ({}));
        if (!res.ok || dados.ok === false) erro(dados.mensagem || dados.erro || "O controlador não respondeu.");
        else { erro(""); N.avisoFlutuante(dados.mensagem || (acaoEsp === "reiniciar" ? "Reiniciando: volta em alguns segundos." : "Reconectando ao Wi-Fi: volta em alguns segundos.")); }
      } catch (e) { erro("Servidor indisponível."); }
      return;
    } else if (tipo === "pagina") {
      return; // o link abre sozinho
    } else if (tipo === "ap_abrir" || tipo === "ap_fechar") {
      r = await enviar({ acao: tipo, dispositivo: id });
      if (r) N.avisoFlutuante(tipo === "ap_abrir"
        ? "Pedido enviado: a rede do coletor liga no próximo contato (até ~10 s) e fica 30 min (não fecha com alguém conectado)."
        : "Pedido enviado: a rede do coletor desliga no próximo contato (até ~10 s).");
    } else if (tipo === "desbloquear" || tipo === "identificar" || tipo === "reiniciar") {
      if (tipo === "reiniciar" && !await Dialogo.confirmar(`Reiniciar ${chamar(id)}? Nenhum ciclo se perde.`)) return;
      r = await enviar({ acao: tipo, dispositivo: id });
      if (r && tipo !== "desbloquear") N.avisoFlutuante(`Pedido enviado: vai no próximo contato do aparelho (até ~10 s).`);
    }
    if (r) { aberto = null; erro(""); ultimoHtml = ""; render(true); atualizar(); }
  }

  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("#cfg-dispositivos-corpo [data-dv], #cfg-firmware-corpo [data-dv], #cfg-coletor-novo-corpo [data-dv], #cfg-redes-wifi-corpo [data-dv], #col-resumo [data-dv], #col-coletivo-sel [data-dv]");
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
  // <details data-fw> do cartao Firmware: lembra se o usuario abriu/fechou
  document.addEventListener("toggle", (ev) => {
    const g = ev.target;
    if (g && g.dataset && g.dataset.grupo && g.closest("#cfg-dispositivos-corpo") && !normalizarBusca(buscaLista) && filtroLista === "todos") gruposAbertos[g.dataset.grupo] = g.open;
  }, true);
  document.addEventListener("input", (ev) => {
    if (ev.target.id === "dv-busca") { buscaLista = ev.target.value; render(true); }
  });
  document.addEventListener("toggle", (ev) => {
    const d = ev.target;
    if (d && d.dataset && d.dataset.fw && d.closest("#cfg-firmware-corpo")) detalhesFw[d.dataset.fw] = d.open;
  }, true);
  document.addEventListener("change", (ev) => {
    if (ev.target.id === "dv-agrupar") { agruparPor = ev.target.value; ultimoHtml = ""; render(true); }
    // 2.0.0-alfa.25: "Outra rede (digitar)…" mostra os campos de nome e senha
    if (ev.target.id === "dvu-rede-sel" && usb) { lerCamposUsb(); usb.redeOutra = !ev.target.value; usb.ssid = ev.target.value || ""; render(true); }
    if (ev.target.id === "dvw-rede-sel" && wifi) { wifi.redeOutra = !ev.target.value; wifi.ssid = ev.target.value || ""; render(true); }
    if (ev.target.id === "dv-rede-sel") { trocaOutra = !ev.target.value; ultimoHtml = ""; render(true); }
    if (ev.target.id === "dv-setor") { const m = $("dv-maquina"); if (m) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvu-setor") { const m = $("dvu-maquina"); if (m && ev.target.value) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvw-setor") { const m = $("dvw-maquina"); if (m && ev.target.value) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvu-porta" && usb) { usb.porta = ev.target.value; Object.assign(usb, { tipo: null, placa: null, cadastro: null });
      const info = document.querySelector("#cfg-coletor-novo-corpo .dv-usb-placa"); if (info) { info.className = "dv-usb-placa"; info.innerHTML = "Porta trocada: clique em <strong>Ler placa</strong> (ou vá direto em Preparar)."; } }
    if (ev.target.id === "dv-fw-arquivo") { enviarFirmware(ev.target.files && ev.target.files[0]); ev.target.value = ""; }
    // 2.1.0: firmware escolhido no formulario da USB (Individual ou Coletivo)
    if (ev.target.name === "dvu-fw" && usb) { lerCamposUsb(); usb.fw = ev.target.value; usb.setor = ""; usb.msg = ""; render(true); }
    if (ev.target.id === "dv-fwc-arquivo") { enviarFirmwareColetivo(ev.target.files && ev.target.files[0]); ev.target.value = ""; }
  });

  // consulta so com o cartao visivel (a aba Sistema das Configuracoes aberta)
  function visivelCartao(id) { const c = $(id); return !!(c && c.offsetParent); }
  function visivel() { return ["col-grade", "cfg-setores"].some(visivelCartao); }
  function vigiar() {
    if (timer) return;
    // 2.0.0-alfa.29: fora da pagina, a cada 60 s (o rodape e o menu mostram quantos estao sem sinal)
    let voltas = 0;
    timer = setInterval(() => { voltas++; if (document.hidden) return; if (visivel() || (N.servidorOnline && voltas % 6 === 0)) atualizar(); }, 10000);
  }

  window.PainelDispositivos = {
    recarregar() { atualizar(); vigiar(); },
    render() { render(); },
    get estado() { return estado; },
    renderRodape, semSinalNoSetor, verSetor,
  };
  // o painel pode abrir direto em Configuracoes (ultima tela usada) antes de
  // este arquivo carregar: sem isto o cartao ficava em "Carregando…"
  vigiar();
  atualizar();
})();
