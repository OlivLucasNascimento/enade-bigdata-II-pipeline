/* Funções puras da interface (testadas em frontend/tests/util.test.js com `node --test`). */
(function (raiz) {
  "use strict";

  function semAcento(s) {
    return Array.from(String(s)).map((c) => c.normalize("NFD")[0]).join("").toLowerCase();
  }

  function escaparHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  /* O highlight do Elasticsearch vem como texto com <em>…</em>. Escapa TUDO e só então
     devolve as tags <em>, para que HTML vindo dos dados nunca seja interpretado (XSS). */
  function renderHighlight(s) {
    return escaparHtml(s).replace(/&lt;em&gt;/g, "<em>").replace(/&lt;\/em&gt;/g, "</em>");
  }

  /* URL da imagem a partir de midias[].arquivo ("data/midias/a3_paginas/x.png"). */
  function caminhoMidia(arquivo, base) {
    if (!arquivo) return null;
    const rel = String(arquivo).replace(/\\/g, "/").replace(/^\/+/, "").replace(/^data\/midias\//, "");
    const partes = rel.split("/");
    if (partes.includes("..") || partes.includes("")) return null;
    return base.replace(/\/$/, "") + "/" + partes.map(encodeURIComponent).join("/");
  }

  /* O texto extraído de PDF vem quebrado em linhas curtas. Junta as linhas num parágrafo,
     preservando quebra antes de itens de lista (I., II., a), 1.) e parágrafos em branco. */
  const MARCADOR = /^(?:[IVX]+\s*[.)-]|[a-eA-E]\)|\d+\s*[.)]|[•\-–])\s/;
  function juntarLinhas(texto) {
    let saida = "";
    String(texto || "").replace(/\r/g, "").split("\n").forEach((bruta) => {
      const l = bruta.trim();
      if (!l) { if (saida && !saida.endsWith("\n\n")) saida += "\n\n"; return; }
      if (!saida || saida.endsWith("\n")) saida += l;
      else if (MARCADOR.test(l)) saida += "\n" + l;
      else saida += " " + l;
    });
    return saida.trim();
  }

  function montarQuery(params) {
    const u = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== null && v !== undefined && v !== "") u.set(k, v);
    });
    return u.toString();
  }

  function paginasVisiveis(atual, total, max) {
    max = max || 5;
    let ini = Math.max(1, atual - Math.floor(max / 2));
    const fim = Math.min(total, ini + max - 1);
    ini = Math.max(1, fim - max + 1);
    const r = [];
    for (let i = ini; i <= fim; i++) r.push(i);
    return r;
  }

  /* ---- busca simulada (espelha enade_cliente/busca_demo.py) ---- */
  function fragmentos(texto, termos, maxFrag, janela) {
    maxFrag = maxFrag || 3; janela = janela || 110;
    const norm = semAcento(texto);
    if (norm.length !== texto.length) return [];
    const spans = [];
    termos.forEach((t) => {
      let i = norm.indexOf(t);
      while (i !== -1) { spans.push([i, i + t.length]); i = norm.indexOf(t, i + t.length); }
    });
    if (!spans.length) return [];
    spans.sort((a, b) => a[0] - b[0]);
    const saida = [];
    let usado = -1;
    for (const [ini] of spans) {
      if (ini < usado) continue;
      const a = Math.max(0, ini - Math.floor(janela / 2)), b = Math.min(texto.length, ini + janela);
      let out = "", cursor = a;
      spans.filter(([s, e]) => s >= a && e <= b).forEach(([s, e]) => {
        if (s < cursor) return;
        out += texto.slice(cursor, s) + "<em>" + texto.slice(s, e) + "</em>";
        cursor = e;
      });
      out += texto.slice(cursor, b);
      saida.push((a > 0 ? "…" : "") + out.replace(/\n/g, " ") + (b < texto.length ? "…" : ""));
      usado = b;
      if (saida.length >= maxFrag) break;
    }
    return saida;
  }

  function contar(itens, campo) {
    const m = new Map();
    itens.forEach((q) => { const v = q[campo]; if (v !== null && v !== undefined && v !== "") m.set(v, (m.get(v) || 0) + 1); });
    return Array.from(m, ([chave, total]) => ({ chave, total }))
      .sort((a, b) => b.total - a.total || String(a.chave).localeCompare(String(b.chave)));
  }

  function textoBusca(q) {
    return [q.enunciado || "", q.texto_base || ""].concat((q.alternativas || []).map((a) => a.texto || "")).join("\n");
  }

  function buscaMock(questoes, p) {
    const termos = semAcento((p.q || "").trim()).split(/\s+/).filter(Boolean);
    const achados = [];
    questoes.forEach((q) => {
      if (p.curso && q.curso !== p.curso) return;
      if (p.area && q.area !== p.area) return;
      if (p.tipo_questao && q.tipo_questao !== p.tipo_questao) return;
      if (p.ano && String(q.ano) !== String(p.ano)) return;
      let score = 1, frag = [];
      if (termos.length) {
        const norm = semAcento(textoBusca(q));
        if (!termos.every((t) => norm.includes(t))) return;
        score = termos.reduce((s, t) => s + norm.split(t).length - 1, 0);
        frag = fragmentos(q.enunciado || "", termos);
        if (!frag.length) frag = fragmentos(textoBusca(q), termos);
      }
      achados.push({ score, q, frag });
    });
    achados.sort((a, b) => b.score - a.score || (b.q.ano || 0) - (a.q.ano || 0) ||
      String(a.q.curso).localeCompare(String(b.q.curso)) || (a.q.numero_questao || 0) - (b.q.numero_questao || 0));
    const tamanho = Math.max(1, Math.min(50, parseInt(p.tamanho, 10) || 10));
    const paginas = Math.max(1, Math.ceil(achados.length / tamanho));
    const pagina = Math.max(1, Math.min(paginas, parseInt(p.pagina, 10) || 1));
    const resultados = achados.slice((pagina - 1) * tamanho, pagina * tamanho).map(({ score, q, frag }) => {
      const item = Object.assign({}, q, { score });
      if (frag.length) item.highlight = { enunciado: frag };
      return item;
    });
    const todos = achados.map((a) => a.q);
    return {
      total: achados.length, pagina, tamanho, paginas, resultados,
      agregacoes: { por_curso: contar(todos, "curso"), por_ano: contar(todos, "ano"),
                    por_area: contar(todos, "area"), por_tipo: contar(todos, "tipo_questao") },
    };
  }

  const api = { semAcento, escaparHtml, renderHighlight, caminhoMidia, juntarLinhas, montarQuery, paginasVisiveis,
                fragmentos, buscaMock, contar };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else raiz.ENADE_UTIL = api;
})(typeof window !== "undefined" ? window : globalThis);
