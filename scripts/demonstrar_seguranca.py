
import argparse
import sys
from pathlib import Path
from getpass import getpass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

total = 0


def conferir(descricao, condicao):
    global total
    if not condicao:
        raise RuntimeError(f"FALHOU: {descricao}")
    total += 1
    print(f"[OK] {descricao}", flush=True)


def objetos(valor):
    if isinstance(valor, dict):
        yield valor
        for item in valor.values():
            yield from objetos(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from objetos(item)


def demonstrar_kerberos():
    import gssapi
    from kafka import KafkaAdminClient
    from kafka.sasl.gssapi import SaslMechanismGSSAPI
    from enade_pipeline.seguranca_servicos import (
        configuracao_kafka,
        criar_cliente_elasticsearch,
    )

    print("\n=== RF22 - KERBEROS ===")

    original = SaslMechanismGSSAPI.receive
    resultados = []

    def verificar(self, auth_bytes):
        original(self, auth_bytes)
        if self._client_ctx.complete:
            resultados.append(
                gssapi.RequirementFlag.mutual_authentication
                in self._client_ctx.actual_flags
            )

    SaslMechanismGSSAPI.receive = verificar
    admin = None

    try:
        admin = KafkaAdminClient(
            bootstrap_servers="kafka:9092",
            request_timeout_ms=10000,
            **configuracao_kafka(),
        )
        topicos = admin.list_topics()

        conferir(
            "Kafka: autenticacao mutua GSSAPI",
            bool(resultados) and all(resultados),
        )
        conferir(
            "Kafka: consulta autenticada",
            "enade.seguranca.teste" in topicos,
        )
    finally:
        if admin is not None:
            admin.close()
        SaslMechanismGSSAPI.receive = original

    es = criar_cliente_elasticsearch(
        "http://elasticsearch:9200"
    )

    try:
        identidade = es.security.authenticate()

        conferir(
            "Elasticsearch: identidade Kerberos pipeline",
            identidade["username"] == "pipeline@ENADE.LOCAL",
        )
        conferir(
            "Elasticsearch: realm Kerberos",
            identidade["authentication_realm"]["type"] == "kerberos",
        )
    finally:
        es.close()


def demonstrar_api():
    from fastapi.testclient import TestClient
    from enade_api.main import app, get_es

    print("\n=== RF23, RF24 E RF25 - API ===")

    estudante = (
        "estudante",
        getpass("Senha do estudante: "),
    )
    professor = (
        "professor",
        getpass("Senha do professor: "),
    )

    restritos = {
        "gabarito",
        "gabarito_pdf_url",
        "gabarito_pdf_sha256",
        "gabarito_pagina",
    }

    identidade = get_es().security.authenticate()

    conferir(
        "API: identidade Kerberos",
        identidade["username"] == "api@ENADE.LOCAL",
    )

    with TestClient(app) as client:
        r = client.get("/saude")
        conferir("API e Elasticsearch disponiveis", r.status_code == 200)
        print("Documentos:", r.json()["documentos"])

        r = client.get("/questoes")
        conferir("Sem credenciais: HTTP 401", r.status_code == 401)

        r = client.get(
            "/questoes",
            auth=("usuario_inexistente", "credencial_invalida"),
        )
        conferir("Credenciais invalidas: HTTP 401", r.status_code == 401)

        for perfil, credenciais in (
            ("Estudante", estudante),
            ("Professor", professor),
        ):
            for rota in (
                "/questoes",
                "/busca?q=solo",
                "/busca/interdisciplinar?q=solo",
                "/filtros",
            ):
                r = client.get(rota, auth=credenciais)
                conferir(
                    f"{perfil}: {rota} HTTP 200",
                    r.status_code == 200,
                )

                if perfil == "Estudante":
                    conferir(
                        "Resposta sem campos restritos",
                        all(
                            not restritos.intersection(obj)
                            for obj in objetos(r.json())
                        ),
                    )

        r = client.get("/estatisticas", auth=estudante)
        conferir(
            "RF25: Estudante bloqueado - HTTP 403",
            r.status_code == 403,
        )
        print("Resposta:", r.json())

        r = client.get("/estatisticas", auth=professor)
        conferir(
            "Professor: estatisticas HTTP 200",
            r.status_code == 200,
        )

        questao = None

        for pagina in range(1, 9):
            r = client.get(
                "/questoes",
                params={"pagina": pagina, "tamanho": 10},
                auth=professor,
            )
            r.raise_for_status()

            questao = next(
                (
                    obj for obj in objetos(r.json())
                    if obj.get("id") and obj.get("gabarito")
                ),
                None,
            )
            if questao:
                break

        conferir(
            "Professor: acesso ao gabarito",
            questao is not None,
        )

        rota = f"/questoes/{questao['id']}"

        r = client.get(rota, auth=estudante)
        conferir(
            "Estudante: detalhe HTTP 200",
            r.status_code == 200,
        )
        conferir(
            "RF24: gabarito oculto do estudante",
            all(
                not restritos.intersection(obj)
                for obj in objetos(r.json())
            ),
        )

        r = client.get(rota, auth=professor)
        conferir(
            "Professor: detalhe HTTP 200",
            r.status_code == 200,
        )
        conferir(
            "RF24: gabarito disponivel ao professor",
            r.json().get("gabarito") == questao["gabarito"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("etapa", choices=["kerberos", "api"])
    args = parser.parse_args()

    if args.etapa == "kerberos":
        demonstrar_kerberos()
    else:
        demonstrar_api()

    print(f"\nRESULTADO: {total}/{total} VERIFICACOES APROVADAS")