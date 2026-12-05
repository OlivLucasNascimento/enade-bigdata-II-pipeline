#!/bin/bash
set -euo pipefail

REALM="ENADE.LOCAL"

umask 077

mkdir -p /var/lib/krb5kdc /keytabs

if [ ! -f /var/lib/krb5kdc/principal ]; then
    echo "Inicializando banco Kerberos..."

    kdb5_util create \
        -r "$REALM" \
        -s \
        -P "${KRB5_MASTER_PASSWORD:?Senha obrigatoria}"
fi

criar_principal() {
    local principal="$1"
    local arquivo="$2"

    if ! kadmin.local -q "getprinc $principal" 2>/dev/null \
        | grep -Fq "Principal: $principal"; then

        kadmin.local -q "addprinc -randkey $principal"
    fi

    if [ ! -s "$arquivo" ]; then
        kadmin.local -q "ktadd -norandkey -k $arquivo $principal"
    fi

    chmod 600 "$arquivo"
}

criar_principal \
    "kafka/kafka@$REALM" \
    "/keytabs/kafka.keytab"

chown 1000:1000 /keytabs/kafka.keytab

criar_principal \
    "pipeline@$REALM" \
    "/keytabs/pipeline.keytab"

chown 1000:1000 /keytabs/pipeline.keytab

criar_principal \
    "HTTP/elasticsearch@$REALM" \
    "/keytabs/elasticsearch.keytab"

chown 1000:0 /keytabs/elasticsearch.keytab

criar_principal \
    "api@$REALM" \
    "/keytabs/api.keytab"

echo "Principals e keytabs configurados."

echo "Iniciando Kerberos KDC..."

exec krb5kdc -n