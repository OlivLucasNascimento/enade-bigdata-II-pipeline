const test = require("node:test");
const assert = require("node:assert/strict");
const U = require("../util.js");

const DADOS = [
  { id: "1", ano: 2023, curso: "Agronomia", area: "Agronomia", tipo_questao: "objetiva", numero_questao: 1,
    enunciado: "A adubação do solo influencia a produção.", alternativas: [{ letra: "A", texto: "Solo ácido" }] },
  { id: "2", ano: 2023, curso: "Arquitetura e Urbanismo", area: "Arquitetura", tipo_questao: "objetiva", numero_questao: 2,
    enunciado: "O uso do solo nas cidades e o solo urbano.", alternativas: [] },
  { id: "3", ano: 2021, curso: "Agronomia", area: "Agronomia", tipo_questao: "discursiva", numero_questao: 3,
    enunciado: "Explique clima e safra.", alternativas: [] },
];

test("renderHighlight aceita <mark> da API e escapa o resto", () => {
  assert.equal(U.renderHighlight("a <mark>solo</mark> <b>x</b>"), "a <mark>solo</mark> &lt;b&gt;x&lt;/b&gt;");
});

test("renderHighlight escapa HTML e preserva apenas <em>", () => {
  assert.equal(U.renderHighlight("a <em>solo</em> <script>alert(1)</script> & b"),
    "a <em>solo</em> &lt;script&gt;alert(1)&lt;/script&gt; &amp; b");
  assert.equal(U.renderHighlight('<img src=x onerror="x()">'), "&lt;img src=x onerror=&quot;x()&quot;&gt;");
});

test("semAcento mantém o tamanho do texto", () => {
  assert.equal(U.semAcento("Adubação Ç"), "adubacao c");
  assert.equal(U.semAcento("Adubação").length, "Adubação".length);
});

test("caminhoMidia remove data/midias e recusa '..'", () => {
  assert.equal(U.caminhoMidia("data/midias/a3_paginas/x p03.png", "/midias"), "/midias/a3_paginas/x%20p03.png");
  assert.equal(U.caminhoMidia("data\\midias\\a\\b.png", "/midias/"), "/midias/a/b.png");
  assert.equal(U.caminhoMidia("data/midias/../../segredo.png", "/midias"), null);
  assert.equal(U.caminhoMidia(null, "/midias"), null);
});

test("montarQuery ignora vazios", () => {
  assert.equal(U.montarQuery({ q: "solo", curso: "", ano: null, pagina: 2 }), "q=solo&pagina=2");
});

test("paginasVisiveis", () => {
  assert.deepEqual(U.paginasVisiveis(1, 10), [1, 2, 3, 4, 5]);
  assert.deepEqual(U.paginasVisiveis(10, 10), [6, 7, 8, 9, 10]);
  assert.deepEqual(U.paginasVisiveis(1, 2), [1, 2]);
});

test("busca mock: sem acento, destaque, relevância e interdisciplinaridade", () => {
  const r = U.buscaMock(DADOS, { q: "SOLO" });
  assert.equal(r.total, 2);
  assert.deepEqual(new Set(r.resultados.map((x) => x.curso)), new Set(["Agronomia", "Arquitetura e Urbanismo"]));
  assert.ok(r.resultados[0].score >= r.resultados[1].score);
  assert.match(r.resultados[0].highlight.enunciado[0], /<em>solo<\/em>/i);
  assert.equal(U.buscaMock(DADOS, { q: "adubacao" }).total, 1);
});

test("busca mock: filtros, agregações e paginação", () => {
  const r = U.buscaMock(DADOS, { curso: "Agronomia", ano: "2021" });
  assert.equal(r.total, 1);
  const todos = U.buscaMock(DADOS, { tamanho: 2, pagina: 2 });
  assert.equal(todos.paginas, 2);
  assert.equal(todos.resultados.length, 1);
  assert.equal(todos.agregacoes.por_curso.find((a) => a.chave === "Agronomia").total, 2);
  assert.equal(U.buscaMock(DADOS, { q: "inexistente" }).total, 0);
});

test("juntarLinhas junta quebras de PDF mas preserva itens de lista e parágrafos", () => {
  const t = "O crescimento das cidades\npromove a demanda.\nI. Primeiro item\nII. Segundo\ncontinua aqui.\n\nNovo parágrafo.";
  assert.equal(U.juntarLinhas(t), "O crescimento das cidades promove a demanda.\nI. Primeiro item\nII. Segundo continua aqui.\n\nNovo parágrafo.");
  assert.equal(U.juntarLinhas(null), "");
});
