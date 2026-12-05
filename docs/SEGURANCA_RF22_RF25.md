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

- Baseline: 140 testes aprovados.
- Implementação de segurança: 191 testes aprovados.
- Novos testes: 51.
- Integração real LDAP, FastAPI e Elasticsearch: 23/23 no V4.
- Indexação autenticada: 80 documentos, zero erros.
- Kafka: produção e consumo autenticados.
- Elasticsearch: leitura autorizada e escrita da API rejeitada.
- LDAP: conexão TLS com validação de certificado.

Executar testes automatizados:

    python -m pytest -q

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

## 13. Limitações e integração final

- Ambiente acadêmico isolado.
- Kafka utiliza SASL_PLAINTEXT com GSSAPI.
- Elasticsearch utiliza Kerberos sobre HTTP sem TLS.
- HTTP Basic da API requer HTTPS para exposição em rede.
- SSHA é um mecanismo legado utilizado neste laboratório.
- Elasticsearch utiliza licença trial para Kerberos.
- Validação integrada realizada com 80 questões reais.
- Pipeline V4 completo de 280 questões ainda não validado
  no ambiente protegido.
- Integração com cache, sessão e exportação ainda pendente.
- Cache deve impedir compartilhamento de respostas contendo
  gabaritos entre perfis diferentes.
- Exportações devem aplicar autorização no backend.
- Instalação automatizada ainda requer validação em clone limpo.
- O compose original foi preservado.
