"""knowledge 노드 — KB 준비 (수집·청킹·인덱싱·임베딩 예열 + 정합성 검증).

sync def 유지(불변식): LangGraph async 런타임은 sync 노드를 executor 스레드로
실행하므로 내부의 동기 httpx/torch가 이벤트 루프를 막지 않는다.
**async def로 바꾸면 scrape·임베딩이 루프를 직접 막는다 — 변경 금지.**
"""
from __future__ import annotations

import json
from pathlib import Path

from ...infrastructure.ingestion import build_index, chunk_pages, rebuild_vectors, scrape_guide
from ...infrastructure.rag.store import VectorStore
from ..state import ReadmeState


def knowledge_node(state: ReadmeState) -> dict:
    """KB가 없으면 technical-writing.dev 수집·청킹·인덱싱 (있으면 정합성 검증 후 재사용).

    임베딩 예열: fan-out 직전 단일 스레드에서 모델을 로드한다. 그러지 않으면
    3개 도메인 에이전트가 동시에 첫 검색 → lru_cache가 계산 중 락을 안 걸어
    sentence-transformers 모델을 중복 로드(HF 레이트리밋·메모리 낭비).

    정합성 검증: 인덱스를 빌드한 임베딩 백엔드 ≠ 현재 백엔드면 코사인 점수가
    무의미하다(예: 오프라인 해시 폴백으로 빌드 → 이후 모델 설치). 저장된 청크로
    벡터만 재인덱스하고 warning으로 가시화한다 — 침묵 강등 금지.
    """
    kb_dir = Path(state["kb_dir"])
    warnings: list[str] = []

    from ...infrastructure.rag.embed import FALLBACK_BACKEND, backend_id, embed_texts
    embed_texts(["warmup"])  # lru_cache 단일 스레드 예열 → 병렬 경합 제거
    current = backend_id()

    if not (kb_dir / "index.json").exists():
        pages = scrape_guide()
        chunks = chunk_pages(pages)
        index = build_index(chunks, kb_dir)
    else:
        index = json.loads((kb_dir / "index.json").read_text(encoding="utf-8"))
        stored = VectorStore(kb_dir / "vectors").stored_backend() or index.get("embed_backend")
        if stored != current:
            index = rebuild_vectors(kb_dir)
            warnings.append(
                f"KB 임베딩 백엔드 불일치({stored or '미기록'} → {current}) — 벡터 재인덱스 수행"
            )

    if current == FALLBACK_BACKEND:
        warnings.append("임베딩 모델 미설치 — 해시 폴백 사용 중 (검색 품질 저하)")

    return {"warnings": warnings, "kb_version": index.get("kb_version")}
