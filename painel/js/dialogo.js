/*
 * Diálogos do painel (2.1.0): substituem alert(), confirm() e prompt()
 * do navegador por uma janela com o visual do painel (tema claro e escuro).
 *
 *   await Dialogo.aviso("Texto", { titulo, tipo: "info" | "sucesso" | "aviso" | "erro" })
 *   if (!await Dialogo.confirmar("Apagar X?", { titulo, ok, cancelar, perigo })) return;
 *   const v = await Dialogo.pedir("PIN:", { titulo, tipo: "password", valor, placeholder, ok });  // null = cancelou
 *
 * Um diálogo por vez (os outros esperam na fila). Esc ou clique fora = cancelar;
 * Enter = confirmar. O texto é sempre escapado: "\n\n" separa parágrafos e "\n"
 * quebra a linha. Linhas começadas por "ATENÇÃO" ganham destaque.
 */
(function () {
  "use strict";

  const fila = [];
  let aberto = false;
  let el = null;

  const ICONES = {
    info: '<circle cx="12" cy="12" r="9.5" stroke="currentColor" stroke-width="1.8"/><path d="M12 11v6M12 7.5v.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    sucesso: '<circle cx="12" cy="12" r="9.5" stroke="currentColor" stroke-width="1.8"/><path d="m7.5 12.5 3 3 6-6.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    aviso: '<path d="M12 3.5 2.8 19.5h18.4L12 3.5Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M12 10v4.5M12 17v.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    erro: '<circle cx="12" cy="12" r="9.5" stroke="currentColor" stroke-width="1.8"/><path d="m9 9 6 6M15 9l-6 6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    pergunta: '<circle cx="12" cy="12" r="9.5" stroke="currentColor" stroke-width="1.8"/><path d="M9.5 9.3a2.6 2.6 0 0 1 5 .9c0 1.8-2.5 2.2-2.5 3.8M12 17v.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  };

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function corpoHtml(texto) {
    return String(texto == null ? "" : texto).trim().split(/\n\s*\n/).map((p) => {
      const destaque = /^\s*ATENÇÃO/i.test(p);
      return `<p${destaque ? ' class="dlg-destaque"' : ""}>${esc(p.trim()).replace(/\n/g, "<br>")}</p>`;
    }).join("");
  }

  // "Apagar este período…?" -> botão "Apagar"; "Reiniciar X?" -> "Reiniciar"
  function verboInicial(texto) {
    const m = /^\s*([A-ZÀ-Ú][a-zà-ú]+(?:ar|er|ir))\b/.exec(String(texto || ""));
    return m ? m[1] : "";
  }
  const PERIGO = /^\s*(Apagar|Remover|Bloquear|Desativar|Encerrar|Descartar|Substituir)\b|apaga (a memória|os ciclos)|ATENÇÃO/i;

  function montar() {
    if (el) return el;
    const raiz = document.createElement("div");
    raiz.className = "modal-overlay dlg-overlay";
    raiz.id = "dlg-overlay";
    raiz.innerHTML =
      '<div class="modal dlg" role="alertdialog" aria-modal="true" aria-labelledby="dlg-titulo" aria-describedby="dlg-texto">' +
      '<div class="dlg-cab"><span class="dlg-icone" id="dlg-icone" aria-hidden="true"></span>' +
      '<div class="modal-title" id="dlg-titulo"></div></div>' +
      '<div class="dlg-texto" id="dlg-texto"></div>' +
      '<div class="dlg-campo" id="dlg-campo" hidden><input class="dlg-input" id="dlg-input" autocomplete="off"></div>' +
      '<div class="modal-foot dlg-botoes"><button class="btn" type="button" id="dlg-cancelar"></button>' +
      '<button class="btn primary" type="button" id="dlg-ok"></button></div></div>';
    document.body.appendChild(raiz);
    el = {
      raiz, caixa: raiz.firstChild, icone: raiz.querySelector("#dlg-icone"), titulo: raiz.querySelector("#dlg-titulo"),
      texto: raiz.querySelector("#dlg-texto"), campo: raiz.querySelector("#dlg-campo"), input: raiz.querySelector("#dlg-input"),
      ok: raiz.querySelector("#dlg-ok"), cancelar: raiz.querySelector("#dlg-cancelar"),
    };
    return el;
  }

  function proximo() {
    if (aberto || !fila.length) return;
    aberto = true;
    const { tipo, texto, op, resolver } = fila.shift();
    const d = montar();
    const foco = document.activeElement;
    const nivel = op.tipo && ICONES[op.tipo] ? op.tipo : (tipo === "confirmar" ? (op.perigo ? "aviso" : "pergunta") : tipo === "pedir" ? "pergunta" : "info");
    d.caixa.className = `modal dlg dlg-${nivel}${op.perigo ? " dlg-perigo" : ""}`;
    d.icone.innerHTML = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none">${ICONES[nivel]}</svg>`;
    d.titulo.textContent = op.titulo || (tipo === "aviso" ? ({ erro: "Não deu certo", aviso: "Atenção", sucesso: "Pronto" }[nivel] || "Aviso") : tipo === "pedir" ? "Informe" : "Confirmar");
    d.texto.innerHTML = corpoHtml(texto);
    d.campo.hidden = tipo !== "pedir";
    if (tipo === "pedir") {
      d.input.type = op.tipo === "password" ? "password" : "text";
      d.input.value = op.valor == null ? "" : String(op.valor);
      d.input.placeholder = op.placeholder || "";
    }
    d.cancelar.hidden = tipo === "aviso";
    d.cancelar.textContent = op.cancelar || "Cancelar";
    d.ok.textContent = op.ok || (tipo === "aviso" ? "OK" : tipo === "pedir" ? "OK" : verboInicial(texto) || "Confirmar");
    d.ok.className = "btn " + (op.perigo ? "tc-danger" : "primary");

    const fechar = (confirmou) => {
      document.removeEventListener("keydown", tecla, true);
      d.raiz.removeEventListener("mousedown", fora);
      d.ok.onclick = d.cancelar.onclick = null;
      d.raiz.classList.remove("visible");
      aberto = false;
      try { if (foco && foco.focus && document.contains(foco)) foco.focus(); } catch (e) { /* sem foco anterior */ }
      if (tipo === "aviso") resolver();
      else if (tipo === "pedir") resolver(confirmou ? d.input.value : null);
      else resolver(!!confirmou);
      setTimeout(proximo, 0);
    };
    const tecla = (ev) => {
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); fechar(tipo === "aviso"); }
      else if (ev.key === "Enter" && !(ev.target && ev.target.tagName === "BUTTON" && ev.target !== d.ok)) { ev.preventDefault(); ev.stopPropagation(); fechar(true); }
      else if (ev.key === "Tab") {  // o foco fica dentro do diálogo
        const itens = [d.input, d.cancelar, d.ok].filter((x) => !x.hidden && !(x === d.input && d.campo.hidden));
        const i = itens.indexOf(document.activeElement);
        ev.preventDefault();
        itens[(i + (ev.shiftKey ? itens.length - 1 : 1)) % itens.length].focus();
      }
    };
    const fora = (ev) => { if (ev.target === d.raiz) fechar(tipo === "aviso"); };
    d.ok.onclick = () => fechar(true);
    d.cancelar.onclick = () => fechar(false);
    document.addEventListener("keydown", tecla, true);
    d.raiz.addEventListener("mousedown", fora);
    d.raiz.classList.add("visible");
    // perigo: o foco começa em "Cancelar" (Enter sem querer não apaga nada)
    setTimeout(() => (tipo === "pedir" ? d.input : op.perigo ? d.cancelar : d.ok).focus(), 0);
  }

  function abrir(tipo, texto, op) {
    op = Object.assign({}, op || {});
    if (tipo === "confirmar" && op.perigo == null) op.perigo = PERIGO.test(String(texto || ""));
    return new Promise((resolver) => { fila.push({ tipo, texto, op, resolver }); proximo(); });
  }

  window.Dialogo = {
    aviso: (texto, op) => abrir("aviso", texto, op),
    erro: (texto, op) => abrir("aviso", texto, Object.assign({ tipo: "erro" }, op)),
    confirmar: (texto, op) => abrir("confirmar", texto, op),
    pedir: (texto, op) => abrir("pedir", texto, op),
  };
})();
