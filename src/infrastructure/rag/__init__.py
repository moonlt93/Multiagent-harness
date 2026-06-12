"""벡터 RAG 파이프라인.

하네스 대응: rag-platform-scaffold 스킬의 "RAG 파이프라인(rag/)".
로컬 임베딩 + 코사인 검색으로 외부 의존을 최소화한다.
"""
from .embed import embed_texts
from .store import VectorStore
from .retrieve import Retriever

__all__ = ["embed_texts", "VectorStore", "Retriever"]
