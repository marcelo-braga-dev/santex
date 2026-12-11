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
 *   ligado a cada uma (Coletor Coletivo: a entrada; Coletor Individual: o
 *   aparelho adotado). Salvar grava so as maquinas que mudaram (POST /config).
 *   Tambem: a meta de rendimento do setor, "+ Maquina" e "Remover" (a
 *   maquina sai do setor, o historico fica guardado; nao vale no Coletor
 *   Coletivo, cujas entradas sao fixas, nem com Coletor Individual em uso).
 */
(function () {
  "use strict";
  const N = window.PainelNucleo;
  if (!N) return; // index.html antigo
  const CHAVE_LOCAL = "painel_setor";
  const NOME_TIPO = { multi: "Coletor Coletivo (várias máquinas num ESP32)", unitario: "Coletor Individual (um ESP32 por máquina)" };
  const NOME_TIPO_CURTO = { multi: "Coletor Coletivo", unitario: "Coletor Individual" };
  const NOVO = "+novo"; // "setor" aberto = formulario de novo setor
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

  // 2.0.0-alfa.22: CI-XXX (3 digitos) no painel; 6 se outro coletor terminar igual
  const caudaId = (id) => (/^esp-[0-9A-F]{12}$/.test(id) ? id.slice(4) : String(id).split("-").pop()).toUpperCase();
  const prefixoId = (id) => (/^esp-[0-9A-F]{12}$/.test(id) ? "CI-" : "CC-");
  function etiquetaColetor(id) {
    const cauda = caudaId(id), curta = cauda.slice(-3);
    const repetida = coletores.some((x) => x.dispositivo !== id && prefixoId(x.dispositivo) === prefixoId(id) && caudaId(x.dispositivo).slice(-3) === curta);
    return prefixoId(id) + (repetida ? cauda.slice(-6) : curta);
  }

  // Coletor ligado a maquina: {texto (dica completa), curto (etiqueta), estado: ok|semsinal|vazio}
  function coletorDa(s, numero) {
    const ativos = coletores.filter((d) => d.situacao === "ativo" && d.setor === s.setor);
    const individual = ativos.find((d) => d.perfil === "unitario" && Number(d.maquina) === numero);
    const coletivo = ativos.find((d) => d.perfil === "multi");
    const d = individual || coletivo;
    if (!d) return { texto: "Nenhum coletor nesta máquina", curto: "sem coletor", estado: "vazio" };
    // 2.0.0-alfa.21: o coletor e chamado pelo Nome; a etiqueta fica na dica e na busca
    const etq = etiquetaColetor(d.dispositivo);
    const chamado = d.apelido || etq;
    const nome = individual ? `Coletor ${chamado}${d.apelido ? ` · etiqueta da placa ${etq}` : " (sem nome: dê um nome em Máquinas → Coletores)"}`
      : `Coletor Coletivo ${chamado} · entrada ${numero}`;
    const curto = individual ? (d.apelido || `sem nome · ${etq}`) : `${chamado} · ent. ${numero}`;
    return { texto: nome + (d.semSinal ? " · sem sinal" : ""), curto, etiqueta: etq, temNome: !!d.apelido, estado: d.semSinal ? "semsinal" : "ok" };
  }

  function numerosDasMaquinas(s) {
    const nums = Object.keys(maquinasAbertas || {}).map(Number).filter((n) => n >= 1 && n <= 64);
    if (s.setor === N.SETOR_LEGADO) for (let n = 1; n <= 4; n++) if (!nums.includes(n)) nums.push(n);
    return nums.sort((a, b) => a - b);
  }

  const ICO_LIXO = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 002 2h6a2 2 0 002-2l1-12M9 7V4h6v3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const ICO_BUSCA = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="6.5" stroke="currentColor" stroke-width="1.9"/><path d="M16 16l4.5 4.5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>';

  // Detalhe do setor escolhido: resumo, meta, busca e a tabela das maquinas
  function editorMaquinas(s, pode) {
    if (!maquinasAbertas) return `<div class="stm"><div class="cfg-nota">Carregando as máquinas…</div></div>`;
    const nums = numerosDasMaquinas(s);
    let comColetor = 0, semSinal = 0;
    const linhas = nums.map((n) => {
      const m = maquinasAbertas[n] || {};
      const nome = m.nome || `Máquina ${n}`;
      const mh = Number(m.metrosPorMin) > 0 ? Math.round(Number(m.metrosPorMin) * 60 * 100) / 100 : "";
      const c = coletorDa(s, n);
      if (c.estado !== "vazio") comColetor++;
      if (c.estado === "semsinal") semSinal++;
      const campoNome = pode ? `<input class="input" id="stm-nome-${n}" maxlength="40" value="${esc(nome)}" aria-label="Nome da máquina ${n}" />` : `<span class="stm-txt">${esc(nome)}</span>`;
      // 2.0.0-alfa.11: linha / celula (agrupa os cartoes da Visao geral)
      const campoGrupo = pode
        ? `<input class="input" id="stm-grupo-${n}" maxlength="30" list="stm-grupos" value="${esc(m.grupo || "")}" placeholder="—" aria-label="Linha ou célula da máquina ${n}" />`
        : `<span class="stm-txt">${esc(m.grupo || "—")}</span>`;
      const campoTaxa = pode
        ? `<span class="stm-taxa"><input class="input" id="stm-taxa-${n}" type="number" min="0" step="any" value="${mh}" placeholder="—" aria-label="Produção por hora da máquina ${n}" /><small>m/h</small></span>`
        : `<span class="stm-txt mono">${mh ? `${mh} m/h` : "—"}</span>`;
      const remover = pode && s.tipoColeta !== "multi"
        ? `<button class="stm-remover" type="button" data-st="remover-maquina" data-slug="${esc(s.setor)}" data-numero="${n}" title="Tirar a máquina ${n} do setor (o histórico fica guardado)" aria-label="Remover máquina ${n}">${ICO_LIXO}</button>` : "";
      // 2.2.1: numero da maquina na linha de producao - so visual (o id n nunca muda)
      const idTxt = String(n).padStart(2, "0");
      const campoNumero = pode
        ? `<input class="input stm-num-in" id="stm-numero-${n}" maxlength="8" value="${esc(m.numero || "")}" placeholder="${idTxt}" title="Número da máquina na linha de produção (só para mostrar e organizar). Vazio = ${idTxt}. O cadastro interno continua sendo a máquina ${n}." aria-label="Número na linha da máquina ${n}" />`
        : `<span class="stm-num" title="Cadastro interno: máquina ${n}">${esc(m.numero || idTxt)}</span>`;
      return `<div class="stm-linha" data-busca="${esc((n + " " + (m.numero || "") + " " + nome + " " + (m.grupo || "") + " " + c.curto + " " + (c.etiqueta || "")).toLowerCase())}">` +
        `${campoNumero}${campoNome}${campoGrupo}${campoTaxa}` +
        `<span class="stm-col ${c.estado}" data-n="${n}" title="${esc(c.texto)}"><i></i>${esc(c.curto)}</span><span class="stm-fim">${remover}</span></div>`;
    }).join("");
    const vazio = nums.length ? "" : `<div class="stm-vazio">Nenhuma máquina cadastrada neste setor${s.tipoColeta === "unitario" ? " — ao adotar um Coletor Individual numa máquina, ela é cadastrada sozinha" : ""}.</div>`;
    const metaSalva = Number(configAberta && configAberta.metaPctDia);
    const metaValor = metaSalva > 0 && metaSalva <= 100 ? metaSalva : "";
    const meta = pode
      ? `<label class="stm-meta" title="Meta de rendimento do setor: % do tempo disponível que cada máquina deve ficar ligada">Meta de rendimento<span class="stm-taxa"><input class="input" id="stm-meta" type="number" min="1" max="100" step="0.1" value="${metaValor}" placeholder="${N.META_PCT_PADRAO || ""}" /><small>%</small></span></label>`
      : `<span class="stm-meta">Meta de rendimento <strong>${metaValor || N.META_PCT_PADRAO || "—"}%</strong></span>`;
    const removidas = (configAberta && configAberta.maquinasRemovidas) || [];
    const notaRem = removidas.length ? `<div class="cfg-nota">Removidas deste setor (histórico guardado): ${removidas.map((n) => "nº " + n).join(", ")}.</div>` : "";
    const resumo = `<div class="stm-resumo">` +
      `<span class="stm-chip"><strong>${nums.length}</strong> máquina${nums.length === 1 ? "" : "s"}</span>` +
      `<span class="stm-chip ok"><i></i><strong>${comColetor}</strong> com coletor</span>` +
      (nums.length - comColetor ? `<span class="stm-chip vazio"><i></i><strong>${nums.length - comColetor}</strong> sem coletor</span>` : "") +
      (semSinal ? `<span class="stm-chip semsinal"><i></i><strong>${semSinal}</strong> sem sinal</span>` : "") +
      `<span class="stm-resumo-dir">${meta}</span></div>`;
    const busca = nums.length > 6
      ? `<label class="stm-busca">${ICO_BUSCA}<input class="input" id="stm-busca" type="search" placeholder="Buscar máquina (nome, nº ou nome do coletor)" autocomplete="off" /></label>` : "<span></span>";
    const mais = pode && s.setor !== N.SETOR_LEGADO ? botao("maquina-ed", s.setor, "+ Máquina") : "";
    const ferramentas = nums.length > 6 || mais ? `<div class="stm-ferr">${busca}${mais}</div>` : "";
    const tabela = nums.length
      ? `<div class="stm-tabela" role="table"><div class="stm-linha stm-cab"><span title="Número da máquina na linha de produção (só visual; editável)">Nº na linha</span><span>Nome</span><span title="Agrupa os cartões na Visão geral (ex.: Linha 1, Célula A)">Linha / célula</span><span>Produção</span><span>Coletor</span><span></span></div>${linhas}` +
        `<datalist id="stm-grupos">${[...new Set(Object.values(maquinasAbertas).map((m) => m && m.grupo).filter(Boolean))].sort().map((g) => `<option value="${esc(g)}"></option>`).join("")}</datalist>` +
        `<div class="stm-nada" hidden>Nenhuma máquina encontrada.</div></div>` : "";
    const salvar = pode
      ? `<div class="stm-salvar"><span class="stm-sujo"><i></i>Alterações não salvas</span><span class="stm-salvar-dica">Nome, linha, produção e meta salvam juntos (Enter também salva)</span>` +
        `${botao("descartar", s.setor, "Descartar")}${botao("salvar-maquinas", s.setor, "Salvar", { primario: true })}</div>` : "";
    return `<div class="stm${editorSujo ? " sujo" : ""}">${resumo}${ferramentas}${tabela}${vazio}${notaRem}${salvar}</div>`;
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
      const campoNome = $(`stm-nome-${n}`), campoTaxa = $(`stm-taxa-${n}`), campoGrupo = $(`stm-grupo-${n}`), campoNumero = $(`stm-numero-${n}`);
      if (!campoNome || !campoTaxa) continue;
      const nome = campoNome.value.trim();
      const grupo = campoGrupo ? campoGrupo.value.replace(/\s+/g, " ").trim().slice(0, 30) : undefined;
      const numero = campoNumero ? campoNumero.value.replace(/\s+/g, " ").trim().slice(0, 8) : undefined;
      const textoTaxa = String(campoTaxa.value).replace(",", ".").trim();
      const mh = textoTaxa === "" ? 0 : Number(textoTaxa);
      if (!nome) { erro(`Informe o nome da máquina ${n}.`); campoNome.focus(); return; }
      if (!(mh >= 0) || mh > 6000000) { erro(`Produção por hora inválida na máquina ${n}.`); campoTaxa.focus(); return; }
      const antes = maquinasAbertas[n] || {};
      const mpm = Math.round((mh / 60) * 10000) / 10000;
      const grupoMudou = grupo !== undefined && grupo !== (antes.grupo || "");
      const numeroMudou = numero !== undefined && numero !== (antes.numero || "");
      if (nome !== (antes.nome || `Máquina ${n}`) || Math.abs(mpm - (Number(antes.metrosPorMin) || 0)) > 1e-6 || !maquinasAbertas[n] || grupoMudou || numeroMudou) {
        mudadas[n] = { nome, metrosPorMin: mpm, ...(grupo !== undefined ? { grupo } : {}), ...(numero !== undefined ? { numero } : {}) };
      }
    }
    const corpo = { setor: s.setor, maquinas: mudadas };
    const campoMeta = $("stm-meta");
    if (campoMeta && String(campoMeta.value).trim() !== "") {
      const meta = Number(String(campoMeta.value).replace(",", "."));
      if (!(meta > 0 && meta <= 100)) { erro("Meta de rendimento: de 1 a 100%."); campoMeta.focus(); return; }
      if (Math.abs(meta - (Number(configAberta && configAberta.metaPctDia) || 0)) > 1e-6) corpo.metaPctDia = Math.round(meta * 10) / 10;
    }
    if (!Object.keys(mudadas).length && corpo.metaPctDia === undefined) { marcarSujo(false); erro(""); N.avisoFlutuante("Nada mudou."); return; }
    let res;
    try { res = await N.postControle("/config", corpo); } catch (e) {
      erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível.");
      return;
    }
    if (!res.ok) { erro("Não foi possível salvar as máquinas."); return; }
    erro("");
    marcarSujo(false);
    N.avisoFlutuante(`Máquinas de ${s.nome} salvas.`);
    if (s.setor === N.setorAtual.id) N.recarregarConfig(); // a tela do setor aberto acompanha
    maquinasAbertas = null;
    ultimoHtml = "";
    await carregarMaquinasAbertas();
    const d = await buscarSetores();
    if (d) aplicarEstado(d);
  }

  const ICO_SETA = (d) => `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="${d}" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

  function cabecalhoSetor(s, i, lista, pode) {
    const ativos = lista.filter((x) => x.ativo).length;
    const selos = `<span class="st-tipo ${esc(s.tipoColeta)}">${esc(NOME_TIPO_CURTO[s.tipoColeta] || s.tipoColeta)}</span>` +
      (s.setor === N.setorAtual.id ? `<span class="st-selo">na tela</span>` : "") +
      (s.ativo ? "" : `<span class="st-selo off">desativado</span>`);
    if (pode && editando === s.setor) {
      return `<div class="st-det-cab"><div class="st-renomear"><input class="input" id="st-renomear" maxlength="40" value="${esc(s.nome)}" aria-label="Novo nome do setor" />` +
        `${botao("salvar-nome", s.setor, "Salvar", { primario: true })}${botao("cancelar", s.setor, "Cancelar")}</div></div>`;
    }
    let acoes = "";
    if (pode) {
      acoes += `<span class="st-ordem">` +
        `<button class="st-ico" type="button" data-st="subir" data-slug="${esc(s.setor)}" title="Subir na lista" aria-label="Subir na lista"${i === 0 ? " disabled" : ""}>${ICO_SETA("M6 15l6-6 6 6")}</button>` +
        `<button class="st-ico" type="button" data-st="descer" data-slug="${esc(s.setor)}" title="Descer na lista" aria-label="Descer na lista"${i === lista.length - 1 ? " disabled" : ""}>${ICO_SETA("M6 9l6 6 6-6")}</button></span>`;
      acoes += botao("renomear", s.setor, "Renomear", { titulo: "O identificador interno, gravado em cada ciclo, não muda" });
      acoes += s.ativo
        ? botao("desativar", s.setor, "Desativar", ativos <= 1 ? { desativado: true, titulo: "Precisa ficar ao menos um setor ativo" } : { titulo: "Tira o setor do seletor; o histórico continua nos relatórios" })
        : botao("reativar", s.setor, "Reativar");
      if (!s.temDados && lista.length > 1) acoes += `<button class="btn small st-perigo" type="button" data-st="apagar" data-slug="${esc(s.setor)}" title="Só setor sem máquinas e sem produção">Apagar</button>`;
    }
    return `<div class="st-det-cab"><div class="st-det-tit"><h4>${esc(s.nome)}</h4><div class="st-det-selos">${selos}</div></div>` +
      (acoes ? `<div class="st-det-acoes">${acoes}</div>` : "") + `</div>`;
  }

  function formNovoSetor() {
    return `<div class="st-det-cab"><div class="st-det-tit"><h4>Novo setor</h4></div></div>
      <div class="st-novo">
        <label class="config-field">Nome<input class="input" id="st-nome" maxlength="40" placeholder="Ex.: Costura" /></label>
        <label class="config-field">Coleta<select class="select" id="st-tipo">
          <option value="unitario">${NOME_TIPO.unitario}</option><option value="multi">${NOME_TIPO.multi}</option></select></label>
        <label class="config-field">Máquinas<input class="input" id="st-qtd" type="number" min="0" max="64" step="1" value="0" /></label>
      </div>
      <div class="cfg-nota">As máquinas também podem ser acrescentadas depois. No Coletor Individual, adotar um coletor numa máquina já a cadastra.</div>
      <div class="cfg-acoes-dir"><button class="btn primary" type="button" data-st="criar">Criar setor</button></div>`;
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
    // sempre um setor aberto: o da tela (ou o primeiro)
    if (!aberto || (aberto !== NOVO && !lista.some((x) => x.setor === aberto)) || (aberto === NOVO && !pode)) {
      aberto = (lista.find((x) => x.setor === N.setorAtual.id) || lista[0] || {}).setor || null;
      maquinasAbertas = null; configAberta = null;
      if (aberto) setTimeout(carregarMaquinasAbertas, 0);
    }
    const itens = lista.map((x) => {
      // o setor legado sempre mostra as 4 maquinas do ESP32 multi, configuradas ou nao
      const qtd = x.setor === N.SETOR_LEGADO ? Math.max(4, x.maquinas || 0) : x.maquinas || 0;
      const sel = aberto === x.setor;
      return `<button class="st-item${sel ? " sel" : ""}${x.ativo ? "" : " inativo"}" type="button" data-st="abrir" data-slug="${esc(x.setor)}" aria-current="${sel}">` +
        `<span class="st-item-nome">${esc(x.nome)}${x.setor === N.setorAtual.id ? `<i class="st-item-tela" title="Setor na tela"></i>` : ""}</span>` +
        `<span class="st-item-info">${esc(NOME_TIPO_CURTO[x.tipoColeta] || x.tipoColeta)} · ${qtd ? `${qtd} máq.` : "sem máquinas"}${x.ativo ? "" : " · desativado"}</span></button>`;
    }).join("");
    const novo = pode ? `<button class="st-item st-item-novo${aberto === NOVO ? " sel" : ""}" type="button" data-st="novo" data-slug="">+ Novo setor</button>` : "";
    const i = lista.findIndex((x) => x.setor === aberto);
    const s = lista[i];
    const detalhe = aberto === NOVO ? formNovoSetor() : s ? cabecalhoSetor(s, i, lista, pode) + editorMaquinas(s, pode) : "";
    const nota = pode ? ""
      : `<div class="cfg-nota">${N.modoNuvem ? "Somente leitura: para alterar os setores e as máquinas, entre com a senha de edição." : "Somente leitura: altere no computador do painel (ou com o PIN)."}</div>`;
    desenhar(corpo, `<div class="st-mestre"><nav class="st-nav" aria-label="Setores"><div class="st-nav-tit">Setores <span>${lista.length}</span></div>${itens}${novo}</nav>` +
      `<div class="st-det">${detalhe}<div class="st-erro" id="st-erro" role="alert"></div></div></div>${nota}`);
    aplicarBusca();
  }

  // filtro da tabela pelo campo de busca (sem redesenhar: nada digitado se perde)
  let termoBusca = "";
  function aplicarBusca() {
    const campo = $("stm-busca");
    if (campo && campo.value !== termoBusca) campo.value = termoBusca;
    const t = termoBusca.trim().toLowerCase();
    let visiveis = 0;
    document.querySelectorAll("#cfg-setores-corpo .stm-linha[data-busca]").forEach((l) => {
      const ok = !t || l.dataset.busca.includes(t);
      l.hidden = !ok;
      if (ok) visiveis++;
    });
    const nada = document.querySelector("#cfg-setores-corpo .stm-nada");
    if (nada) nada.hidden = visiveis > 0;
  }

  function marcarSujo(sujo) {
    editorSujo = sujo;
    const st = document.querySelector("#cfg-setores-corpo .stm");
    if (st) st.classList.toggle("sujo", sujo);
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
    if (tipo === "novo") {
      if (editorSujo && !await Dialogo.confirmar("Há alterações nas máquinas que não foram salvas. Descartar?")) return;
      marcarSujo(false); editando = null; aberto = NOVO; erro(""); renderCartao();
      const c = $("st-nome"); if (c) c.focus();
      return;
    }
    if (tipo === "criar") {
      const nome = ($("st-nome").value || "").trim();
      const qtd = Math.max(0, Math.min(64, Math.round(Number($("st-qtd").value) || 0)));
      if (!nome) { erro("Informe o nome do setor."); $("st-nome").focus(); return; }
      const r = await enviar({ acao: "criar", nome, tipoColeta: $("st-tipo").value });
      if (!r) return;
      if (qtd) await acrescentarMaquinas(r.setor.setor, qtd);
      aberto = r.setor.setor; maquinasAbertas = null; configAberta = null; termoBusca = "";
      aplicarEstado((await buscarSetores()) || r);
      await carregarMaquinasAbertas();
      N.avisoFlutuante(`Setor “${r.setor.nome}” criado.`);
      return;
    }
    if (!s) return;
    if (tipo === "abrir") {
      if (aberto === slug) return;
      if (editorSujo && !await Dialogo.confirmar("Há alterações nas máquinas que não foram salvas. Descartar?")) return;
      marcarSujo(false);
      editando = null;
      aberto = slug;
      maquinasAbertas = null;
      configAberta = null;
      termoBusca = "";
      erro("");
      renderCartao();
      await carregarMaquinasAbertas();
      return;
    }
    if (tipo === "descartar") { marcarSujo(false); erro(""); ultimoHtml = ""; renderCartao(); return; }
    if (tipo === "salvar-maquinas") { await salvarMaquinas(s); return; }
    if (tipo === "remover-maquina") {
      const n = Number(numero);
      const nome = (maquinasAbertas && maquinasAbertas[n] && maquinasAbertas[n].nome) || `Máquina ${n}`;
      if (!await Dialogo.confirmar(`Remover “${nome}” (nº ${n}) de ${s.nome}?\n\nEla sai da tela e dos relatórios deste setor, mas o histórico de produção fica guardado. Adicionar de novo o nº ${n} traz tudo de volta.`)) return;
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
      marcarSujo(false);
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
        if (editorSujo && !await Dialogo.confirmar("Há alterações nas máquinas que não foram salvas. Descartar e acrescentar uma máquina?")) return;
        if (await acrescentarMaquinas(slug, 1)) { marcarSujo(false); maquinasAbertas = null; renderCartao(); await carregarMaquinasAbertas(); aplicarEstado(await buscarSetores()); }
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
      if (tipo === "desativar" && !await Dialogo.confirmar(`Desativar o setor “${s.nome}”?\n\nEle sai do seletor, mas o histórico continua nos relatórios. Dá para reativar depois.`)) return;
      const r = await enviar({ acao: "editar", setor: slug, ativo: tipo === "reativar" });
      if (r) aplicarEstado(r);
      return;
    }
    if (tipo === "apagar") {
      if (!await Dialogo.confirmar(`Apagar o setor “${s.nome}”?\n\nEle não tem máquinas nem produção. Os turnos e o calendário dele também são apagados.`)) return;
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
    else if (/^stm-(nome|taxa|grupo|numero)-\d+$/.test(ev.target.id) || ev.target.id === "stm-meta") document.querySelector('#cfg-setores-corpo [data-st="salvar-maquinas"]')?.click();
    else if (ev.target.id === "st-nome") document.querySelector('#cfg-setores-corpo [data-st="criar"]')?.click();
  });
  document.addEventListener("input", (ev) => {
    if (ev.target.id === "stm-busca") { termoBusca = ev.target.value; aplicarBusca(); return; }
    if (ev.target.closest && ev.target.closest("#cfg-setores-corpo .stm")) marcarSujo(true);
  });
  const seletor = $("sector-select");
  if (seletor) seletor.addEventListener("change", (ev) => { lembrar(ev.target.value); renderCartao(); });

  // 2.0.0-alfa.23: a lista de coletores (cartao Coletores, a cada 10 s) chega aqui: a coluna
  // "Coletor" da tabela acompanha na hora (antes so mudava ao reabrir o setor)
  function atualizarColetores(lista) {
    const antes = JSON.stringify(coletores.map((d) => [d.dispositivo, d.situacao, d.setor, d.maquina, d.apelido, d.semSinal]));
    const depois = JSON.stringify((lista || []).map((d) => [d.dispositivo, d.situacao, d.setor, d.maquina, d.apelido, d.semSinal]));
    coletores = lista || [];
    if (antes === depois || !aberto || aberto === NOVO || !maquinasAbertas || !estado) return;
    const s = estado.setores.find((x) => x.setor === aberto);
    if (!s) return;
    // maquina nova (coletor adotado numa maquina que nao estava na tabela): recarrega as maquinas
    const faltando = coletores.some((d) => d.situacao === "ativo" && d.perfil === "unitario" && d.setor === aberto && d.maquina && !maquinasAbertas[d.maquina]);
    if (faltando && !editorSujo) { carregarMaquinasAbertas(); return; }
    if (!editorSujo) { renderCartao(); return; }
    // algo digitado e nao salvo: troca so a coluna do coletor, sem redesenhar os campos
    document.querySelectorAll("#cfg-setores-corpo .stm-col[data-n]").forEach((el) => {
      const c = coletorDa(s, Number(el.dataset.n));
      el.className = `stm-col ${c.estado}`;
      el.title = c.texto;
      el.innerHTML = `<i></i>${esc(c.curto)}`;
    });
  }

  window.PainelSetores = {
    renderCartao,
    atualizarColetores,
    async recarregar() { const d = await buscarSetores(); if (d) aplicarEstado(d); else renderCartao(); },
  };
  iniciar();
})();
