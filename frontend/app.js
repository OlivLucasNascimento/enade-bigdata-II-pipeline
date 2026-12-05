/* Interface ENADE: busca, filtros, resultados com destaque, paginação, lista e exportação. */
(function () {
  "use strict";
  const U = window.ENADE_UTIL, API = window.ENADE_API, CFG = window.ENADE_CONFIG;
  const $ = (id) => document.getElementById(id);
  const TAMANHO = 10;
  const FILTROS = { curso: "f-curso", ano: "f-ano", area: "f-area", tipo_questao: "f-tipo" };

  const estado = { params: { pagina: 1 }, ids: new Set(), ordem: [], questoes: new Map(), seq: 0 };

  function el(tag, attrs, ...filhos) {
    const n = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (v !== false && v !== null && v !== undefined) n.setAttribute(k, v);
    });
    filhos.flat().forEach((f) => { if (f !== null && f !== undefined) n.append(f.nodeType ? f : document.createTextNode(f)); });
    return n;
  }
  const tag = (texto, classe) => el("span", { class: "tag" + (classe ? " " + classe : ""), text: texto });
  const resumo = (t, n) => { t = String(t || "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n).trimEnd() + "…" : t; };

  // ---------- estado <-> formulário <-> URL ----------
  function lerUrl() {
    const u = new URLSearchParams(location.search);
    const p = { pagina: parseInt(u.get("pagina"), 10) || 1 };
    ["q", ...Object.keys(FILTROS)].forEach((k) => { if (u.get(k)) p[k] = u.get(k); });
    estado.params = p;
  }
  function paraFormulario() {
    $("q").value = estado.params.q || "";
    Object.entries(FILTROS).forEach(([k, id]) => { $(id).value = estado.params[k] || ""; });
  }
  function doFormulario() {
    const p = { pagina: 1 };
    if ($("q").value.trim()) p.q = $("q").value.trim();
    Object.entries(FILTROS).forEach(([k, id]) => { if ($(id).value) p[k] = $(id).value; });
    estado.params = p;
  }
  function gravarUrl() {
    const base = Object.assign({}, estado.params);
    if (base.pagina === 1) delete base.pagina;
    const mock = new URLSearchParams(location.search).get("mock");
    const qs = U.montarQuery(Object.assign({}, base, mock !== null ? { mock } : {}));
    history.replaceState(null, "", qs ? "?" + qs : location.pathname);
  }

  // ---------- filtros ----------
  async function carregarFiltros() {
    const f = await API.filtros();
    Object.entries(FILTROS).forEach(([k, id]) => {
      const sel = $(id);
      (f[k] || []).forEach((o) => sel.append(el("option", { value: o.chave, text: `${o.chave} (${o.total})` })));
    });
  }

  // ---------- resultados ----------
  function fragmentos(q) {
    const h = q.highlight ? Object.values(q.highlight).flat().slice(0, 3) : [];
    return h;
  }

  function figuras(q) {
    return (q.midias || []).filter((m) => m && m.arquivo).map((m) => {
      const url = U.caminhoMidia(m.arquivo, CFG.MIDIAS_BASE);
      const legenda = m.descricao || (m.pagina ? `Página ${m.pagina} da prova` : "Imagem da questão");
      const falta = () => el("div", { class: "img-falta", text: `Imagem indisponível: ${m.arquivo}` });
      if (!url) return falta();
      const img = el("img", { src: url, alt: legenda, loading: "lazy" });
      const fig = el("figure", {}, img, el("figcaption", { text: legenda }));
      img.addEventListener("error", () => fig.replaceWith(falta()));
      return fig;
    });
  }

  function cartao(q) {
    const naLista = estado.ids.has(q.id);
    const trechos = fragmentos(q);
    const trecho = el("p", { class: "trecho" });
    if (trechos.length) trecho.innerHTML = trechos.map(U.renderHighlight).join(" ");  // escapado por renderHighlight
    else trecho.textContent = resumo(q.enunciado, 320);

    const completo = (d) => {
      const alts = (d.alternativas || []).length
        ? el("ul", { class: "alternativas" }, d.alternativas.map((a) =>
            el("li", { class: a.letra === d.gabarito ? "certa" : "", text: `${a.letra}) ${a.texto}` })))
        : null;
      const gab = d.tipo_questao === "objetiva"
        ? el("p", { class: "gabarito", text: d.gabarito ? `Gabarito: ${d.gabarito}` : "Gabarito não vinculado" }) : null;
      return [d.texto_base ? el("div", { class: "conteudo", text: U.juntarLinhas(d.texto_base) }) : null,
              el("div", { class: "conteudo", text: U.juntarLinhas(d.enunciado) }), alts, gab, figuras(d)];
    };
    const corpo = el("div", { class: "corpo-detalhe" });
    const detalhes = el("details", {}, el("summary", { text: "Ver questão completa" }), corpo);
    let carregado = false;
    detalhes.addEventListener("toggle", async () => {
      if (!detalhes.open || carregado) return;
      carregado = true;
      if (!q.resumo) { corpo.replaceChildren(...completo(q).filter(Boolean)); return; }
      corpo.textContent = "Carregando…";
      try {
        const d = await API.detalhe(q.id);
        corpo.replaceChildren(...completo(d).filter(Boolean));
      } catch (e) {
        carregado = false;
        corpo.textContent = `Não foi possível carregar a questão: ${e.message}`;
      }
    });

    const btn = el("button", { class: "btn-add", type: "button", "aria-pressed": String(naLista),
      text: naLista ? "Na lista ✓" : "Adicionar à lista", onclick: () => alternar(q.id) });

    return el("li", { class: "cartao" + (naLista ? " na-lista" : ""), "data-id": q.id },
      el("div", { class: "meta" },
        el("span", { class: "titulo-q", text: `Q${q.numero_questao}` }), tag(`ENADE ${q.ano}`), tag(q.curso), tag(q.tipo_questao),
        q.pendente_revisao ? tag("rascunho", "rascunho") : null, q.anulada ? tag("anulada", "anulada") : null),
      trecho,
      detalhes,
      el("div", { class: "rodape-q" }, btn));
  }

  function renderResultados({ dados, ms, cache, ttl }) {
    const lista = $("resultados");
    lista.replaceChildren(...dados.resultados.map(cartao));
    const st = $("status");
    st.className = "status";
    st.replaceChildren(...[
      dados.total ? `${dados.total} questão(ões) · página ${dados.pagina} de ${dados.paginas} · ${ms} ms`
                  : "Nenhuma questão encontrada para esses critérios.",
      cache ? el("span", { class: "badge " + cache, text: `cache ${cache}` }) : null,
      cache === "HIT" && ttl ? ` (expira em ${ttl} s)` : null].filter(Boolean));
    renderPaginacao(dados);
  }

  function renderPaginacao({ pagina, paginas }) {
    const nav = $("paginacao");
    if (paginas <= 1) return nav.replaceChildren();
    const ir = (n) => () => { estado.params.pagina = n; buscar(); window.scrollTo({ top: 0, behavior: "smooth" }); };
    const botao = (rotulo, n, off, atual) => el("button", { type: "button", text: rotulo, disabled: off || null,
      "aria-current": atual ? "page" : null, "aria-label": atual ? `Página ${n}` : null, onclick: ir(n) });
    nav.replaceChildren(botao("‹ Anterior", pagina - 1, pagina <= 1),
      ...U.paginasVisiveis(pagina, paginas).map((n) => botao(String(n), n, false, n === pagina)),
      botao("Próxima ›", pagina + 1, pagina >= paginas));
  }

  async function buscar() {
    const minha = ++estado.seq;
    const st = $("status");
    st.className = "status";
    st.textContent = "Buscando…";
    gravarUrl();
    try {
      const r = await API.buscar(Object.assign({ tamanho: TAMANHO }, estado.params));
      if (minha !== estado.seq) return;  // chegou uma busca mais nova
      r.dados.resultados.forEach((q) => estado.questoes.set(q.id, q));
      renderResultados(r);
    } catch (e) {
      if (minha !== estado.seq) return;
      st.className = "status erro";
      st.textContent = `Não foi possível buscar: ${e.message}`;
      $("resultados").replaceChildren();
      $("paginacao").replaceChildren();
    }
  }

  // ---------- lista (carrinho) ----------
  async function atualizarLista() {
    const r = await API.listar();
    estado.ids = new Set(r.ids);
    estado.ordem = r.ids;
    (r.questoes || []).forEach((q) => estado.questoes.set(q.id, q));
    renderLista();
  }

  function renderLista() {
    const n = estado.ordem.length;
    $("contador").textContent = n;
    $("contador-painel").textContent = `(${n})`;
    $("lista-vazia").hidden = n > 0;
    $("exp-json").disabled = n === 0;
    $("exp-pdf").disabled = n === 0 || !API.pdfDisponivel;
    $("exp-pdf").title = API.pdfDisponivel ? "" : "O PDF é gerado pelo servidor (use ?mock=0 com a API ligada)";
    $("limpar-lista").hidden = n === 0;
    $("itens-lista").replaceChildren(...estado.ordem.map((id) => {
      const q = estado.questoes.get(id);
      return el("li", {},
        el("div", {}, q ? `Q${q.numero_questao} · ${q.curso} ${q.ano}` : `Questão ${id.slice(0, 8)}…`,
          q ? el("div", { class: "vazio", text: resumo(q.enunciado, 70) }) : null),
        el("button", { class: "rm", type: "button", "aria-label": "Remover da lista", text: "×", onclick: () => alternar(id) }));
    }));
  }

  function atualizarMarcas() {
    document.querySelectorAll(".cartao[data-id]").forEach((c) => {
      const dentro = estado.ids.has(c.dataset.id);
      c.classList.toggle("na-lista", dentro);
      const b = c.querySelector(".btn-add");
      b.setAttribute("aria-pressed", String(dentro));
      b.textContent = dentro ? "Na lista ✓" : "Adicionar à lista";
    });
  }

  async function alternar(id) {
    try {
      if (estado.ids.has(id)) await API.remover(id); else await API.adicionar(id);
      await atualizarLista();
      atualizarMarcas();
    } catch (e) {
      $("status").className = "status erro";
      $("status").textContent = `Lista: ${e.message}`;
    }
  }

  // ---------- inicialização ----------
  function ligarEventos() {
    $("form-busca").addEventListener("submit", (e) => { e.preventDefault(); doFormulario(); buscar(); });
    Object.values(FILTROS).forEach((id) => $(id).addEventListener("change", () => { doFormulario(); buscar(); }));
    $("limpar-filtros").addEventListener("click", () => { estado.params = { pagina: 1 }; paraFormulario(); buscar(); });
    $("exp-json").addEventListener("click", () => API.exportar("json"));
    $("exp-pdf").addEventListener("click", () => API.exportar("pdf"));
    $("limpar-lista").addEventListener("click", async () => { await API.limpar(); await atualizarLista(); atualizarMarcas(); });
    const painel = $("painel-lista"), abrir = $("abrir-lista");
    const alternarPainel = (aberto) => { painel.classList.toggle("aberto", aberto); abrir.setAttribute("aria-expanded", String(aberto)); };
    abrir.addEventListener("click", () => alternarPainel(!painel.classList.contains("aberto")));
    $("fechar-lista").addEventListener("click", () => alternarPainel(false));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") alternarPainel(false); });
  }

  async function iniciar() {
    $("modo").textContent = "dados: " + API.modo;
    ligarEventos();
    lerUrl();
    try {
      await Promise.all([carregarFiltros(), atualizarLista()]);
    } catch (e) {
      $("status").className = "status erro";
      $("status").textContent = `Falha ao carregar filtros/lista: ${e.message}`;
    }
    paraFormulario();
    buscar();
  }

  iniciar();
})();
