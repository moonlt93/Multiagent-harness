"""KB 수집·청킹 파이프라인.

하네스 대응: knowledge-curator 에이전트 / knowledge-base-builder 스킬.
technical-writing.dev(토스 테크니컬 라이팅 가이드)를 수집 → 청킹 → 인덱싱한다.
"""
from .scrape import SEED_URL, scrape_guide
from .chunk import chunk_pages
from .index import build_index, rebuild_vectors

__all__ = ["SEED_URL", "scrape_guide", "chunk_pages", "build_index", "rebuild_vectors"]
