# Segurança e integração — RF22 a RF25

## 1. Objetivo

Implementação de autenticação entre serviços com Kerberos,
autenticação de usuários com LDAP e controle de acesso
por perfil na API FastAPI.

## 2. Tecnologias

- MIT Kerberos 5.
- Apache Kafka 3.9.1 com SASL/GSSAPI.
- Elasticsearch 8.17.0 com Kerberos/SPNEGO.
- OpenLDAP com TLS.
- FastAPI e ldap3.
- Python 3.12.
- Docker Compose.
- Pytest.

## 3. Pré-requisitos

- Docker Desktop com Docker Compose.
- Python 3.12.
- OpenSSL.
- PowerShell.
- Ambiente virtual Python ativo.

Instalar dependências:

    python -m pip install -r requirements-pipeline.txt
    python -m pip install -r requirements-api.txt
    python -m pip install -r requirements-seguranca.txt

As dependências Kerberos para Python são instaladas
na imagem Linux Dockerfile.client.

## 4. Configuração inicial LDAP

Gerar certificados locais:

    powershell -ExecutionPolicy Bypass -File infra/ldap/gerar_certificados.ps1

Definir uma senha administrativa local:

    $env:LDAP_ADMIN_PASSWORD = [guid]::NewGuid().ToString("N")

Iniciar LDAP:

    docker compose -p enade-seguranca -f compose.seguranca.yaml up -d

Aguardar a inicialização do serviço.

Cadastrar usuários:

    python infra/ldap/criar_usuarios.py

Aplicar permissões:

    powershell -ExecutionPolicy Bypass -File infra/ldap/configurar_permissoes.ps1

As senhas dos usuários são solicitadas interativamente.
Não devem ser registradas no Git.

## 5. Configuração inicial Kerberos

Criar diretório local:

    New-Item -ItemType Directory -Force infra/kerberos/keytabs

Definir senhas administrativas para uma instalação nova:

    $env:KRB5_MASTER_PASSWORD = [guid]::NewGuid().ToString("N")
    $env:ELASTIC_PASSWORD = [guid]::NewGuid().ToString("N")

Iniciar primeiro o KDC:

    docker compose -p enade-kerberos -f compose.kerberos.yaml up -d --build kerberos

Aguardar a criação dos principals e keytabs:

    docker logs enade-kerberos

Iniciar Kafka e Elasticsearch:

    docker compose -p enade-kerberos -f compose.kerberos.yaml up -d kafka elasticsearch

Aguardar a inicialização dos serviços.

Configurar papéis do Elasticsearch:

    docker cp infra/kerberos/scripts/configurar_elasticsearch.sh enade-elasticsearch-seguro:/tmp/configurar_elasticsearch.sh
    docker exec enade-elasticsearch-seguro bash /tmp/configurar_elasticsearch.sh

Preservar as credenciais administrativas de instalações
existentes em armazenamento local seguro.

## 6. Identidades Kerberos

- Realm: ENADE.LOCAL.
- kafka/kafka@ENADE.LOCAL: serviço Kafka.
- HTTP/elasticsearch@ENADE.LOCAL: serviço Elasticsearch.
- pipeline@ENADE.LOCAL: cliente de processamento.
- api@ENADE.LOCAL: cliente de consulta.

A identidade da API possui acesso de leitura ao acervo.
A identidade do pipeline possui permissões de indexação
nos índices autorizados.

## 7. Perfis e permissões

Estudante:

- Listagem e busca de questões.
- Busca interdisciplinar.
- Consulta de filtros.
- Consulta de detalhes e alternativas.
- Sem acesso ao campo gabarito nas respostas da API.
- Acesso às estatísticas rejeitado com HTTP 403.

Professor:

- Todas as consultas disponíveis ao estudante.
- Acesso aos gabaritos.
- Acesso às estatísticas.

Sem autenticação ou com credenciais inválidas: HTTP 401.
Perfil sem autorização: HTTP 403.
Serviço LDAP indisponível: HTTP 503.

## 8. Indexação segura para testes

Iniciar cliente Python:

    docker compose -p enade-kerberos -f compose.kerberos.yaml run --rm --no-deps python-client

Dentro do container Linux:

    kinit -kt /run/kerberos/pipeline.keytab pipeline@ENADE.LOCAL
    python scripts/semear_indice_api_teste.py --es-url http://elasticsearch:9200
    kdestroy
    exit

O índice de teste é separado dos índices originais V1 a V4.

## 9. Validação da API

Iniciar cliente da API:

    docker compose -p enade-kerberos -f compose.kerberos.yaml run --rm --no-deps python-api-client

Dentro do container Linux:

    kinit -kt /run/kerberos/api.keytab api@ENADE.LOCAL

Consultar a saúde da API:

    python -c "from fastapi.testclient import TestClient; from enade_api.main import app; r = TestClient(app).get('/saude'); print(r.status_code, r.json())"

Encerrar:

    kdestroy
    exit

## 10. Testes e resultados

