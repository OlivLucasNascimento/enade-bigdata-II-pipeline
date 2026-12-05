"""RF19 — Lista/carrinho de questões mantida no Redis durante a sessão.

Modelo: um hash por sessão, ``enade:carrinho:<sid>``, com campo = id da questão
(64 hex, o mesmo ``id`` do índice) e valor = instante da inclusão (define a ordem).
Só ids ficam no Redis; os dados das questões vêm do Elasticsearch na hora de listar.

O TTL da sessão é renovado a cada operação (adicionar, remover, listar), então a
lista sobrevive enquanto a pessoa estiver usando e some depois de ``ttl`` segundos
de inatividade.
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Callable

from .redis_cliente import excecoes_redis

SID_RE = re.compile(r"^[0-9a-f]{32}$")
ID_RE = re.compile(r"^[0-9a-f]{64}$")


class CarrinhoErro(Exception):
    pass


class SessaoInvalida(CarrinhoErro, ValueError):
    pass


class IdInvalido(CarrinhoErro, ValueError):
    pass


class CarrinhoCheio(CarrinhoErro):
    pass


def novo_sid() -> str:
    return uuid.uuid4().hex


class Carrinho:
    def __init__(
        self,
        redis,
        *,
        prefixo: str = "enade:carrinho",
        ttl: int = 3600,
        max_itens: int = 200,
        relogio: Callable[[], float] = time.time,
    ):
        if ttl <= 0 or max_itens <= 0:
            raise ValueError("ttl e max_itens devem ser positivos")
        self.r = redis
        self.p = prefixo
        self.ttl = ttl
        self.max_itens = max_itens
        self._relogio = relogio
        self.excecoes = excecoes_redis()

    def _chave(self, sid: str) -> str:
        # Validar o sid impede que um cookie forjado aponte para outras chaves do Redis.
        if not isinstance(sid, str) or not SID_RE.match(sid):
            raise SessaoInvalida("identificador de sessão inválido")
        return f"{self.p}:{sid}"

    @staticmethod
    def _validar_id(qid: str) -> str:
        if not isinstance(qid, str) or not ID_RE.match(qid):
            raise IdInvalido("id de questão inválido (esperado 64 caracteres hexadecimais)")
        return qid

    def adicionar(self, sid: str, qid: str) -> bool:
        """Inclui a questão. Devolve True se era nova, False se já estava na lista."""
        chave, qid = self._chave(sid), self._validar_id(qid)
        nova = bool(self.r.hsetnx(chave, qid, f"{self._relogio():.6f}"))
        if nova and int(self.r.hlen(chave)) > self.max_itens:
            self.r.hdel(chave, qid)
            self.r.expire(chave, self.ttl)
            raise CarrinhoCheio(f"a lista admite no máximo {self.max_itens} questões")
        self.r.expire(chave, self.ttl)
        return nova

    def remover(self, sid: str, qid: str) -> bool:
        chave, qid = self._chave(sid), self._validar_id(qid)
        removido = bool(self.r.hdel(chave, qid))
        self.r.expire(chave, self.ttl)
        return removido

    def listar(self, sid: str) -> list[str]:
        """Ids na ordem em que foram adicionados. Renova o TTL da sessão."""
        chave = self._chave(sid)
        itens = self.r.hgetall(chave)
        if itens:
            self.r.expire(chave, self.ttl)
        return [qid for qid, _ in sorted(itens.items(), key=lambda kv: (float(kv[1]), kv[0]))]

    def contar(self, sid: str) -> int:
        return int(self.r.hlen(self._chave(sid)))

    def limpar(self, sid: str) -> None:
        self.r.delete(self._chave(sid))

    def ttl_restante(self, sid: str) -> int:
        """Segundos até a sessão expirar (-2 se não existe)."""
        return int(self.r.ttl(self._chave(sid)))
