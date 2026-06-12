"""임베딩.

하네스 대응: rag-platform-scaffold 스킬의 rag/embed.py.
로컬 sentence-transformers 모델을 사용해 외부 API 의존을 없앤다.
모델이 없으면 결정적 해시 기반 임베딩으로 폴백(테스트/오프라인용).
"""
from __future__ import annotations

import functools
import hashlib

import numpy as np

from ..llm.model_policy import model_for

_DIM = 384
FALLBACK_BACKEND = "hash-fallback-v1"


@functools.lru_cache(maxsize=1)
def _model():
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model_for("embed"))
    except Exception:
        return None  # 폴백 경로 사용


def backend_id() -> str:
    """현재 프로세스가 사용할 임베딩 백엔드 식별자.

    인덱스 메타(embed_backend)와 대조해 정합성을 검증하는 키다 — 인덱스를
    빌드한 백엔드와 쿼리 임베딩 백엔드가 다르면 코사인 점수가 무의미해진다
    (예: 오프라인에서 해시 폴백으로 빌드 → 이후 모델 설치).
    """
    return model_for("embed") if _model() is not None else FALLBACK_BACKEND


def _hash_embed(text: str) -> np.ndarray:
    """결정적 해시 기반 임베딩 (모델 미설치 시 폴백)."""
    vec = np.zeros(_DIM, dtype=np.float32)
    for token in text.lower().split():
        h = int(hashlib.md5(token.encode()).hexdigest(), 16)
        vec[h % _DIM] += 1.0
    norm = np.linalg.norm(vec)
    return vec / norm if norm else vec


def embed_texts(texts: list[str]) -> np.ndarray:
    """텍스트 리스트 → (N, D) 정규화 임베딩 행렬."""
    model = _model()
    if model is not None:
        embeddings = model.encode(texts, normalize_embeddings=True)
        return np.asarray(embeddings, dtype=np.float32)
    return np.vstack([_hash_embed(t) for t in texts])
