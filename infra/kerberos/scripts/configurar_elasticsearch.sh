#!/bin/bash
set -euo pipefail

: "${ELASTIC_PASSWORD:?Defina ELASTIC_PASSWORD}"

ES_URL="http://localhost:9200"

configurar() {
    curl --fail --silent --show-error \
        -u "elastic:${ELASTIC_PASSWORD}" \
        -X PUT "${ES_URL}/$1" \
        -H "Content-Type: application/json" \
        --data-binary @-
    echo
}

configurar "_security/role/enade_api" <<'JSON'
{
  "cluster": ["monitor"],
  "indices": [
    {
      "names": ["enade-questoes-*"],
      "privileges": ["read", "view_index_metadata"]
    }
  ]
}
JSON

configurar "_security/role/enade_pipeline" <<'JSON'
{
  "cluster": ["monitor"],
  "indices": [
    {
      "names": [
        "enade-questoes-v4",
        "enade-questoes-api-teste",
        "enade-questoes-seguranca-teste"
      ],
      "privileges": ["read", "write", "create_index", "manage"]
    },
    {
      "names": [
        "enade-questoes-v1",
        "enade-questoes-v2",
        "enade-questoes-v3"
      ],
      "privileges": ["read", "view_index_metadata"]
    }
  ]
}
JSON

configurar "_security/role_mapping/enade_api_kerberos" <<'JSON'
{
  "enabled": true,
  "roles": ["enade_api"],
  "rules": {
    "all": [
      {"field": {"realm.name": "kerberos1"}},
      {"field": {"username": "api@ENADE.LOCAL"}}
    ]
  }
}
JSON

configurar "_security/role_mapping/enade_pipeline_kerberos" <<'JSON'
{
  "enabled": true,
  "roles": ["enade_pipeline"],
  "rules": {
    "all": [
      {"field": {"realm.name": "kerberos1"}},
      {"field": {"username": "pipeline@ENADE.LOCAL"}}
    ]
  }
}
JSON

echo "Papeis e mapeamentos Kerberos configurados."
