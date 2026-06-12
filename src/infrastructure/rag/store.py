"""벡터스토어 (로컬, numpy 코사인).

하네스 대응: rag-platform-scaffold 스킬의 rag/store.py.
청크 임베딩과 메타데이터를 디스크에 저장/로드한다. 외부 벡터DB 불필요.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .embed import backend_id, embed_texts


class VectorStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._vectors: np.ndarray | None = None
        self._chunks: list[dict] = []

    # --- build / load ---
    def build(self, chunks: list[dict]) -> None:
        self._chunks = chunks
        texts = [c["text"] for c in chunks]
        self._vectors = embed_texts(texts) if texts else np.zeros((0, 1), np.float32)
        self.path.mkdir(parents=True, exist_ok=True)
        np.save(self.path / "vectors.npy", self._vectors)
        (self.path / "chunks.json").write_text(
            json.dumps(chunks, ensure_ascii=False), encoding="utf-8"
        )
        # 정합성 메타: 이 벡터들이 어떤 임베딩 백엔드로 만들어졌는지 기록.
        # 쿼리 시점 백엔드와 다르면 검색이 무의미해지므로 재인덱스 판단의 근거가 된다.
        (self.path / "meta.json").write_text(
            json.dumps({"embed_backend": backend_id(), "count": len(chunks)},
                       ensure_ascii=False), encoding="utf-8"
        )

    def stored_backend(self) -> str | None:
        """벡터를 빌드한 임베딩 백엔드 (메타 없는 레거시 인덱스는 None)."""
        meta = self.path / "meta.json"
        if not meta.exists():
            return None
        return json.loads(meta.read_text(encoding="utf-8")).get("embed_backend")

    def load(self) -> "VectorStore":
        self._vectors = np.load(self.path / "vectors.npy")
        self._chunks = json.loads((self.path / "chunks.json").read_text(encoding="utf-8"))
        return self

    @property
    def ready(self) -> bool:
        return (self.path / "vectors.npy").exists()

    # --- search ---
    def search(
        self, query: str, *, top_k: int = 4, category: str | None = None
    ) -> list[dict]:
        if self._vectors is None:
            self.load()
        if not self._chunks:
            return []
        candidate_idx = range(len(self._chunks))
        category_fallback = False
        if category:
            filtered = [i for i in candidate_idx if self._chunks[i]["principle_category"] == category]
            if not filtered:  # 침묵 우회 금지 — 폴백 사실을 결과에 표식 (degraded 신호)
                category_fallback = True
                filtered = list(range(len(self._chunks)))
            candidate_idx = filtered
        q = embed_texts([query])[0]
        scores = self._vectors @ q  # 정규화 임베딩이므로 내적 = 코사인
        ranked = sorted(candidate_idx, key=lambda i: float(scores[i]), reverse=True)
        return [
            {**self._chunks[i], "score": float(scores[i]),
             **({"category_fallback": category} if category_fallback else {})}
            for i in ranked[:top_k]
        ]
