import os


def configuracao_kafka() -> dict:
    protocolo = os.getenv(
        "KAFKA_SECURITY_PROTOCOL",
        "PLAINTEXT",
    ).upper()

    if protocolo == "PLAINTEXT":
        return {}

    if protocolo not in ("SASL_PLAINTEXT", "SASL_SSL"):
        raise ValueError("Protocolo Kafka invalido.")

    return {
        "security_protocol": protocolo,
        "sasl_mechanism": "GSSAPI",
        "sasl_kerberos_service_name": "kafka",
    }


def criar_cliente_elasticsearch(url: str, **kwargs):
    from elasticsearch import Elasticsearch

    autenticacao = os.getenv(
        "ELASTICSEARCH_AUTH",
        "none",
    ).lower()

    if autenticacao == "none":
        return Elasticsearch(url, **kwargs)

    if autenticacao != "kerberos":
        raise ValueError(
            "Modo de autenticacao Elasticsearch invalido."
        )

    from elastic_transport import RequestsHttpNode
    from requests_gssapi import HTTPSPNEGOAuth, REQUIRED

    class KerberosHttpNode(RequestsHttpNode):
        def __init__(self, config):
            super().__init__(config)

            self.session.auth = HTTPSPNEGOAuth(
                mutual_authentication=REQUIRED,
                opportunistic_auth=True,
            )

    return Elasticsearch(
        url,
        node_class=KerberosHttpNode,
        **kwargs,
    )