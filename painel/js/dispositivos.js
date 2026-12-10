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
  function nomeColetor(d) { return (d && d.apelido) || etiqueta(d.dispositivo); }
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
    return `<div class="dv-form"><div class="dv-form-titulo">Trocar a rede Wi-Fi de ${esc(nomeColetor(d))}${atual ? ` <small>(hoje: ${esc(atual)})</small>` : ""}</div>` +
      `<div class="dv-campos"><label class="config-field c-5">Rede Wi-Fi nova (SSID)<input class="input" id="dv-rede-ssid" maxlength="32" autocomplete="off" placeholder="nome da rede do repetidor" /></label>` +
      `<label class="config-field c-5">Senha da rede<input class="input" id="dv-rede-senha" type="password" maxlength="63" autocomplete="new-password" placeholder="senha do Wi-Fi" /></label></div>` +
      `<div class="dv-form-rodape"><span class="dv-form-dica">O coletor testa a rede nova por até 3 min e só fica nela se conseguir falar com este computador por ela. Senão, volta sozinho para a rede de hoje. Nenhum ciclo se perde.</span>` +
      `<span class="dv-form-acoes">${botao("cancelar", d.dispositivo, "Cancelar")}${botao("confirmar-rede", d.dispositivo, "Enviar a rede nova", { primario: true })}</span></div></div>`;
  }
  // situacao da troca de rede (na linha do coletor)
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

  // 2.0.0-alfa.13: versao do firmware de cada coletor, comparada com a deste computador
  // 2.0.0-alfa.14: compacto (coluna "Firmware" da lista); o texto completo vai no title
  function seloFirmware(d) {
    if (!d.firmware) return "";
    const fw = estado && estado.firmwareColetor;
    if (d.perfil !== "unitario" || !fw) return `<span class="dv-fwv" title="Firmware do aparelho">${esc(d.firmware)}</span>`;
    if (d.firmware === fw.versao) return `<span class="dv-fwv em-dia" title="Em dia: mesma versão do firmware guardado neste computador">${esc(d.firmware)} ✓</span>`;
    if (compararVersao(d.firmware, fw.versao) > 0) return `<span class="dv-fwv" title="Mais nova que a deste computador (${esc(fw.versao)})">${esc(d.firmware)} ↑</span>`;
    return `<span class="dv-fwv velho" title="Desatualizado: o firmware deste computador é o ${esc(fw.versao)}">${esc(d.firmware)} ⚠</span>`;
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
    const contato = d.semSinal ? `<span class="dv-semsinal">sem sinal · ${haQuanto(d.ultimo_contato)}</span>` : `<span class="dv-ok">${haQuanto(d.ultimo_contato)}</span>`;
    const detalhes = [
      `${NOME_TIPO[d.perfil] || d.perfil}`,
      d.ip ? `IP ${esc(d.ip)}` : "",
      s.rede ? `rede ${esc(s.rede)}` : "",
      d.bssid ? `AP ${esc(d.bssid)}` : "",
      typeof s.flash_uso_pct === "number" ? `memória ${s.flash_uso_pct}%` : "",
      typeof s.resets_1h === "number" && s.resets_1h ? `${s.resets_1h} reinício(s) na última hora` : "",
      s.hora_valida === false ? "relógio sem hora" : "",
      s.ota ? `última atualização: ${esc(s.ota)}` : "",
      d.aguardandoAprovacao ? "cadastrado pelo celular — confira a etiqueta na placa antes de adotar" : "",
      `<span class="dv-id">${esc(d.dispositivo)}</span>`,
    ].filter(Boolean).join(" · ");
    const fw = estado && estado.firmwareColetor;
    // acao principal a vista; o resto no menu "Mais"
    let principais = "", mais = "";
    if (podeAlterar()) {
      if (individual && (d.situacao === "novo" || d.situacao === "reserva")) principais += botao("adotar", d.dispositivo, "Adotar", { primario: true });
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
      ? (aberto.tipo === "adotar" ? formAdotar(d) : aberto.tipo === "trocar" ? formTrocar(d) : aberto.tipo === "rede" ? formRede(d) : formRenomear(d)) : "";
    const st = d.situacao === "bloqueado" ? "bloqueado" : d.semSinal ? "semsinal" : d.situacao === "ativo" ? "ok" : "espera";
    return `<div class="dv-linha dv-st-${st}${d.semSinal && d.situacao === "ativo" ? " dv-alerta" : ""}${aberta ? " dv-aberta" : ""}">` +
      `<div class="dv-topo">${seta}` +
      `<span class="dv-ident"><span class="dv-ponto" title="${d.semSinal ? "Sem sinal" : "Com sinal"}"></span>${d.apelido
        ? `<span class="dv-apelido" title="${esc(d.apelido)}">${esc(d.apelido)}</span>`
        : `<span class="dv-sem-nome" title="Dê um nome em Mais → Dar um nome">sem nome</span>`}` +
      `${d.aguardandoAprovacao ? `<span class="st-selo">aguardando aprovação</span>` : ""}</span>` +
      `<span class="dv-codigo" title="Código da placa (${esc(d.dispositivo)})">${esc(etiqueta(d.dispositivo))}</span>` +
      `<span class="dv-onde">${onde}</span>` +
      `<span class="dv-fwcol">${seloFirmware(d) || `<span class="dv-fwv">—</span>`}</span>` +
      `<span class="dv-contato">${sinal(d.rssi, d.rssiMedio, d.rssiAmostras, d.semSinal)}${contato}</span>` +
      `<span class="dv-acoes">${principais}${menu}</span></div>` +
      htmlTrocaRede(d) + (aberta ? `<div class="dv-detalhes">${detalhes}</div>` : "") + form + `</div>`;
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
        `<div class="dv-grupo-cols"><span></span><span>Coletor</span><span>Código</span><span>Onde</span><span>Firmware</span><span>Sinal · contato</span><span></span></div>` +
        b.itens.map((d) => linha(d, { semSetor: b.semSetor })).join("") + `</details>`;
    }).join("");
  }

  function filtrosLista(lista) {
    const chips = FILTROS.map(([id, rot, f]) => {
      const n = lista.filter(f).length;
      if (id !== "todos" && id !== filtroLista && !n) return "";
      return `<button type="button" class="dv-chip${filtroLista === id ? " ativo" : ""}${id === "atencao" && n ? " alerta" : ""}" data-dv="filtro" data-id="${id}">${rot} <span>${n}</span></button>`;
    }).join("");
    return `<div class="dv-filtros" id="dv-filtros"><div class="dv-filtros-linha">` +
      `<label class="dv-busca"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/><path d="M20 20l-3.5-3.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>` +
      `<input class="input" id="dv-busca" type="search" placeholder="Buscar: nome, etiqueta, máquina, setor, IP…" value="${esc(buscaLista)}" autocomplete="off" /></label>` +
      `<label class="dv-agrupar">Agrupar<select class="select" id="dv-agrupar"><option value="setor"${agruparPor === "setor" ? " selected" : ""}>por setor</option><option value="situacao"${agruparPor === "situacao" ? " selected" : ""}>por situação</option></select></label>` +
      `<span class="dv-abrir-todos">${botao("grupos-abrir", "", "Abrir todos")}${botao("grupos-fechar", "", "Fechar todos")}</span></div>` +
      `<div class="dv-chips">${chips}</div></div>`;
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
    const alertas = (estado.alertas || []).filter((a) => a.tipo !== "novo");
    if (!alertas.length) return "";
    const porId = Object.fromEntries((estado.dispositivos || []).map((d) => [d.dispositivo, d]));
    const aviso = (a) => {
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
    renderFirmware();
    // 2.0.0-alfa.23: a tabela "Setores e máquinas" acompanha a lista de coletores
    if (estado && window.PainelSetores && window.PainelSetores.atualizarColetores) window.PainelSetores.atualizarColetores(estado.dispositivos || []);
    renderNovo(forcar === true || ultimoHtml === "");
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
        : `<div class="cfg-nota">Nenhum coletor ainda. O Coletor Coletivo das Enfestadeiras aparece no primeiro contato; um Coletor Individual aparece em “Novos” quando é ligado já provisionado.</div>`, forcar);
    }
    trocarArea("dv-area-nota", podeAlterar()
      ? "Coletor Individual: adote numa máquina para começar a gravar — antes disso, os ciclos ficam guardados no próprio aparelho. Placa retirada de vez: “Liberar da máquina” e, sem sinal, “Remover da lista” (volta sozinha se der sinal de novo)."
      : (N.modoNuvem ? "Somente leitura: os coletores são gerenciados no computador da fábrica." : "Somente leitura: gerencie no computador do painel (ou com o PIN)."));
  }

  function erro(texto) {
    ["dv-erro", "fw-erro"].forEach((id) => { const e = $(id); if (e) e.textContent = texto || ""; }); // 2.0.0-alfa.14: os dois cartoes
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
  function barraFerramentas() {
    if (!podeAlterar()) {
      return `<div class="dv-barra"><div class="dv-barra-acoes"></div><div class="dv-fw"><span class="dv-atualizado">${atualizadoEm ? `atualizado às ${new Date(atualizadoEm).toLocaleTimeString("pt-BR")}` : ""}</span>` +
        `<button class="btn small" type="button" data-dv="recarregar"${atualizando ? " disabled" : ""}>Atualizar agora</button></div></div>`;
    }
    const fw = estado.firmwareColetor;
    // todos os desatualizados (inclusive sem sinal agora); as ondas pegam so os com sinal
    const desatualizados = (estado.dispositivos || []).filter((d) => d.situacao !== "bloqueado" && desatualizado(d)).length;
    // 2.0.0-alfa.14: o detalhe (envio de .bin, ondas) fica no cartao "Firmware dos coletores"
    const textoFw = campanhaAtiva()
      ? `Atualização em ondas para <strong>${esc(estado.campanha.versao)}</strong> ${estado.campanha.estado === "parada" ? "parada" : "em andamento"}`
      : fw ? `Firmware <strong>${esc(fw.versao)}</strong>` + (desatualizados ? ` · <strong>${desatualizados}</strong> desatualizado${desatualizados === 1 ? "" : "s"}` : " · todos em dia")
        : "Nenhum firmware neste computador";
    // o cartao "Coletor Coletivo (ESP32)" saiu: o diagnostico abre por aqui
    const diag = !N.modoNuvem ? `<button class="btn small" type="button" data-cfg-ir="esp" title="Relógio, rede, memória, eventos, ações e a conexão (Wi-Fi ou cabo) do Coletor Coletivo">Diagnóstico do Coletor Coletivo</button>` : "";
    return `<div class="dv-barra"><div class="dv-barra-acoes">${diag}</div>` +
      `<div class="dv-fw"><span>${textoFw}</span>${botao("fw-ir", "", "Ver firmware", { titulo: "Cartão Firmware dos coletores: versões, atualização em ondas e envio de outro firmware" })}` +
      `<span class="dv-atualizado" title="A lista se atualiza sozinha a cada 10 s">${atualizando ? `${SPIN}atualizando…` : atualizadoEm ? `atualizado às ${new Date(atualizadoEm).toLocaleTimeString("pt-BR")}` : ""}</span>` +
      `<button class="btn small" type="button" data-dv="recarregar"${atualizando ? " disabled" : ""} title="Buscar agora a situação dos coletores">Atualizar agora</button></div></div>`;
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
      return `<div class="fw-versao ${cls}"><span class="fw-versao-nome">${v ? esc(v) : "—"}${rot ? `<small>${rot}</small>` : ""}</span>` +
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
      versao = `<div class="fw-r-versao" title="${esc(detalhe)}"><span class="fw-r-rot">Neste computador</span><strong>${esc(fw.versao)}</strong>` +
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
    const resumo = `<div class="fw-resumo">${versao}${situacao}${acoes}</div>`;

    // 2) desatualizados e falhas (recolhido)
    const atencao = [...new Set([...falhas, ...desat])];
    const itemPend = (d) => {
      const s = d.saude || {};
      const pendente = d.comandoPendente === "ota";
      const btn = editar && fw && desatualizado(d) && !d.semSinal && !pendente ? botao("atualizar", d.dispositivo, "Atualizar", { titulo: `Baixa a ${fw.versao} pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde)` }) : "";
      return `<div class="fw-item"><strong class="dv-apelido">${esc(nomeColetor(d))}</strong><span class="dv-onde">${esc(ondeEsta(d))}</span>` +
        `<span class="fw-seta">${esc(d.firmware || "—")}${fw && desatualizado(d) ? ` → <strong>${esc(fw.versao)}</strong>` : ""}</span>` +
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
      .map(([v, n]) => `<em class="${fw && v === fw.versao ? "ok" : fw && v !== "—" && compararVersao(v, fw.versao) < 0 ? "velha" : ""}">${esc(v)} · ${n}</em>`).join("");
    const coletivo = coletivos.length ? `<div class="fw-coletivo">Coletor Coletivo: ${coletivos.map((d) => `<strong>${esc(nomeColetor(d))}</strong> firmware ${esc(d.firmware || "—")}`).join(", ")} — firmware 3.x, atualizado à parte (página do próprio aparelho ou Arduino IDE).</div>` : "";
    const versoes = ind.length || coletivos.length
      ? `<details class="fw-dobra" data-fw="versoes"${abertoFw("versoes", false)}><summary>Versões em uso <span class="fw-dobra-resumo">${resumoVersoes}</span></summary>${linhasVersoes(ind, fw)}${coletivo}</details>` : "";

    const ajuda = `<details class="fw-dobra fw-ajuda" data-fw="ajuda"${abertoFw("ajuda", false)}><summary>Como atualizar</summary><ul>
      <li><strong>Placa na mão</strong> (nova, troca, manutenção): Gravar e cadastrar coletores → “+ Gravar coletor pela USB” grava esta versão e prepara. Placa de fábrica é apagada; coletor usado mantém ciclos e configuração.</li>
      <li><strong>Instalados</strong>: “Atualizar em ondas” — 2 de teste e, se voltarem bem por 10 min, de 10 em 10; para sozinha se algum falhar.</li>
      <li><strong>Segurança</strong>: o coletor confere o SHA-256; se a versão nova não falar com o servidor, volta sozinho para a anterior; com a máquina ligada, espera ela parar. Nenhum ciclo se perde.</li>
      <li><strong>Versão nova</strong> vem com o aplicativo novo (instalada ao abrir). Só envie um .bin para usar outra versão.</li>
    </ul></details>`;

    return resumo + `<div class="st-erro" id="fw-erro" role="alert"></div>` + blocoCampanha() + listaAtencao + versoes + ajuda;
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
    if (tipo === "iniciar" && !confirm(`Atualizar os Coletores Individuais para o firmware ${fw ? fw.versao : "?"} em ondas?\n\n` +
      "1. Primeiro 2 coletores (teste). Só segue se voltarem bem e enviarem normalmente por 10 min.\n" +
      "2. Depois, de 10 em 10.\n3. Para sozinha se algum falhar (o aparelho volta sozinho para a versão anterior).\n\n" +
      "Máquina ligada: o coletor espera ela parar (até 1 h). Nenhum ciclo se perde.")) return;
    if (tipo === "encerrar" && estado.campanha && estado.campanha.estado !== "concluida" &&
      !confirm("Encerrar a atualização? Os coletores que ainda não atualizaram ficam na versão atual.")) return;
    try {
      const res = await N.postControle("/coletores/campanha", { acao: tipo });
      const dados = await res.json().catch(() => ({}));
      if (!res.ok || !dados.ok) { erro(dados.erro || "Não foi possível."); return; }
      estado = { ...estado, campanha: dados.campanha };
      erro(""); ultimoHtml = ""; ultimoHtmlFw = ""; render(true);
    } catch (e) { erro(e && e.somenteLeitura ? "Sem permissão para alterar." : "Servidor indisponível."); }
  }

  // 2.0.0-alfa.13: o que fazer com a placa lida (tipo vem do servidor: individual | coletivo | desconhecida)
  function precisaGravar() {
    const fw = usb.firmware;
    if (!usb.tipo || usb.tipo === "coletivo" || !fw) return false;
    return usb.tipo === "desconhecida" || (usb.placa && usb.placa.firmware !== fw.versao);
  }
  function textoBotaoPreparar() {
    return precisaGravar() ? `Gravar firmware ${usb.firmware.versao} e preparar` : "Preparar coletor";
  }
  function textoPlaca() {
    if (!usb.tipo) return "";
    if (usb.tipo === "coletivo") return `<div class="dv-usb-placa perigo">Essa placa é o Coletor Coletivo (Enfestadeiras): não é um Coletor Individual e não pode ser gravada por aqui.</div>`;
    // 2.0.0-alfa.20: muda mesmo depois de reiniciar a porta USB = a placa (nao a porta) esta com problema
    if (usb.tipo === "desconhecida" && usb.muda && usb.portaReiniciada) return `<div class="dv-usb-placa perigo"><strong>Esta placa provavelmente está com defeito.</strong> ` +
      `O chip USB dela funciona (o Windows reconhece e reiniciou a porta), mas o ESP32 não responde: nem a mensagem de partida que todo ESP32 escreve ao reiniciar, mesmo sem programa. ` +
      `Confira: o LED vermelho de energia acende? Há fios ou jumpers nos pinos (EN, GPIO 0, 1, 2, 3, 12, 15)? ` +
      `Teste: segure BOOT, aperte e solte EN, solte BOOT e clique em Ler placa. Se nada mudar, separe a placa (regulador de 3,3 V ou ESP32 danificado) e use outra.</div>`;
    if (usb.tipo === "desconhecida" && usb.muda) return `<div class="dv-usb-placa perigo">A placa não mandou nada pela USB, mesmo depois de tentar de novo. ` +
      `Clique em <strong>↻ Reiniciar porta USB</strong> (ou tire e recoloque o cabo) e espere a leitura automática (resolve quase sempre: a porta trava se for usada enquanto o Windows instala uma placa recém-ligada). ` +
      `Se continuar: feche o monitor serial do Arduino IDE, desligue fios ligados nos pinos, teste outro cabo ou porta USB; por último, segure BOOT ao gravar.</div>`;
    if (usb.tipo === "desconhecida") return `<div class="dv-usb-placa aviso">Placa sem o firmware do Coletor Individual (nova de fábrica ou com outro programa)` +
      (usb.firmware ? `: o firmware ${esc(usb.firmware.versao)} será gravado — a placa é apagada antes.` : ": envie um firmware antes.") + `</div>`;
    const p = usb.placa || {};
    const fw = usb.firmware;
    const versao = fw && p.firmware !== fw.versao
      ? ` · firmware ${esc(p.firmware)} → <strong>será atualizado para ${esc(fw.versao)}</strong> (os ciclos guardados na placa ficam)`
      : ` · firmware ${esc(p.firmware)} (em dia)`;
    return `<div class="dv-usb-placa">Placa: <strong>${esc(p.dispositivo ? etiqueta(p.dispositivo) : etiquetaCurta(p.etiqueta))}</strong> · ${esc(p.dispositivo)}${versao}` +
      `${p.provisionado ? " · já estava preparada (será preparada de novo)" : ""}${usb.cadastro ? ` · já conhecida pelo painel (${esc(usb.cadastro.situacao)})` : ""}</div>`;
  }

  // 2.0.0-alfa.14: formularios em etapas numeradas (mesma estrutura no USB e no Wi-Fi)
  // 2.0.0-alfa.14: formulario compacto - cada etapa numa linha (titulo a esquerda, campos a direita)
  function passo(n, titulo, conteudo) {
    return `<section class="dv-passo"><div class="dv-passo-rot"><span class="dv-passo-n">${n}</span>${titulo}</div><div class="dv-passo-corpo">${conteudo}</div></section>`;
  }
  function camposRedeServidor(pre, f, dis) {
    const opServidor = (f.servidores || []).map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("") || `<option value="">(sem rede)</option>`;
    return `<div class="dv-campos">` +
      `<label class="config-field c-4">Rede Wi-Fi (SSID)<input class="input" id="${pre}-ssid" maxlength="32" autocomplete="off" value="${esc(f.ssid ?? (f.rede.ssid || (f.conexao && f.conexao.ssid) || ""))}" placeholder="nome da rede"${dis} /></label>` +
      `<label class="config-field c-4">Senha da rede<input class="input" id="${pre}-senha" type="password" maxlength="63" autocomplete="new-password" placeholder="${f.rede.temSenha ? "guardada neste computador" : "senha do Wi-Fi"}"${dis} /></label>` +
      `<label class="config-field c-4">Servidor (este computador)<select class="select" id="${pre}-servidor"${dis}>${opServidor}</select></label>` +
      `<label class="dv-check c-12"><input type="checkbox" id="${pre}-lembrar"${f.lembrar === false ? "" : " checked"}${dis} /> lembrar a rede neste computador</label></div>`;
  }
  function camposDestino(pre, f, dis) {
    const setores = N.setores.filter((s) => s.ativo);
    const opSetor = `<option value="">— adotar depois (reserva) —</option>` + setores.map((s) =>
      `<option value="${esc(s.id)}"${s.id === f.setor ? " selected" : ""}>${esc(s.nome)}</option>`).join("");
    return `<div class="dv-campos"><label class="config-field c-5">Setor<select class="select" id="${pre}-setor"${dis}>${opSetor}</select></label>` +
      `<label class="config-field c-2">Máquina nº<input class="input" id="${pre}-maquina" type="number" min="1" max="64" value="${f.maquina || (f.setor ? maquinaLivre(f.setor) : 1)}"${dis} /></label>` +
      `<label class="config-field c-5"><span>Nome do coletor <em>(recomendado)</em></span><input class="input" id="${pre}-apelido" maxlength="40" value="${esc(f.apelido || "")}" placeholder="Ex.: Tear 5"${dis} /></label></div>`;
  }
  function cabecalhoForm(titulo, sub, acao) {
    return `<div class="dv-usb-cab"><div class="dv-usb-titulo">${titulo} <span>${sub}</span></div>${botao(acao, "", "Fechar")}</div>`;
  }

  function formUsb() {
    const cab = cabecalhoForm("Novo coletor, troca ou manutenção pela USB", "placa nova ou já usada, ligada neste computador", "usb-abrir");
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
    const fwUsb = !usb.firmware ? `<span class="fw-chip aviso">sem firmware para gravar</span>`
      : !usb.firmware.usb ? `<span class="fw-chip aviso" title="Incompleto para a USB: gere o aplicativo de novo">firmware só para Wi-Fi</span>` : "";
    const barra = usb.ocupado && usb.pct ? `<div class="dv-usb-barra"><i style="width:${usb.pct}%"></i></div>` : "";
    const msg = usb.msg ? `<div class="dv-msg ${usb.ok ? "dv-usb-ok" : "st-erro"}"><span>${usb.ocupado ? SPIN : ""}${esc(usb.msg)}</span>` +
      (usb.ocupado ? "" : `<button class="dv-msg-x" type="button" data-dv="usb-limpar" title="Fechar a mensagem">×</button>`) + `</div>` : "";
    const aviso = usb.leituraPeloCabo ? `<div class="st-erro dv-usb-aviso">A leitura do Coletor Coletivo está ligada pelo cabo USB: pause a leitura antes de preparar um coletor.</div>` : "";
    const placaHtml = `<div class="dv-placa-linha"><select class="select" id="dvu-porta"${dis}>${opcoesPorta}</select>${bProcurar}${bLer}${bReiniciar}${fwUsb}</div>${estadoPlaca}`;
    return `<div class="dv-usb">${cab}${aviso}
      ${passo(1, "Placa", placaHtml)}
      ${passo(2, "Rede e servidor", camposRedeServidor("dvu", usb, dis))}
      ${passo(3, "Onde instalar", camposDestino("dvu", usb, dis))}
      <div class="dv-usb-rodape">${barra}${msg}
        <div class="dv-form-rodape"><span class="dv-form-dica">Confere a placa, grava o firmware se faltar, grava rede, servidor, chave e hora e adota. Máquina ocupada: o coletor antigo vira reserva.</span>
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
    if ($("dvw-ssid")) {
      wifi.ssid = $("dvw-ssid").value.trim(); wifi.setor = $("dvw-setor").value; wifi.maquina = Math.round(Number($("dvw-maquina").value)) || 1;
      wifi.apelido = $("dvw-apelido").value; wifi.lembrar = $("dvw-lembrar").checked;
    }
    if (tipo === "wifi-procurar") { wifi.msg = ""; wifi.procurando = true; render(true); await wifiBuscar(); wifi.procurando = false; render(true); return; }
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
      Object.assign(usb, { portas: dados.portas, servidores: dados.servidores, rede: dados.rede, leituraPeloCabo: dados.leituraPeloCabo, firmware: dados.firmware || null });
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
    usb.apelido = $("dvu-apelido").value;
    usb.lembrar = $("dvu-lembrar").checked;
  }

  async function lerPlaca() {
    const r = await usbPost({ acao: "ler", porta: usb.porta });
    if (r.ok && r.portaReiniciada && !r.muda) N.avisoFlutuante(`A porta ${usb.porta} estava travada e foi reiniciada automaticamente.`);
    Object.assign(usb, { ocupado: false, tipo: r.ok ? r.tipo : null, muda: !!(r.ok && r.muda),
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
      const senha = $("dvu-senha").value;
      const corpo = { acao: "preparar", porta: usb.porta, ssid: usb.ssid, senha, lembrar: $("dvu-lembrar").checked,
        servidor: $("dvu-servidor").value, setor: usb.setor || undefined, maquina: usb.setor ? usb.maquina : undefined,
        apelido: $("dvu-apelido").value.trim() || undefined };
      if (!corpo.porta) { Object.assign(usb, { msg: "Nenhuma placa na USB: conecte e clique em Procurar.", ok: false }); render(true); return; }
      if (!corpo.ssid) { Object.assign(usb, { msg: "Informe a rede Wi-Fi.", ok: false }); render(true); return; }
      if (!senha && !(usb.rede.temSenha && usb.rede.ssid === corpo.ssid)) { Object.assign(usb, { msg: "Informe a senha da rede Wi-Fi.", ok: false }); render(true); return; }
      if (corpo.setor && !(corpo.maquina >= 1 && corpo.maquina <= 64)) { Object.assign(usb, { msg: "Máquina de 1 a 64.", ok: false }); render(true); return; }
      // 2.0.0-alfa.13: confere a placa antes (se ainda nao leu) e decide se grava o firmware
      if (!usb.tipo) {
        Object.assign(usb, { ocupado: true, msg: "Conferindo a placa…", ok: true }); render(true);
        if (!(await lerPlaca())) { render(true); return; }
      }
      if (usb.tipo === "coletivo") { Object.assign(usb, { msg: "Essa placa é o Coletor Coletivo: troque pela placa do Coletor Individual.", ok: false }); render(true); return; }
      if (usb.tipo === "desconhecida" && !usb.firmware) { Object.assign(usb, { msg: "A placa não tem o firmware e este computador não tem um para gravar.", ok: false }); render(true); return; }
      if (precisaGravar()) {
        if (!usb.firmware.usb) { Object.assign(usb, { msg: "O firmware deste computador não está completo para gravar pela USB: gere o aplicativo de novo (ou atualize a placa pelo Wi-Fi depois).", ok: false }); render(true); return; }
        corpo.gravar = true;
        corpo.apagar = usb.tipo === "desconhecida";
        if (corpo.apagar && !confirm(`Gravar o firmware ${usb.firmware.versao} nesta placa?\n\nEla é apagada antes (é uma placa nova ou com outro programa). Leva cerca de 1 minuto: não desconecte.` +
          (usb.muda ? "\n\nATENÇÃO: a placa não respondeu nada pela USB. Segure o botão BOOT enquanto confirma e solte quando a barra começar a andar." : ""))) { render(true); return; }
      }
      if (corpo.setor) {
        const ocupante = (estado.dispositivos || []).find((d) => d.situacao === "ativo" && d.setor === corpo.setor && d.maquina === corpo.maquina &&
          !(usb.placa && d.dispositivo === usb.placa.dispositivo));
        if (ocupante) {
          if (!confirm(`A máquina ${corpo.maquina} já tem o coletor ${nomeColetor(ocupante)}.\n\nSubstituir? O antigo vira reserva e o histórico da máquina fica.`)) { render(true); return; }
          corpo.substituir = true;
        }
      }
      Object.assign(usb, { ocupado: true, pct: 0, msg: corpo.gravar ? "Gravando o firmware… não desconecte a placa" : "Gravando a rede, o servidor, a chave e a hora na placa…", ok: true }); render(true);
      acompanharProgresso();
      const r = await usbPost(corpo);
      if (!r.ok) { Object.assign(usb, { ocupado: false, pct: 0, tipo: null, msg: r.erro, ok: false }); render(true); return; }
      if (Array.isArray(r.dispositivos)) estado = { ...estado, dispositivos: r.dispositivos };
      const onde = r.dispositivo && r.dispositivo.situacao === "ativo" ? ` e adotado em ${nomeSetor(r.dispositivo.setor)} · Máquina ${r.dispositivo.maquina}` : "";
      Object.assign(usb, { ocupado: false, pct: 0, tipo: "individual", placa: r.aparelho, cadastro: r.dispositivo, ok: !r.aviso,
        msg: `${corpo.apelido || chamar(r.aparelho.dispositivo)} pronto${onde}. Desconecte a placa e instale na máquina: ela aparece aqui sozinha em poucos segundos.${r.aviso ? " " + r.aviso : ""}` });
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
      ultimoHtml = ""; ultimoHtmlFw = ""; render(true);
    } catch (e) { erro("Servidor indisponível."); }
  }

  let atualizando = false;
  async function atualizar(manual) {
    if (manual) { atualizando = true; render(); }
    const dados = await buscar();
    if (dados && Array.isArray(dados.dispositivos)) { estado = dados; atualizadoEm = Date.now(); }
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

  async function acao(tipo, id) {
    if (tipo.startsWith("usb-")) { await acaoUsb(tipo); return; }
    if (tipo.startsWith("wifi-")) { await acaoWifi(tipo); return; }
    if (tipo.startsWith("campanha-")) { await acaoCampanha(tipo.slice(9)); return; }
    if (tipo === "recarregar") { await atualizar(true); return; }
    if (tipo === "usb-limpar") { if (usb) { usb.msg = ""; render(true); } return; }
    if (tipo === "ver") {
      buscaLista = chamar(id); filtroLista = "todos"; ultimoHtml = ""; render(true);
      const l = $("dv-area-filtros"); if (l) l.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (tipo === "filtro") { filtroLista = id || "todos"; ultimoHtml = ""; render(true); return; }
    if (tipo === "grupos-abrir" || tipo === "grupos-fechar") {
      document.querySelectorAll("#dv-lista details.dv-grupo").forEach((g) => { g.open = tipo === "grupos-abrir"; gruposAbertos[g.dataset.grupo] = g.open; });
      ultimoHtml = ""; return;
    }
    if (tipo === "detalhes") { if (expandidos.has(id)) expandidos.delete(id); else expandidos.add(id); ultimoHtml = ""; render(true); return; }
    if (tipo === "fw-ir") { const c = $("cfg-firmware"); if (c) c.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
    const d = (estado?.dispositivos || []).find((x) => x.dispositivo === id);
    if (!d) return;
    if (tipo === "adotar" || tipo === "trocar" || tipo === "renomear" || tipo === "rede") { aberto = { tipo, id }; ultimoHtml = ""; render(true); return; }
    if (tipo === "cancelar") { aberto = null; ultimoHtml = ""; render(true); return; }
    let r = null;
    if (tipo === "confirmar-adotar") {
      const setor = $("dv-setor").value, maquina = Math.round(Number($("dv-maquina").value));
      const apelido = ($("dv-apelido").value || "").trim();
      if (!setor || !(maquina >= 1 && maquina <= 64)) { erro("Escolha o setor e uma máquina de 1 a 64."); return; }
      if (apelido !== (d.apelido || "") && !(await enviar({ acao: "renomear", dispositivo: id, apelido }))) return;
      r = await enviar({ acao: "adotar", dispositivo: id, setor, maquina });
      if (r) {
        N.avisoFlutuante(`${chamar(id)} adotado: ${nomeSetor(setor)} · Máquina ${maquina}.`);
        if (setor === N.setorAtual.id) N.recarregarConfig(); // a maquina nova aparece na tela
        if (window.PainelSetores) window.PainelSetores.recarregar();
      }
    } else if (tipo === "confirmar-trocar") {
      const novo = $("dv-novo").value;
      if (!confirm(`O aparelho ${chamar(novo)} assume a máquina de ${chamar(id)}.\n\nO histórico continua na mesma máquina. Confirmar?`)) return;
      r = await enviar({ acao: "trocar", antigo: id, novo });
      if (r) N.avisoFlutuante(`${chamar(novo)} assumiu a máquina.`);
    } else if (tipo === "confirmar-rede") {
      const ssid = ($("dv-rede-ssid").value || "").trim(), senha = $("dv-rede-senha").value || "";
      if (!ssid) { erro("Informe o nome da rede Wi-Fi."); return; }
      if (senha && senha.length < 8) { erro("A senha do Wi-Fi tem pelo menos 8 caracteres."); return; }
      if (!confirm(`Trocar a rede de ${chamar(id)} para “${ssid}”?

Ele testa por até 3 min; se não conseguir falar com este computador pela rede nova, volta sozinho para a de hoje.`)) return;
      r = await enviar({ acao: "rede", dispositivo: id, ssid, senha });
      if (r) N.avisoFlutuante(`Rede enviada a ${chamar(id)}: acompanhe na linha dele.`);
    } else if (tipo === "confirmar-renomear") {
      r = await enviar({ acao: "renomear", dispositivo: id, apelido: ($("dv-apelido").value || "").trim() });
    } else if (tipo === "arquivar") {
      if (!confirm(`Remover ${chamar(id)} da lista?\n\nNada é apagado: se a placa der sinal de novo, ela volta sozinha em “Novos”.`)) return;
      r = await enviar({ acao: "arquivar", dispositivo: id });
      if (r) { r.dispositivos = (estado.dispositivos || []).filter((x) => x.dispositivo !== id); estado = { ...estado, dispositivos: r.dispositivos }; N.avisoFlutuante(`${chamar(id)} saiu da lista.`); }
    } else if (tipo === "liberar") {
      if (!confirm(`Liberar ${chamar(id)}? Ele sai da máquina e vira reserva. O histórico da máquina continua.`)) return;
      r = await enviar({ acao: "liberar", dispositivo: id });
    } else if (tipo === "bloquear") {
      if (!confirm(`Bloquear ${chamar(id)}? Os envios dele passam a ser recusados (e ele sai da máquina, se estiver em uma).`)) return;
      r = await enviar({ acao: "bloquear", dispositivo: id });
    } else if (tipo === "aprovar") {
      if (!confirm(`Aprovar a chave nova de ${chamar(id)}? Confira se a etiqueta impressa na placa é ${etiqueta(id)}.`)) return;
      r = await enviar({ acao: "aprovar", dispositivo: id });
    } else if (tipo === "atualizar") {
      const fw = estado && estado.firmwareColetor;
      if (!fw || !confirm(`Atualizar ${chamar(id)} para o firmware ${fw.versao}?\n\nEle baixa pelo Wi-Fi, confere e reinicia (nenhum ciclo se perde).`)) return;
      r = await enviar({ acao: "atualizar", dispositivo: id });
      if (r) N.avisoFlutuante("Atualização pedida: começa no próximo contato do aparelho (até ~10 s).");
    } else if (tipo === "desbloquear" || tipo === "identificar" || tipo === "reiniciar") {
      if (tipo === "reiniciar" && !confirm(`Reiniciar ${chamar(id)}? Nenhum ciclo se perde.`)) return;
      r = await enviar({ acao: tipo, dispositivo: id });
      if (r && tipo !== "desbloquear") N.avisoFlutuante(`Pedido enviado: vai no próximo contato do aparelho (até ~10 s).`);
    }
    if (r) { aberto = null; erro(""); ultimoHtml = ""; render(true); atualizar(); }
  }

  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("#cfg-dispositivos-corpo [data-dv], #cfg-firmware-corpo [data-dv], #cfg-coletor-novo-corpo [data-dv]");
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
    if (ev.target.id === "dv-setor") { const m = $("dv-maquina"); if (m) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvu-setor") { const m = $("dvu-maquina"); if (m && ev.target.value) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvw-setor") { const m = $("dvw-maquina"); if (m && ev.target.value) m.value = maquinaLivre(ev.target.value); }
    if (ev.target.id === "dvu-porta" && usb) { usb.porta = ev.target.value; Object.assign(usb, { tipo: null, placa: null, cadastro: null });
      const info = document.querySelector("#cfg-coletor-novo-corpo .dv-usb-placa"); if (info) { info.className = "dv-usb-placa"; info.innerHTML = "Porta trocada: clique em <strong>Ler placa</strong> (ou vá direto em Preparar)."; } }
    if (ev.target.id === "dv-fw-arquivo") { enviarFirmware(ev.target.files && ev.target.files[0]); ev.target.value = ""; }
  });

  // consulta so com o cartao visivel (a aba Sistema das Configuracoes aberta)
  function visivelCartao(id) { const c = $(id); return !!(c && c.offsetParent); }
  function visivel() { return ["cfg-dispositivos", "cfg-firmware", "cfg-coletor-novo", "cfg-setores"].some(visivelCartao); }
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
