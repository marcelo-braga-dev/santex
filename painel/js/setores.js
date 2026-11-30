/*
 * Painel 2.0 - setores: seletor no cabecalho e cadastro (Configuracoes ->
 * Producao -> Setores). Usa o que o index.html expoe em window.PainelNucleo.
 *
 * - Ao abrir: GET /setores. O setor inicial e o do endereco (?setor=), senao
 *   o ultimo escolhido neste aparelho, senao o padrao do servidor (o
 *   primeiro ativo).
 * - Trocar no seletor lembra a escolha neste aparelho e poe ?setor= no
 *   endereco (para mandar o link).
 * - Cadastro: criar, renomear, mudar a ordem, desativar/reativar, apagar
 *   (so setor sem maquinas nem producao) e acrescentar maquinas. Quem nao
 *   pode editar (VPS sem a senha de edicao, aparelho sem PIN) so ve a lista.
 * - 2.0.0-alfa.3: aba propria "Setores e maquinas". Clicar num setor abre as
 *   maquinas dele logo abaixo: nome, producao por hora (m/h) e o coletor
 *   ligado a cada uma (Coletor Central: a entrada; Coletor Individual: o
 *   aparelho adotado). Salvar grava so as maquinas que mudaram (POST /config).
 *   Tambem: a meta de rendimento do setor, "+ Maquina" e "Remover" (a
 *   maquina sai do setor, o historico fica guardado; nao vale no Coletor
 *   Central, cujas entradas sao fixas, nem com Coletor Individual em uso).
 */
