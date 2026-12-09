/*
 * Painel 2.0 - aba Sistema das Configuracoes (2.0.0-alfa.8).
 * Usa o que o index.html expoe em window.PainelNucleo.
 *
 * GET /sistema a cada 30 s enquanto a aba esta na tela: versao e ha quanto
 * tempo o servidor esta no ar, backup, sincronizacao com a VPS e leitura do
 * Coletor Coletivo, banco de dados (por setor) e espaco em disco, coletores.
 * So leitura - nada aqui altera dados. Caminhos de pastas e o nome do
 * computador so vem quando o painel e aberto no proprio computador da fabrica.
 */
(function () {
  "use strict";
  const N = window.PainelNucleo;
  if (!N) return;
  const esc = N.escaparHtml;
  let timer = null;
  let ultimo = null;

  function $(id) { return document.getElementById(id); }

  function bytes(n) {
    if (typeof n !== "number" || !isFinite(n)) return "—";
    const u = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return `${n.toLocaleString("pt-BR", { maximumFractionDigits: n < 10 && i ? 1 : 0 })} ${u[i]}`;
  }
  function numero(n) { return typeof n === "number" ? n.toLocaleString("pt-BR") : "—"; }
  function quando(txt) {
    if (!txt) return "—";
    const d = new Date(String(txt).replace(" ", "T"));
    if (isNaN(d)) return esc(String(txt));
    return d.toLocaleDateString("pt-BR") + " " + d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  }
  function dia(txt) {
    if (!txt) return "—";
    const [a, m, d] = String(txt).slice(0, 10).split("-");
    return d && m && a ? `${d}/${m}/${a}` : esc(String(txt));
  }
  function duracao(s) {
    if (typeof s !== "number" || !isFinite(s) || s < 0) return "—";
    const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    if (d) return `${d} dia${d > 1 ? "s" : ""} e ${h} h`;
    if (h) return `${h} h ${String(m).padStart(2, "0")} min`;
    return `${Math.max(1, m)} min`;
  }
  function haQuanto(txt) {
    if (!txt) return "";
    const t = new Date(String(txt).replace(" ", "T")).getTime();
    return isNaN(t) ? "" : `há ${duracao((Date.now() - t) / 1000)}`;
  }
  const linha = (rotulo, valor, cls) => `<div class="cfg-linha${cls ? " " + cls : ""}"><strong>${rotulo}</strong><span>${valor}</span></div>`;
  const selo = (txt, tipo) => `<span class="sis-selo ${tipo}"><i></i>${txt}</span>`;

  function renderSobre(r) {
    const alvo = $("cfg-sis-sobre");
    if (!alvo) return;
    const a = r.app || {}, c = r.computador;
    const noAr = a.iniciadoEm && a.agora ? duracao((new Date(a.agora) - new Date(a.iniciadoEm)) / 1000) : "—";
    const aberto = a.modo === "nuvem" ? "acesso remoto (VPS)" : c ? "este computador (fábrica)" : "outro aparelho da rede";
    const base = $("cfg-sobre-lista");
    if (base) base.innerHTML = linha("Versão", esc(a.versao || "—")) + linha("Aberto por", aberto) + linha("Setor na tela", esc((N.setorAtual && N.setorAtual.nome) || "—"));
    let html = linha("Servidor no ar há", noAr) + linha("Iniciado em", quando(a.iniciadoEm));
    if (c) html += linha("Computador", esc(c.nome)) + linha("Sistema", esc(c.sistema)) + linha("Python", esc(c.python));
    alvo.innerHTML = html;
  }

  function renderBackup(r) {
    const alvo = $("cfg-sis-backup-corpo");
    if (!alvo) return;
    const b = r.backup || {};
    if (alvo.contains(document.activeElement) && document.activeElement.id === "sis-bk-pasta") return; // digitando a pasta
    const estado = b.integridade_falhou ? selo("Integridade falhou", "erro") : b.erro ? selo("Falhou", "erro")
      : b.atrasado ? selo("Atrasado", "aviso") : b.ultimo_backup ? selo("Em dia", "ok") : selo("Ainda não feito", "aviso");
    let html = `<div class="sis-topo">${estado}<span class="sis-grande">${b.ultimo_backup ? quando(b.ultimo_backup) : "—"}</span></div>`;
    if (b.integridade_falhou) html += `<div class="sis-erro"><b>O banco não passou na verificação de integridade.</b> Os backups anteriores foram mantidos — não apague nem substitua nada e chame o suporte.<br>${esc(b.integridade)}</div>`;
    else if (b.erro) html += `<div class="sis-erro">${esc(b.erro)}${b.falhas_seguidas > 1 ? ` · ${numero(b.falhas_seguidas)} tentativas seguidas` : ""}</div>`;
    const local = !!r.computador && r.app && r.app.modo !== "nuvem"; // ações só no próprio computador da fábrica
    html += `<div class="cfg-lista">` +
      linha("Integridade", b.integridade === "ok" ? `conferida${b.integridade_em ? " em " + quando(b.integridade_em) : ""}` : b.integridade_falhou ? "falhou" : "—") +
      linha("Cópias guardadas", `${numero(b.quantidade)}${b.quantidade ? ` · ${bytes(b.bytes)}` : ""}`) +
      linha("Guarda", `${b.diarios || 14} diárias + ${b.mensais || 12} mensais`) +
      (b.maisAntigo ? linha("Mais antiga", esc(b.maisAntigo)) : "") +
      (r.computador ? linha("Pasta", `<span class="sis-pasta" title="${esc(r.computador.pastaBackup)}">${esc(r.computador.pastaBackup)}</span>`) : "") +
      (b.pasta_extra ? linha("Cópia extra", `<span class="sis-pasta" title="${esc(b.pasta_extra)}">${esc(b.pasta_extra)}</span>${b.erro_extra ? " · falhou" : ""}`) : "") +
      `</div>`;
    if (local) {
      const semExtra = !b.pasta_extra;
      html += (semExtra ? `<div class="sis-aviso-extra">Recomendado: uma <b>cópia extra</b> fora deste disco (outro HD, pen drive fixo, OneDrive ou pasta da rede) — protege se o computador estragar ou for perdido.</div>` : "") +
        `<label class="config-field sis-bk-campo">Pasta da cópia extra<input class="input" id="sis-bk-pasta" type="text" placeholder="ex.: D:\\Backup Painel" value="${esc(b.pasta_extra || "")}"></label>` +
        `<div class="sis-bk-botoes"><button class="btn" type="button" data-sis-bk="pasta">Salvar pasta</button>` +
        `<button class="btn primary" type="button" data-sis-bk="agora">Fazer backup agora</button></div>` +
        `<div class="cfg-nota" id="sis-bk-msg"></div>`;
    }
    html += `<div class="cfg-nota">O backup roda sozinho uma vez por dia (e confere de hora em hora); cada cópia passa pela verificação de integridade antes de substituir as antigas, que nunca são apagadas se ela falhar.</div>`;
    alvo.innerHTML = html;
  }

  async function acaoBackup(acao) {
    const msg = $("sis-bk-msg");
    const corpo = acao === "agora" ? { acao: "agora" } : { acao: "pasta_extra", pasta: ($("sis-bk-pasta") || {}).value || "" };
    const botoes = document.querySelectorAll("[data-sis-bk]");
    botoes.forEach((b) => { b.disabled = true; });
    if (msg) msg.textContent = acao === "agora" ? "Fazendo o backup…" : "Conferindo a pasta…";
    let texto = "", ok = false;
    try {
      const res = await fetch(N.CONTROLE_URL + "/backup", {
        method: "POST", headers: N.cabecalhosControle({ "Content-Type": "application/json" }), body: JSON.stringify(corpo),
      });
      const d = await res.json().catch(() => ({}));
      ok = res.ok && d.ok;
      texto = ok ? (acao === "agora" ? "Backup feito e conferido." : (corpo.pasta ? "Pasta salva — a cópia extra já foi feita lá." : "Cópia extra desligada."))
        : (d.erro || d.mensagem || (res.status === 403 ? "Só no painel aberto neste computador (endereço localhost)." : `Erro ${res.status}.`));
    } catch (e) { texto = "Sem resposta do servidor."; }
    await atualizar();
    const m = $("sis-bk-msg");
    if (m) { m.textContent = texto; m.style.color = ok ? "var(--good)" : "var(--critical)"; }
  }
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-sis-bk]");
    if (b && !b.disabled) acaoBackup(b.dataset.sisBk);
  });

  function renderSinc(r) {
    const alvo = $("cfg-sis-sinc-corpo");
    if (!alvo) return;
    const s = r.sincronizacao || {};
    let html = "";
    if (s.tipo === "nuvem") {
      const ok = s.estado === "conectado";
      html = `<div class="sis-topo">${ok ? selo("Recebendo", "ok") : selo("Sem envio recente", "aviso")}</div><div class="cfg-lista">` +
        linha("Última sincronização", s.ultima_sincronizacao ? `${quando(s.ultima_sincronizacao)} <small>${haQuanto(s.ultima_sincronizacao)}</small>` : "—") +
        linha("Fonte", s.fonte === "esp" ? "Coletor Coletivo direto" : s.fonte === "notebook" ? "computador da fábrica" : "—") +
        linha("Último contato do computador da fábrica", quando(s.ultimo_contato_notebook)) + `</div>`;
    } else {
      const h = s.historico || {};
      const nuvem = !s.servidor ? selo("Não configurado", "neutro") : s.erro ? selo("Com erro", "erro") : selo("Enviando", "ok");
      html = `<div class="sis-sub">Acesso remoto (VPS)</div><div class="sis-topo">${nuvem}${s.servidor ? `<span class="sis-mono">${esc(s.servidor)}</span>` : ""}</div>`;
      if (s.erro) html += `<div class="sis-erro">${esc(s.erro)}</div>`;
      html += `<div class="cfg-lista">` +
        linha("Último envio da configuração", s.ultimoEnvio ? `${quando(s.ultimoEnvio)} <small>${haQuanto(s.ultimoEnvio)}</small>` : "—") +
        linha("Último envio do histórico", h.ultimo_envio ? `${quando(h.ultimo_envio)} <small>${haQuanto(h.ultimo_envio)}</small>` : "—") +
        linha("Ciclos esperando envio", h.pendentes === null || h.pendentes === undefined ? "—" : numero(h.pendentes), h.pendentes > 0 ? "sis-atencao" : "") +
        (typeof h.total_nuvem === "number" ? linha("Ciclos na VPS", numero(h.total_nuvem)) : "") + `</div>`;
      const l = s.leitura || {};
      html += `<div class="sis-sub">Leitura do Coletor Coletivo</div><div class="cfg-lista">` +
        linha("Situação", l.rodando ? selo("Lendo", "ok") : selo("Pausada", "neutro")) +
        linha("Origem", l.modo === "wifi" ? "Wi-Fi" : l.modo === "serial" ? "Cabo USB" : esc(l.modo || "—")) + `</div>`;
    }
    alvo.innerHTML = html;
  }

  function renderBanco(r) {
    const alvo = $("cfg-sis-banco-corpo");
    if (!alvo) return;
    const b = r.banco || {}, d = r.disco;
    const livrePct = d && d.totalBytes ? Math.round((d.livreBytes / d.totalBytes) * 100) : null;
    const total = (b.porSetor || []).reduce((a, x) => a + (x.ciclos || 0), 0);
    const kpis = [
      ["Tamanho do banco", bytes(b.tamanhoBytes)],
      ["Ciclos registrados", numero(total)],
      ["Último ciclo", b.ultimoCicloEm ? `${quando(b.ultimoCicloEm)}` : "—"],
      ["Alterações na auditoria", numero(b.alteracoes)],
      ["Disco livre", d ? `${bytes(d.livreBytes)}${livrePct !== null ? ` <small>de ${bytes(d.totalBytes)}</small>` : ""}` : "—", livrePct !== null && livrePct < 10 ? "pouco" : ""],
    ].map(([k, v, cls]) => `<div class="sis-kpi${cls ? " " + cls : ""}"><span>${k}</span><strong>${v}</strong></div>`).join("");
    const linhas = (b.porSetor || []).map((x) =>
      `<tr><td>${esc(x.nome || x.setor)}</td><td class="num">${numero(x.maquinas)}</td><td class="num">${numero(x.ciclos)}</td><td>${dia(x.primeiroDia)}</td><td>${dia(x.ultimoDia)}</td></tr>`).join("");
    const tabela = linhas
      ? `<div class="sis-tabela-wrap"><table class="sis-tabela"><thead><tr><th>Setor</th><th class="num">Máquinas com produção</th><th class="num">Ciclos</th><th>Primeiro dia</th><th>Último dia</th></tr></thead><tbody>${linhas}</tbody></table></div>`
      : `<div class="cfg-nota">Nenhum ciclo registrado ainda.</div>`;
    const pasta = r.computador ? `<div class="cfg-nota">Pasta dos dados: <span class="sis-mono">${esc(r.computador.pastaDados)}</span></div>` : "";
    alvo.innerHTML = `<div class="sis-kpis">${kpis}</div>${tabela}${pasta}`;
  }

  function renderColetores(r) {
    const alvo = $("cfg-sis-coletores-corpo");
    if (!alvo) return;
    const c = r.coletores || {}, st = r.setores || {};
    const chips = [
      ["Em uso", c.ativo, "ok"], ["Novos", c.novo, c.novo ? "aviso" : "neutro"], ["Reserva", c.reserva, "neutro"],
      ["Bloqueados", c.bloqueado, "neutro"], ["Sem sinal", c.semSinal, c.semSinal ? "erro" : "neutro"],
    ].map(([k, v, t]) => `<div class="sis-cont ${t}"><strong>${numero(v || 0)}</strong><span>${k}</span></div>`).join("");
    alvo.innerHTML = `<div class="sis-conts">${chips}</div><div class="cfg-lista">` +
      linha("Coletores", `${numero(c.total)} <small>(${numero(c.individuais)} individuais · ${numero(c.coletivos)} ${c.coletivos === 1 ? "coletivo" : "coletivos"})</small>`) +
      linha("Setores", `${numero(st.ativos)} ativos de ${numero(st.total)}`) +
      linha("Máquinas cadastradas", numero(st.maquinas)) +
      (r.app && r.app.modo !== "nuvem" ? linha("Firmware para atualizar pelo Wi-Fi", c.firmwareDisponivel ? `<span class="sis-mono">${esc(c.firmwareDisponivel)}</span>` : "nenhum enviado") : "") +
      `</div>`;
  }

  async function atualizar() {
    if (!N.servidorOnline && ultimo === null) {
      ["cfg-sis-backup-corpo", "cfg-sis-sinc-corpo", "cfg-sis-banco-corpo", "cfg-sis-coletores-corpo"].forEach((id) => {
        const el = $(id); if (el) el.innerHTML = `<div class="cfg-nota">Disponível com o aplicativo do painel aberto.</div>`;
      });
    }
    let r = null;
    try {
      const res = await fetch(N.CONTROLE_URL + "/sistema", { cache: "no-store", headers: N.cabecalhosControle() });
      if (res.ok) r = await res.json();
    } catch (e) { r = null; }
    if (!r) return;
    ultimo = r;
    renderSobre(r); renderBackup(r); renderSinc(r); renderBanco(r); renderColetores(r);
  }

  function visivel() { const c = $("cfg-sis-banco"); return !!(c && c.offsetParent); }
  function vigiar() {
    if (timer) return;
    timer = setInterval(() => { if (!document.hidden && visivel()) atualizar(); }, 30000);
  }
  // ao abrir a aba Sistema, atualiza na hora
  document.addEventListener("click", (ev) => {
    if (ev.target.closest('#cfg-abas [data-cfg-aba="sistema"]')) setTimeout(atualizar, 0);
  });

  const seletor = $("sector-select");
  if (seletor) seletor.addEventListener("change", () => { if (visivel()) atualizar(); });

  window.PainelSistema = { atualizar };
  vigiar();
  atualizar();
})();
