// Configuração da interface. Para usar a API real: abra a página com ?mock=0
// ou troque MOCK para false abaixo.
window.ENADE_CONFIG = {
  API_BASE: "",            // rotas de busca da API do Integrante 1 (/questoes, /filtros, /questoes/{id})
  CARRINHO_BASE: "/api/carrinho",  // lista por sessão (Redis) e exportação
  MIDIAS_BASE: "/midias",  // rota que serve data/midias (arquivos PNG das questões)
  MOCK: true,              // true = dados simulados no navegador, sem backend
};
(function () {
  const m = new URLSearchParams(location.search).get("mock");
  if (m === "0") window.ENADE_CONFIG.MOCK = false;
  if (m === "1") window.ENADE_CONFIG.MOCK = true;
})();
