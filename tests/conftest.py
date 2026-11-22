"""Fixtures dos testes de enade_cliente.

``redis_cli`` roda cada teste duas vezes quando possível:
  - "memoria": RedisMemoria (sempre disponível);
  - "redis":   Redis REAL, nesta ordem de preferência:
        1. pacote ``redis`` + servidor em REDIS_TEST_URL (padrão redis://localhost:6379/15,
           ou seja, o Redis do ``docker compose up``, banco 15, sem tocar no banco 0);
        2. binário ``redis-server`` local + cliente RESP mínimo (tests/redis_apoio.py).
     Se nenhum existir, os testes "redis" são ignorados (skip).
Os testes só usam chaves com prefixo ``teste:`` e as removem ao terminar.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time

import pytest

from redis_apoio import RedisMemoria, RedisRESP


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def _redis_real(tmp_path_factory):
    url = os.environ.get("REDIS_TEST_URL", "redis://localhost:6379/15")
    try:
        import redis

        cli = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1)
        cli.ping()
        yield cli
        return
    except Exception:
        pass
    binario = shutil.which("redis-server")
    if not binario:
        yield None
        return
    porta = _porta_livre()
    pasta = tmp_path_factory.mktemp("redis")
    proc = subprocess.Popen(
        [binario, "--port", str(porta), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no",
         "--dir", str(pasta)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        cli = None
        for _ in range(50):
            try:
                cli = RedisRESP(port=porta)
                cli.ping()
                break
            except OSError:
                time.sleep(0.1)
        yield cli
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@pytest.fixture(params=["memoria", "redis"])
def redis_cli(request, _redis_real):
    if request.param == "memoria":
        cli = RedisMemoria()
    else:
        if _redis_real is None:
            pytest.skip("sem Redis real (instale 'redis' + docker compose up, ou o binário redis-server)")
        cli = _redis_real
    yield cli
    for chave in list(cli.scan_iter(match="teste:*")):
        cli.delete(chave)
