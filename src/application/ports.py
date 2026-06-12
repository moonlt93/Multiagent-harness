"""애플리케이션 포트 — 유즈케이스가 의존하는 인터페이스(Protocol).

테스트 시 가짜 구현을 주입하는 시임(seam). 현재 구현체:
- RetrieverPort ← infrastructure.rag.retrieve.Retriever
"""
from __future__ import annotations

from typing import Protocol


class RetrieverPort(Protocol):
    def retrieve(self, query: str, *, category: str | None = None,
                 top_k: int = 4) -> list[dict]: ...