(function () {
  "use strict";
  const N = window.PainelNucleo;
  if (!N) return; // index.html antigo
  const CHAVE_LOCAL = "painel_setor";
  const NOME_TIPO = { multi: "Coletor Central (várias máquinas num ESP32)", unitario: "Coletor Individual (um ESP32 por máquina)" };
  const esc = N.escaparHtml;
  let estado = null; // resposta do GET /setores
  let editando = null; // slug do setor sendo renomeado
  let ocupado = false;
  let aberto = null; // slug do setor com as maquinas abertas
  let maquinasAbertas = null; // {"1": {nome, metrosPorMin}} do setor aberto (null = carregando)
  let coletores = []; // GET /dispositivos (para mostrar o coletor de cada maquina)
  let configAberta = null; // GET /config do setor aberto (meta, maquinas removidas)
  let editorSujo = false; // algo digitado e ainda nao salvo: os redesenhos automaticos esperam

  function $(id) { return document.getElementById(id); }

  async function buscarSetores() {
    try {
      const res = await fetch(N.CONTROLE_URL + "/setores", { cache: "no-store", headers: N.cabecalhosControle() });
      if (!res.ok) return null;
      return await res.json();
    } catch (e) { return null; } // sem servidor (arquivo local): fica o setor padrao
  }

  function aplicarEstado(dados) {
    if (!dados || !Array.isArray(dados.setores)) return;
    estado = dados;
    N.definirSetores(dados.setores);
    const atual = dados.setores.find((s) => s.setor === N.setorAtual.id);
    if (!atual) N.selecionarSetor(dados.padrao); // o setor aberto foi apagado
    renderCartao();
  }

  function setorDoEndereco() {
    try { return new URLSearchParams(location.search).get("setor") || ""; } catch (e) { return ""; }
  }

  function lembrar(slug) {
    N.gravarLocal(CHAVE_LOCAL, slug);
    if (!history.replaceState) return;
    try {
      const url = new URL(location.href);
      if (slug === estado?.padrao) url.searchParams.delete("setor"); else url.searchParams.set("setor", slug);
      history.replaceState(null, "", url.pathname + url.search + url.hash);
    } catch (e) { /* ok */ }
  }

  async function iniciar() {
    const dados = await buscarSetores();
    if (!dados) { renderCartao(); return; }
    aplicarEstado(dados);
    const existe = (slug) => dados.setores.find((s) => s.setor === slug);
    const doEndereco = setorDoEndereco();
    const lembrado = N.lerLocal(CHAVE_LOCAL, "");
    // pelo endereco abre ate um setor desativado (historico); o lembrado so se ativo
    let alvo = existe(doEndereco) ? doEndereco : "";
    if (!alvo && existe(lembrado) && existe(lembrado).ativo) alvo = lembrado;
    if (!alvo) alvo = dados.padrao;
    if (alvo && alvo !== N.setorAtual.id) N.selecionarSetor(alvo);
  }

  // --- cartao "Setores" ------------------------------------------------------

  function botao(acao, slug, texto, op) {
    op = op || {};
    return `<button class="btn small${op.primario ? " primary" : ""}" type="button" data-st="${acao}" data-slug="${esc(slug)}"` +
      `${op.numero ? ` data-numero="${op.numero}"` : ""}` +
      `${op.desativado ? " disabled" : ""}${op.titulo ? ` title="${esc(op.titulo)}"` : ""}>${texto}</button>`;
  }

  let ultimoHtml = "";
  function desenhar(corpo, html) {
    // so redesenha se mudou: o cartao e chamado a cada consulta de permissao
    // e nao pode apagar o que a pessoa esta digitando
    if (html === ultimoHtml && corpo.innerHTML) return;
    // algo digitado nas maquinas e nao salvo: nao apaga (desenha depois de salvar/fechar)
    if (editorSujo) return;
    ultimoHtml = html;
    corpo.innerHTML = html;
    if (editando) { const c = $("st-renomear"); if (c) { c.focus(); c.select(); } }
  }

  // --- maquinas do setor aberto ---------------------------------------------

  function etiquetaColetor(id) {
    return /^esp-[0-9A-F]{12}$/.test(id) ? "CI-" + id.slice(-6) : "CC-" + String(id).split("-").pop().slice(-6);
  }

  function coletorDa(s, numero) {
    const ativos = coletores.filter((d) => d.situacao === "ativo" && d.setor === s.setor);
    const individual = ativos.find((d) => d.perfil === "unitario" && Number(d.maquina) === numero);
    const central = ativos.find((d) => d.perfil === "multi");
    const d = individual || central;
    if (!d) return { texto: "sem coletor", semSinal: false };
    const nome = individual ? `Coletor Individual ${etiquetaColetor(d.dispositivo)}${d.apelido ? " · " + d.apelido : ""}`
      : `Coletor Central ${etiquetaColetor(d.dispositivo)} · entrada ${numero}`;
    return { texto: nome + (d.semSinal ? " · sem sinal" : ""), semSinal: !!d.semSinal };
  }

  function numerosDasMaquinas(s) {
    const nums = Object.keys(maquinasAbertas || {}).map(Number).filter((n) => n >= 1 && n <= 64);
    if (s.setor === N.SETOR_LEGADO) for (let n = 1; n <= 4; n++) if (!nums.includes(n)) nums.push(n);
    return nums.sort((a, b) => a - b);
  }

  function editorMaquinas(s, pode) {
    if (!maquinasAbertas) return `<div class="stm"><div class="cfg-nota">Carregando as máquinas…</div></div>`;
    const nums = numerosDasMaquinas(s);
    const linhas = nums.map((n) => {
      const m = maquinasAbertas[n] || {};
      const nome = m.nome || `Máquina ${n}`;
      const mh = Number(m.metrosPorMin) > 0 ? Math.round(Number(m.metrosPorMin) * 60 * 100) / 100 : "";
      const c = coletorDa(s, n);
      const campoNome = pode ? `<input class="input" id="stm-nome-${n}" maxlength="40" value="${esc(nome)}" aria-label="Nome da máquina ${n}" />` : esc(nome);
      const campoTaxa = pode ? `<input class="input" id="stm-taxa-${n}" type="number" min="0" step="any" value="${mh}" placeholder="sem taxa" aria-label="Produção por hora da máquina ${n}" />`
        : (mh ? `${mh} m/h` : "sem taxa");
      const remover = pode && s.tipoColeta !== "multi"
        ? botao("remover-maquina", s.setor, "Remover", { titulo: `Tirar a máquina ${n} do setor (o histórico fica guardado)`, numero: n }) : "";
      return `<span class="stm-num">${n}</span><span>${campoNome}</span><span>${campoTaxa}</span>` +
        `<span class="stm-coletor stm-col-coletor${c.semSinal ? " semsinal" : ""}">${esc(c.texto)}</span><span>${remover}</span>`;
    }).join("");
    const vazio = nums.length ? "" : `<div class="cfg-nota">Nenhuma máquina cadastrada neste setor${s.tipoColeta === "unitario" ? " — ao adotar um Coletor Individual numa máquina, ela é cadastrada sozinha" : ""}.</div>`;
    const acoesEd = pode
      ? (s.setor !== N.SETOR_LEGADO ? botao("maquina-ed", s.setor, "+ Máquina") : "") + botao("salvar-maquinas", s.setor, "Salvar máquinas", { primario: true })
      : "";
    const metaSalva = Number(configAberta && configAberta.metaPctDia);
    const metaValor = metaSalva > 0 && metaSalva <= 100 ? metaSalva : "";
    const meta = pode
      ? `<label class="config-field">Meta de rendimento (%)<input class="input" id="stm-meta" type="number" min="1" max="100" step="0.1" value="${metaValor}" placeholder="${N.META_PCT_PADRAO || ""} (padrão)" /></label>`
      : `<span class="stm-coletor">Meta de rendimento: ${metaValor || N.META_PCT_PADRAO || "—"}%</span>`;
    const removidas = (configAberta && configAberta.maquinasRemovidas) || [];
    const notaRem = removidas.length ? `<div class="cfg-nota">Removidas deste setor (histórico guardado): ${removidas.map((n) => "nº " + n).join(", ")}.</div>` : "";
    return `<div class="stm"><div class="stm-titulo">Máquinas de ${esc(s.nome)}</div>` +
      (nums.length ? `<div class="stm-tabela"><span class="stm-cab">Nº</span><span class="stm-cab">Nome</span><span class="stm-cab">Produção (m/h)</span><span class="stm-cab stm-col-coletor">Coletor</span><span></span>${linhas}</div>` : "") +
      vazio + notaRem + `<div class="stm-acoes"><div class="stm-meta">${meta}</div>${acoesEd}</div></div>`;
  }

  async function carregarMaquinasAbertas() {
    const slug = aberto;
    if (!slug) return;
    try {
      const [cfg, disp] = await Promise.all([
        fetch(N.CONTROLE_URL + "/config?setor=" + encodeURIComponent(slug), { cache: "no-store", headers: N.cabecalhosControle() }).then((r) => (r.ok ? r.json() : null)),
        fetch(N.CONTROLE_URL + "/dispositivos", { cache: "no-store", headers: N.cabecalhosControle() }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]);
      if (aberto !== slug) return; // fechou ou trocou enquanto carregava
      maquinasAbertas = (cfg && cfg.maquinas) || {};
      configAberta = cfg || {};
      coletores = (disp && disp.dispositivos) || [];
    } catch (e) {
      if (aberto !== slug) return;
      maquinasAbertas = {};
      erro("Não foi possível carregar as máquinas.");
    }
    renderCartao();
  }

  async function salvarMaquinas(s) {
    const mudadas = {};
    for (const n of numerosDasMaquinas(s)) {
      const campoNome = $(`stm-nome-${n}`), campoTaxa = $(`stm-taxa-${n}`);
      if (!campoNome || !campoTaxa) continue;
      const nome = campoNome.value.trim();
      const textoTaxa = String(campoTaxa.value).replace(",", ".").trim();
      const mh = textoTaxa === "" ? 0 : Number(textoTaxa);
      if (!nome) { erro(`Informe o nome da máquina ${n}.`); campoNome.focus(); return; }
      if (!(mh >= 0) || mh > 6000000) { erro(`Produção por hora inválida na máquina ${n}.`); campoTaxa.focus(); return; }
      const antes = maquinasAbertas[n] || {};
      const mpm = Math.round((mh / 60) * 10000) / 10000;
      if (nome !== (antes.nome || `Máquina ${n}`) || Math.abs(mpm - (Number(antes.metrosPorMin) || 0)) > 1e-6 || !maquinasAbertas[n]) {
        mudadas[n] = { nome, metrosPorMin: mpm };
      }
    }
    const corpo = { setor: s.setor, maquinas: mudadas };
    const campoMeta = $("stm-meta");
    if (campoMeta && String(campoMeta.value).trim() !== "") {
      const meta = Number(String(campoMeta.value).replace(",", "."));
      if (!(meta > 0 && meta <= 100)) { erro("Meta de rendimento: de 1 a 100%."); campoMeta.focus(); return; }
      if (Math.abs(meta - (Number(configAberta && configAberta.metaPctDia) || 0)) > 1e-6) corpo.metaPctDia = Math.round(meta * 10) / 10;
    }
    if (!Object.keys(mudadas).length && corpo.metaPctDia === undefined) { editorSujo = false; erro(""); N.avisoFlutuante("Nada mudou."); return; }
    let res;
    try { res = await N.postControle("/config", corpo); } catch (e) {
      erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível.");
      return;
    }
    if (!res.ok) { erro("Não foi possível salvar as máquinas."); return; }
    erro("");
    editorSujo = false;
    N.avisoFlutuante(`Máquinas de ${s.nome} salvas.`);
    if (s.setor === N.setorAtual.id) N.recarregarConfig(); // a tela do setor aberto acompanha
    maquinasAbertas = null;
    ultimoHtml = "";
    await carregarMaquinasAbertas();
    const d = await buscarSetores();
    if (d) aplicarEstado(d);
  }

  function renderCartao() {
    const corpo = $("cfg-setores-corpo");
    if (!corpo) return;
    if (!estado) {
      desenhar(corpo, `<div class="cfg-nota">${N.servidorOnline ? "Carregando…" : "Disponível com o aplicativo do painel aberto."}</div>`);
      return;
    }
    const pode = N.podeEditar;
    const lista = estado.setores;
    const ativos = lista.filter((s) => s.ativo).length;
    const linhas = lista.map((s, i) => {
      // o setor legado sempre mostra as 4 maquinas do ESP32 multi, configuradas ou nao
      const qtd = s.setor === N.SETOR_LEGADO ? Math.max(4, s.maquinas || 0) : s.maquinas || 0;
      const info = [NOME_TIPO[s.tipoColeta] || s.tipoColeta,
        qtd ? `${qtd} máquina${qtd > 1 ? "s" : ""}` : "sem máquinas"].join(" · ");
      if (pode && editando === s.setor) {
        return `<div class="st-linha"><input class="input" id="st-renomear" maxlength="40" value="${esc(s.nome)}" aria-label="Novo nome do setor" />` +
          `<span class="st-acoes">${botao("salvar-nome", s.setor, "Salvar", { primario: true })}${botao("cancelar", s.setor, "Cancelar")}</span></div>`;
      }
      let acoes = "";
      if (pode) {
        acoes += botao("subir", s.setor, "↑", { desativado: i === 0, titulo: "Subir na lista" });
        acoes += botao("descer", s.setor, "↓", { desativado: i === lista.length - 1, titulo: "Descer na lista" });
        acoes += botao("renomear", s.setor, "Renomear");
        acoes += s.ativo
          ? botao("desativar", s.setor, "Desativar", ativos <= 1 ? { desativado: true, titulo: "Precisa ficar ao menos um setor ativo" } : {})
          : botao("reativar", s.setor, "Reativar");
        if (!s.temDados && lista.length > 1) acoes += botao("apagar", s.setor, "Apagar");
      }
      const selos = (s.setor === N.setorAtual.id ? `<span class="st-selo">na tela</span>` : "") +
        (s.ativo ? "" : `<span class="st-selo off">desativado</span>`);
      const estaAberto = aberto === s.setor;
      acoes = botao("abrir", s.setor, estaAberto ? "Fechar máquinas" : "Máquinas") + acoes;
      return `<div class="st-linha${s.ativo ? "" : " inativo"}${estaAberto ? " aberto" : ""}">` +
        `<button class="st-nome-btn" type="button" data-st="abrir" data-slug="${esc(s.setor)}" aria-expanded="${estaAberto}" title="Abrir as máquinas deste setor">` +
        `<span class="st-seta">▶</span>${esc(s.nome)}</button>${selos}` +
        `<span class="st-info">${esc(info)}</span><span class="st-acoes">${acoes}</span></div>` +
        (estaAberto ? editorMaquinas(s, pode) : "");
    }).join("");
    const novo = pode ? `
      <div class="st-novo">
        <label class="config-field">Novo setor<input class="input" id="st-nome" maxlength="40" placeholder="Ex.: Costura" /></label>
        <label class="config-field">Coleta<select class="select" id="st-tipo">
          <option value="unitario">${NOME_TIPO.unitario}</option><option value="multi">${NOME_TIPO.multi}</option></select></label>
        <label class="config-field">Máquinas<input class="input" id="st-qtd" type="number" min="0" max="64" step="1" value="0" /></label>
      </div>
      <div class="cfg-acoes-dir"><button class="btn primary" type="button" data-st="criar">Criar setor</button></div>` : "";
    const nota = pode
      ? "Desativar tira o setor do seletor, mas o histórico continua nos relatórios. Só dá para apagar setor sem máquinas e sem produção. O nome pode mudar à vontade: o identificador interno, gravado em cada ciclo, não muda."
      : (N.modoNuvem ? "Somente leitura: para alterar os setores, entre com a senha de edição." : "Somente leitura: altere no computador do painel (ou com o PIN).");
    desenhar(corpo, `<div class="st-lista">${linhas}</div>${novo}<div class="st-erro" id="st-erro" role="alert"></div><div class="cfg-nota">${nota}</div>`);
  }

  function erro(texto) { const e = $("st-erro"); if (e) e.textContent = texto || ""; }

  async function enviar(corpo) {
    let res, dados;
    try {
      res = await N.postControle("/setores", corpo);
      dados = await res.json().catch(() => ({}));
    } catch (e) {
      erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível.");
      return null;
    }
    if (!res.ok || !dados.ok) { erro(dados.erro || dados.mensagem || "Não foi possível salvar."); return null; }
    erro("");
    return dados;
  }

  async function maquinasDoSetor(slug) {
    const res = await fetch(N.CONTROLE_URL + "/config?setor=" + encodeURIComponent(slug), { cache: "no-store" });
    if (!res.ok) throw new Error("config");
    const j = await res.json();
    // as removidas contam: o numero delas nao e reaproveitado (o historico continua nelas)
    return Object.keys(j.maquinas || {}).map(Number).concat(j.maquinasRemovidas || []).filter((n) => n >= 1 && n <= 64);
  }

  async function acrescentarMaquinas(slug, quantas) {
    const existentes = await maquinasDoSetor(slug);
    let proxima = existentes.length ? Math.max(...existentes) + 1 : 1;
    const maquinas = {};
    for (let i = 0; i < quantas && proxima <= 64; i++, proxima++) maquinas[proxima] = { nome: `Máquina ${proxima}`, metrosPorMin: 0 };
    if (!Object.keys(maquinas).length) { erro("Limite de 64 máquinas por setor."); return false; }
    const res = await N.postControle("/config", { setor: slug, maquinas });
    if (!res.ok) { erro("Não foi possível cadastrar as máquinas."); return false; }
    if (slug === N.setorAtual.id) N.recarregarConfig(); // a tela do setor aberto ganha os cartoes novos
    return true;
  }

  async function mover(slug, delta) {
    const lista = estado.setores.slice();
    const i = lista.findIndex((s) => s.setor === slug), j = i + delta;
    if (i < 0 || j < 0 || j >= lista.length) return;
    [lista[i], lista[j]] = [lista[j], lista[i]];
    // renumera so os que mudaram (cada um vira uma alteracao sincronizada)
    let ultimo = null;
    for (let k = 0; k < lista.length; k++) {
      if (lista[k].ordem !== k) { ultimo = await enviar({ acao: "editar", setor: lista[k].setor, ordem: k }); if (!ultimo) break; }
    }
    if (ultimo) aplicarEstado(ultimo);
  }

  async function acao(tipo, slug, numero) {
    const s = estado && estado.setores.find((x) => x.setor === slug);
    if (tipo === "criar") {
      const nome = ($("st-nome").value || "").trim();
      const qtd = Math.max(0, Math.min(64, Math.round(Number($("st-qtd").value) || 0)));
      if (!nome) { erro("Informe o nome do setor."); $("st-nome").focus(); return; }
      const r = await enviar({ acao: "criar", nome, tipoColeta: $("st-tipo").value });
      if (!r) return;
      if (qtd) await acrescentarMaquinas(r.setor.setor, qtd);
      aplicarEstado((await buscarSetores()) || r);
      N.avisoFlutuante(`Setor “${r.setor.nome}” criado.`);
      return;
    }
    if (!s) return;
    if (tipo === "abrir") {
      if (editorSujo && !confirm("Há alterações nas máquinas que não foram salvas. Descartar?")) return;
      editorSujo = false;
      aberto = aberto === slug ? null : slug;
      maquinasAbertas = null;
      configAberta = null;
      erro("");
      renderCartao();
      if (aberto) await carregarMaquinasAbertas();
      return;
    }
    if (tipo === "salvar-maquinas") { await salvarMaquinas(s); return; }
    if (tipo === "remover-maquina") {
      const n = Number(numero);
      const nome = (maquinasAbertas && maquinasAbertas[n] && maquinasAbertas[n].nome) || `Máquina ${n}`;
      if (!confirm(`Remover “${nome}” (nº ${n}) de ${s.nome}?\n\nEla sai da tela e dos relatórios deste setor, mas o histórico de produção fica guardado. Adicionar de novo o nº ${n} traz tudo de volta.`)) return;
      let res, dados;
      try {
        res = await N.postControle("/config", { setor: slug, removerMaquinas: [n] });
        dados = await res.json().catch(() => ({}));
      } catch (e) { erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível."); return; }
      if (!res.ok) { erro(dados.erro || "Não foi possível remover."); return; }
      // servidor anterior a 2.0.0-alfa.3 responde "ok" sem remover nada
      if (!Array.isArray(dados.maquinasRemovidas) || !dados.maquinasRemovidas.includes(n)) {
        erro("O servidor deste painel ainda não sabe remover máquinas: atualize o aplicativo (e a VPS) para a versão 2.0.0-alfa.3 ou mais nova.");
        return;
      }
      editorSujo = false;
      N.avisoFlutuante(`“${nome}” removida de ${s.nome}.`);
      if (slug === N.setorAtual.id) N.recarregarConfig();
      maquinasAbertas = null;
      ultimoHtml = "";
      renderCartao();
      await carregarMaquinasAbertas();
      aplicarEstado(await buscarSetores());
      return;
    }
    if (tipo === "maquina-ed") {
      try {
        if (editorSujo && !confirm("Há alterações nas máquinas que não foram salvas. Descartar e acrescentar uma máquina?")) return;
        if (await acrescentarMaquinas(slug, 1)) { editorSujo = false; maquinasAbertas = null; renderCartao(); await carregarMaquinasAbertas(); aplicarEstado(await buscarSetores()); }
      } catch (e) { erro("Servidor indisponível."); }
      return;
    }
    if (tipo === "renomear") { editando = slug; renderCartao(); return; }
    if (tipo === "cancelar") { editando = null; renderCartao(); return; }
    if (tipo === "salvar-nome") {
      const nome = ($("st-renomear").value || "").trim();
      if (!nome) { erro("Informe o nome do setor."); return; }
      if (nome === s.nome) { editando = null; renderCartao(); return; }
      const r = await enviar({ acao: "editar", setor: slug, nome });
      if (r) { editando = null; aplicarEstado(r); }
      return;
    }
    if (tipo === "subir" || tipo === "descer") { await mover(slug, tipo === "subir" ? -1 : 1); return; }
    if (tipo === "desativar" || tipo === "reativar") {
      if (tipo === "desativar" && !confirm(`Desativar o setor “${s.nome}”?\n\nEle sai do seletor, mas o histórico continua nos relatórios. Dá para reativar depois.`)) return;
      const r = await enviar({ acao: "editar", setor: slug, ativo: tipo === "reativar" });
      if (r) aplicarEstado(r);
      return;
    }
    if (tipo === "apagar") {
      if (!confirm(`Apagar o setor “${s.nome}”?\n\nEle não tem máquinas nem produção. Os turnos e o calendário dele também são apagados.`)) return;
      const r = await enviar({ acao: "apagar", setor: slug });
      if (r) aplicarEstado(r);
    }
  }

  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("#cfg-setores-corpo [data-st]");
    if (!b || b.disabled || ocupado) return;
    ocupado = true;
    try { await acao(b.dataset.st, b.dataset.slug, b.dataset.numero); } finally { ocupado = false; }
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter") return;
    if (ev.target.id === "st-renomear") document.querySelector('#cfg-setores-corpo [data-st="salvar-nome"]')?.click();
    else if (/^stm-(nome|taxa)-\d+$/.test(ev.target.id)) document.querySelector('#cfg-setores-corpo [data-st="salvar-maquinas"]')?.click();
    else if (ev.target.id === "st-nome") document.querySelector('#cfg-setores-corpo [data-st="criar"]')?.click();
  });
  document.addEventListener("input", (ev) => {
    if (ev.target.closest && ev.target.closest("#cfg-setores-corpo .stm")) editorSujo = true;
  });
  const seletor = $("sector-select");
  if (seletor) seletor.addEventListener("change", (ev) => { lembrar(ev.target.value); renderCartao(); });

  window.PainelSetores = {
    renderCartao,
    async recarregar() { const d = await buscarSetores(); if (d) aplicarEstado(d); else renderCartao(); },
  };
  iniciar();
})();
