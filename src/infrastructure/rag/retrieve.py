"""근거 인용 검색기.

하네스 대응: rag-platform-scaffold 스킬의 rag/retrieve.py.
카테고리 필터 + 의미 검색 결과를 출처 메타데이터와 함께 반환하여
평가가 "[출처: URL#섹션]" 형태로 근거를 인용할 수 있게 한다.
"""
from __future__ import annotations

from pathlib import Path

from .store import VectorStore


class Retriever:
    def __init__(self, kb_dir: Path):
        self.store = VectorStore(Path(kb_dir) / "vectors")

    def retrieve(
        self, query: str, *, category: str | None = None, top_k: int = 4
    ) -> list[dict]:
        """평가 항목 쿼리 → 관련 청크. 결과 0건이면 빈 리스트(폴백은 호출측 책임)."""
        if not self.store.ready:
            return []
        return self.store.search(query, top_k=top_k, category=category)

    @staticmethod
    def cite(chunk: dict) -> str:
        """근거 인용 문자열."""
        return f"[출처: {chunk['source_url']}#{chunk['section']}]"