- Baseline da API: 140 testes aprovados.
- Implementacao inicial de seguranca: 191 testes aprovados.
- Novos testes de seguranca nessa etapa: 51.
- Integracao das contribuicoes: 286 testes aprovados.
- Integracao final: 312 testes aprovados, zero falhas.
- Tempo da suite final: 16,19 segundos.
- Integracao real LDAP, FastAPI e Elasticsearch: 23/23 no V4.
- Indexacao autenticada inicial: 80 documentos.
- Indexacao V4 protegida: 280 documentos.
- Zero documentos faltantes, divergentes ou mensagens na DLQ.
- Kafka: producao e consumo com autenticacao mutua.
- Elasticsearch: leitura autorizada e escrita da API rejeitada.
- LDAP: TLS com validacao de certificado.
- Cache Redis: funcionamento confirmado manualmente.
- Carrinho e exportacao: autorizacao validada por testes.
- Estudante: buscas sem gabaritos e HTTP 403 nas rotas restritas.
- Professor: acesso autorizado aos gabaritos e rotas restritas.

Executar testes automatizados:

    python -m pytest -q -rs

## 11. Proteção de segredos — RNF08

- Senhas administrativas por variáveis de ambiente.
- Senhas de usuários solicitadas interativamente.
- Senhas LDAP armazenadas com hash SSHA e salt.
- Certificados e keytabs gerados localmente.
- Exclusão de credenciais pelo .gitignore e .dockerignore.
- Montagem seletiva de keytabs nos containers.
- Nenhuma senha real deve ser registrada nas evidências.

## 12. Evidências

- evidencias/I3_baseline_testes.txt
- evidencias/I3_testes_finais.txt
- evidencias/I3_integracao_seguranca.txt
- evidencias/I3_kerberos_elasticsearch.txt
- evidencias/I3_kerberos_kafka_rejeicao.txt
- evidencias/I3_kerberos_python.txt
- evidencias/I3_kerberos_kafka_mutuo.txt
- evidencias/I3_demonstracao_seguranca.txt
- evidencias/I3_integracao_v4_seguranca.txt
- evidencias/I3_v4_kerberos_preflight.json
- evidencias/I3_v4_kerberos_verificacao.json

- evidencias/I3_testes_pre_integracao_final.txt
- evidencias/I3_testes_integracao_carrinho.txt
- evidencias/I3_integracao_final.txt

## 13. Limitacoes

- Ambiente academico isolado.
- Kafka utiliza SASL_PLAINTEXT com GSSAPI.
- Elasticsearch utiliza Kerberos sobre HTTP sem TLS.
- HTTP Basic da API requer HTTPS para exposicao em rede.
- Redis deve permanecer restrito ao ambiente de laboratorio.
- SSHA e um mecanismo legado utilizado neste laboratorio.
- Elasticsearch utiliza licenca trial para Kerberos.
- Exportacoes JSON/PDF validadas por testes automatizados,
  sem demonstracao final com todos os servicos reais.
- Separacao do cache por perfil implementada, mas nao aferida
  isoladamente na demonstracao final.
- Conteudo das imagens nao auditado individualmente.
- Instalacao completa em clone limpo ainda nao validada.
- O compose original foi preservado.

## 14. Executar a aplicacao integrada

Pre-requisitos:

- Infraestrutura Kerberos, Elasticsearch e LDAP configurada
  conforme as secoes anteriores deste documento.
- Variaveis administrativas definidas localmente.
- Indice enade-questoes-v4 previamente carregado.
- Pasta de dados disponivel localmente.

No PowerShell, na raiz do repositorio:

    docker compose up -d --no-deps redis

Conectar o Redis a rede do ambiente seguro (uma unica vez):

    docker network connect --alias redis enade-kerberos_default enade-big-data-ii-redis-1

Construir a imagem integrada:

    docker compose -p enade-kerberos -f compose.kerberos.yaml build python-api-client

Definir a pasta que contem o diretorio data:

    $validacao = "CAMINHO_DA_PASTA_DE_DADOS"

Iniciar o cliente:

    docker compose -p enade-kerberos -f compose.kerberos.yaml run --rm --no-deps -p 127.0.0.1:8000:8000 -v "${validacao}/data:/app/data:ro" python-api-client bash

Dentro do container:

    kinit -kt /run/kerberos/api.keytab api@ENADE.LOCAL

    python -m uvicorn enade_cliente.app_integrada:app --host 0.0.0.0 --port 8000

Enderecos:

- http://localhost:8000/ - Interface autenticada.
- http://localhost:8000/saude - Saude da API.
- http://localhost:8000/docs - Swagger.
- http://localhost:8000/questoes - Busca.
- http://localhost:8000/estatisticas - Professor.
- http://localhost:8000/cache/stats - Professor.

A autenticacao utiliza as credenciais LDAP criadas localmente.
Nao registrar senhas no repositorio ou nas evidencias.
Nao expor a aplicacao diretamente a internet.
