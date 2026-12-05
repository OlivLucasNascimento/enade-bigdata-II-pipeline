import os
import ssl
import hashlib
import base64
import secrets
from pathlib import Path
from getpass import getpass

from ldap3 import Server, Connection, Tls, MODIFY_REPLACE

BASE_DN = "dc=enade,dc=local"
USERS_DN = f"ou=usuarios,{BASE_DN}"
GROUPS_DN = f"ou=grupos,{BASE_DN}"

ROOT = Path(__file__).resolve().parents[2]

CA_CERT = ROOT / "infra" / "ldap" / "certs" / "ca.crt"

tls = Tls(
    validate=ssl.CERT_REQUIRED,
    version=ssl.PROTOCOL_TLS_CLIENT,
    ca_certs_file=os.getenv(
        "LDAP_CA_CERT",
        str(CA_CERT),
    ),
)

server = Server(
    os.getenv("LDAP_HOST", "localhost"),
    port=int(os.getenv("LDAP_PORT", "1636")),
    use_ssl=True,
    tls=tls,
    connect_timeout=5,
)

admin_password = os.environ["LDAP_ADMIN_PASSWORD"]

conn = Connection(
    server,
    user=f"cn=admin,{BASE_DN}",
    password=admin_password,
    auto_bind=True,
    receive_timeout=5,
)

def gerar_hash_senha(senha):
    salt = secrets.token_bytes(16)

    digest = hashlib.sha1(
        senha.encode("utf-8") + salt
    ).digest()

    return "{SSHA}" + base64.b64encode(
        digest + salt
    ).decode("ascii")


def criar_entrada(dn, classes, atributos):
    if conn.add(dn, classes, atributos):
        print(f"Criado: {dn}")
        return True

    if conn.result["result"] == 68:
        print(f"Ja existe: {dn}")
        return False

    raise RuntimeError(
        f"Erro ao criar {dn}: {conn.result}"
    )


def atualizar_senha(dn, senha_hash):
    sucesso = conn.modify(
        dn,
        {
            "userPassword": [
                (MODIFY_REPLACE, [senha_hash])
            ]
        },
    )

    if not sucesso:
        raise RuntimeError(
            f"Erro ao atualizar senha de {dn}"
        )

    print(f"Senha atualizada: {dn}")


try:
    criar_entrada(
        USERS_DN,
        ["organizationalUnit"],
        {"ou": "usuarios"},
    )

    criar_entrada(
        GROUPS_DN,
        ["organizationalUnit"],
        {"ou": "grupos"},
    )

    for perfil in ("estudante", "professor"):
        senha = getpass(f"Defina a nova senha de {perfil}: ")
        confirmacao = getpass("Confirme a nova senha: ")

        if len(senha) < 12:
            raise ValueError(
                "A senha deve possuir pelo menos 12 caracteres."
            )

        if senha != confirmacao:
            raise ValueError("As senhas nao coincidem.")

        senha_hash = gerar_hash_senha(senha)

        usuario_dn = f"uid={perfil},{USERS_DN}"

        criado = criar_entrada(
            usuario_dn,
            ["inetOrgPerson"],
            {
                "uid": perfil,
                "cn": perfil.capitalize(),
                "sn": perfil.capitalize(),
                "userPassword": senha_hash,
            },
        )

        if not criado:
            atualizar_senha(usuario_dn, senha_hash)

        criar_entrada(
            f"cn={perfil},{GROUPS_DN}",
            ["groupOfNames"],
            {
                "cn": perfil,
                "member": usuario_dn,
            },
        )

        del senha, confirmacao, senha_hash

    print("\nUsuarios e grupos configurados.")

finally:
    conn.unbind()