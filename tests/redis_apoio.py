"""Apoio de teste para os módulos de enade_cliente: dois "clientes Redis" com a mesma interface.

- ``RedisMemoria``: implementação em memória, só dos comandos usados (sem dependências).
- ``RedisRESP``: cliente mínimo que fala o protocolo RESP com um redis-server REAL
  (usado quando o pacote ``redis`` não está instalado, mas o binário ``redis-server`` existe).

Ambos devolvem ``str`` (como ``decode_responses=True``).
"""
from __future__ import annotations

import fnmatch
import socket
import time


class RedisMemoria:
    def __init__(self):
        self._d: dict[str, object] = {}
        self._exp: dict[str, float] = {}

    def _vivo(self, k):
        if k in self._exp and self._exp[k] <= time.time():
            self._d.pop(k, None)
            self._exp.pop(k, None)
        return k in self._d

    def ping(self):
        return True

    def get(self, k):
        return self._d[k] if self._vivo(k) and isinstance(self._d[k], str) else None

    def mget(self, *ks):
        return [self.get(k) for k in ks]

    def set(self, k, v, ex=None):
        self._d[k] = str(v)
        self._exp.pop(k, None)
        if ex:
            self._exp[k] = time.time() + ex
        return True

    def incr(self, k):
        n = int(self.get(k) or 0) + 1
        ttl = self._exp.get(k)
        self._d[k] = str(n)
        if ttl:
            self._exp[k] = ttl
        return n

    def delete(self, *ks):
        n = 0
        for k in ks:
            if self._vivo(k):
                n += 1
            self._d.pop(k, None)
            self._exp.pop(k, None)
        return n

    def ttl(self, k):
        if not self._vivo(k):
            return -2
        return max(0, round(self._exp[k] - time.time())) if k in self._exp else -1

    def expire(self, k, s):
        if not self._vivo(k):
            return 0
        self._exp[k] = time.time() + s
        return 1

    def scan_iter(self, match="*"):
        for k in list(self._d):
            if self._vivo(k) and fnmatch.fnmatchcase(k, match):
                yield k

    def hsetnx(self, k, campo, v):
        self._vivo(k)
        h = self._d.setdefault(k, {})
        if campo in h:
            return 0
        h[campo] = str(v)
        return 1

    def hdel(self, k, *campos):
        if not self._vivo(k):
            return 0
        h = self._d[k]
        n = sum(1 for c in campos if h.pop(c, None) is not None)
        if not h:
            self._d.pop(k, None)
            self._exp.pop(k, None)
        return n

    def hgetall(self, k):
        return dict(self._d[k]) if self._vivo(k) and isinstance(self._d[k], dict) else {}

    def hlen(self, k):
        return len(self._d[k]) if self._vivo(k) and isinstance(self._d[k], dict) else 0


class RedisRESP:
    """Cliente RESP mínimo (uma conexão, síncrono) para testar contra um redis-server real."""

    def __init__(self, host="127.0.0.1", port=6379, timeout=3.0):
        self.s = socket.create_connection((host, port), timeout=timeout)
        self.f = self.s.makefile("rb")

    def close(self):
        self.f.close()
        self.s.close()

    def _ler(self):
        linha = self.f.readline().rstrip(b"\r\n")
        tipo, resto = linha[:1], linha[1:]
        if tipo == b"+":
            return resto.decode()
        if tipo == b"-":
            raise OSError("erro do Redis: " + resto.decode())
        if tipo == b":":
            return int(resto)
        if tipo == b"$":
            n = int(resto)
            if n < 0:
                return None
            dado = self.f.read(n + 2)[:-2]
            return dado.decode("utf-8")
        if tipo == b"*":
            n = int(resto)
            return None if n < 0 else [self._ler() for _ in range(n)]
        raise OSError(f"resposta RESP inesperada: {linha!r}")

    def cmd(self, *args):
        partes = [str(a).encode("utf-8") for a in args]
        msg = b"*%d\r\n" % len(partes) + b"".join(b"$%d\r\n%s\r\n" % (len(p), p) for p in partes)
        self.s.sendall(msg)
        return self._ler()

    def ping(self):
        return self.cmd("PING") == "PONG"

    def get(self, k):
        return self.cmd("GET", k)

    def mget(self, *ks):
        return self.cmd("MGET", *ks)

    def set(self, k, v, ex=None):
        return self.cmd("SET", k, v, *(["EX", ex] if ex else [])) == "OK"

    def incr(self, k):
        return self.cmd("INCR", k)

    def delete(self, *ks):
        return self.cmd("DEL", *ks) if ks else 0

    def ttl(self, k):
        return self.cmd("TTL", k)

    def expire(self, k, s):
        return self.cmd("EXPIRE", k, s)

    def scan_iter(self, match="*"):
        cursor = "0"
        while True:
            cursor, chaves = self.cmd("SCAN", cursor, "MATCH", match, "COUNT", 100)
            yield from chaves
            if cursor == "0":
                return

    def hsetnx(self, k, campo, v):
        return self.cmd("HSETNX", k, campo, v)

    def hdel(self, k, *campos):
        return self.cmd("HDEL", k, *campos)

    def hgetall(self, k):
        plano = self.cmd("HGETALL", k)
        return dict(zip(plano[::2], plano[1::2]))

    def hlen(self, k):
        return self.cmd("HLEN", k)
