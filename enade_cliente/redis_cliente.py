"""Conexão com o Redis do laboratório (compose.yaml, porta 6379 local)."""
from __future__ import annotations

import os

URL_PADRAO = "redis://localhost:6379/0"


def conectar(url: str | None = None):
    """Cria o cliente a partir de ``url`` ou da variável REDIS_URL (.env.example).

    ``decode_responses=True`` faz o cliente devolver ``str`` em vez de ``bytes``;
    os módulos desta pasta dependem disso.
    """
    import redis  # importação tardia: só exige o pacote quem realmente conecta

    return redis.Redis.from_url(
        url or os.environ.get("REDIS_URL", URL_PADRAO),
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )


def excecoes_redis() -> tuple[type[BaseException], ...]:
    """Exceções que significam "Redis indisponível" (o sistema deve degradar, não cair)."""
    try:
        from redis.exceptions import RedisError

        return (RedisError, OSError)
    except ImportError:  # pragma: no cover - sem redis-py instalado
        return (OSError,)
