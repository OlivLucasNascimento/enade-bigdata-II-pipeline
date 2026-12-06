import os
import re
import ssl
from pathlib import Path
from dataclasses import dataclass

from ldap3 import Server, Connection, Tls
from ldap3.core.exceptions import LDAPException


BASE_DN = "dc=enade,dc=local"
USERS_DN = f"ou=usuarios,{BASE_DN}"
GROUPS_DN = f"ou=grupos,{BASE_DN}"

ROOT = Path(__file__).resolve().parents[1]

CA_CERT = ROOT / "infra" / "ldap" / "certs" / "ca.crt"


class ErroLDAP(Exception):
    pass


@dataclass(frozen=True)
class UsuarioAutenticado:
    username: str
    perfil: str


def autenticar_usuario(
    username: str,
    password: str,
) -> UsuarioAutenticado | None:

    if not username or not password:
        return None

    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", username):
        return None

    conn = None

    try:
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

        usuario_dn = f"uid={username},{USERS_DN}"

        conn = Connection(
            server,
            user=usuario_dn,
            password=password,
            receive_timeout=5,
        )

        if not conn.bind():
            if conn.result.get("result") == 49:
                return None

            raise ErroLDAP(
                "Falha na autenticacao LDAP."
            )

        perfis = []

        for perfil in ("estudante", "professor"):
            grupo_dn = f"cn={perfil},{GROUPS_DN}"

            pertence = conn.compare(
                grupo_dn,
                "member",
                usuario_dn,
            )

            if pertence:
                perfis.append(perfil)

            elif conn.result.get("result") != 5:
                raise ErroLDAP(
                    "Falha na consulta de grupos LDAP."
                )

        if len(perfis) != 1:
            return None

        return UsuarioAutenticado(
            username=username,
            perfil=perfis[0],
        )

    except (LDAPException, OSError, ValueError) as exc:
        raise ErroLDAP(
            "Servico LDAP indisponivel ou falha TLS."
        ) from exc

    finally:
        if conn is not None:
            conn.unbind()