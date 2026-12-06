"""Safe, shared outcomes for read-only research retrieval."""
from __future__ import annotations

from typing import Callable, Any


class RetrievalFailure(RuntimeError):
    def __init__(self, reason_code: str, backend: str):
        self.reason_code = reason_code
        self.backend = backend
        message = {"capability_disabled": "能力未启用", "timeout": "检索超时",
                   "service_unavailable": "检索服务不可用"}[reason_code]
        super().__init__(f"{backend}: {message} ({reason_code})")


def retrieve(backend: str, call: Callable[[], Any]):
    try:
        return call()
    except RetrievalFailure:
        raise
    except Exception as exc:
        # Do not expose provider exception bodies, URLs or credentials.
        timed_out = isinstance(exc, TimeoutError) or any(
            term in type(exc).__name__.casefold() for term in ("timeout", "querycanceled"))
        raise RetrievalFailure("timeout" if timed_out else "service_unavailable", backend) from None
