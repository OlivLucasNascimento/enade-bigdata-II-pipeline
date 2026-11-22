/* Camada de acesso a dados. Mesma interface em dois modos:
   - real: chama a API (docs/CONTRATO_API_CLIENTE.md);
   - mock: tudo no navegador (dados de mock/questoes.js, lista em localStorage). */
(function (raiz) {
  "use strict";
  const U = raiz.ENADE_UTIL, CFG = raiz.ENADE_CONFIG;

  async function json(resp) {
    if (!resp.ok) {
      let detalhe = "";
      try { detalhe = (await resp.json()).detail || ""; } catch (_) { /* corpo vazio */ }
      const e = new Error(detalhe || `Erro ${resp.status}`);
      e.status = resp.status;
      throw e;
    }
    return resp.json();
  }

  const opcoes = (extra) => Object.assign({ credentials: "same-origin" }, extra);

  const real = {
    modo: "API",
    async buscar(params) {
      const t0 = performance.now();
      const resp = await fetch(`${CFG.API_BASE}/questoes?${U.montarQuery(params)}`, opcoes());
      const dados = await json(resp);
      return { dados, ms: Math.round(performance.now() - t0), cache: resp.headers.get("X-Cache"),
               ttl: resp.headers.get("X-Cache-TTL") };
    },
    async filtros() { return json(await fetch(`${CFG.API_BASE}/filtros`, opcoes())); },
    async listar() { return json(await fetch(`${CFG.API_BASE}/carrinho`, opcoes())); },
    async adicionar(id) { return json(await fetch(`${CFG.API_BASE}/carrinho/${id}`, opcoes({ method: "POST" }))); },
    async remover(id) { return json(await fetch(`${CFG.API_BASE}/carrinho/${id}`, opcoes({ method: "DELETE" }))); },
    async limpar() { return json(await fetch(`${CFG.API_BASE}/carrinho`, opcoes({ method: "DELETE" }))); },
    exportar(formato) { location.href = `${CFG.API_BASE}/carrinho/exportar?formato=${formato}`; },
    pdfDisponivel: true,
  };

  const CHAVE = "enade_mock_carrinho";
  const lerIds = () => { try { return JSON.parse(localStorage.getItem(CHAVE)) || []; } catch (_) { return []; } };
  const gravarIds = (ids) => { try { localStorage.setItem(CHAVE, JSON.stringify(ids)); } catch (_) { /* modo privado */ } };
  const todas = () => raiz.MOCK_QUESTOES || [];
  const atraso = () => new Promise((r) => setTimeout(r, 60));

  const mock = {
    modo: "SIMULADO",
    async buscar(params) {
      const t0 = performance.now();
      await atraso();
      return { dados: U.buscaMock(todas(), params), ms: Math.round(performance.now() - t0), cache: null, ttl: null };
    },
    async filtros() {
      const t = todas();
      return { curso: U.contar(t, "curso"), ano: U.contar(t, "ano").sort((a, b) => a.chave - b.chave),
               area: U.contar(t, "area"), tipo_questao: U.contar(t, "tipo_questao") };
    },
    async listar() {
      const ids = lerIds();
      const por = new Map(todas().map((q) => [q.id, q]));
      return { total: ids.length, ids, questoes: ids.map((i) => por.get(i)).filter(Boolean) };
    },
    async adicionar(id) {
      const ids = lerIds();
      const nova = !ids.includes(id);
      if (nova) gravarIds(ids.concat(id));
      return { adicionada: nova, total: lerIds().length };
    },
    async remover(id) {
      const ids = lerIds(), novo = ids.filter((i) => i !== id);
      gravarIds(novo);
      return { removida: novo.length !== ids.length, total: novo.length };
    },
    async limpar() { gravarIds([]); return { total: 0 }; },
    async exportar(formato) {
      if (formato !== "json") return;
      const { questoes } = await this.listar();
      const blob = new Blob([JSON.stringify({ formato: "enade-lista-questoes", versao: 1, total: questoes.length,
        gerado_em: new Date().toISOString(), questoes }, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "questoes_enade.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    },
    pdfDisponivel: false,
  };

  raiz.ENADE_API = CFG.MOCK ? mock : real;
})(window);
