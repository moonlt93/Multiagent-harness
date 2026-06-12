"""KB 인덱스 생성 + 벡터스토어 적재.

하네스 대응: knowledge-base-builder 스킬의 "KB 인덱스".
청크를 카테고리별로 인덱싱하고 임베딩 벡터스토어를 빌드한다.

정합성 계약: index.json은 embed_backend(이 인덱스를 만든 임베딩 백엔드)와
kb_version(청크 구성 + 백엔드의 해시)을 기록한다. 쿼리 시점 백엔드가 다르면
knowledge 노드가 rebuild_vectors()로 재인덱스한다 — 재스크래핑 없이
저장된 청크(chunks/*.json)에서 벡터만 다시 만든다.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from ..rag.embed import backend_id
from ..rag.store import VectorStore


def _kb_version(chunk_ids: list[str], backend: str) -> str:
    """청크 구성 + 임베딩 백엔드를 식별하는 버전 해시 (run 메타에 기록 → 재현성)."""
    raw = json.dumps({"chunks": sorted(chunk_ids), "embed_backend": backend})
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def build_index(chunks: list[dict], kb_dir: Path) -> dict:
    """청크를 _workspace/kb/ 아래에 저장하고 인덱스 + 벡터스토어를 만든다."""
    kb_dir = Path(kb_dir)
    chunks_dir = kb_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    by_category: dict[str, list[str]] = defaultdict(list)
    for c in chunks:
        (chunks_dir / f"{c['id']}.json").write_text(
            json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        by_category[c["principle_category"]].append(c["id"])

    # 벡터스토어 빌드 (로컬, 외부 API 불필요) — backend는 빌드 후 확정값 사용
    store = VectorStore(kb_dir / "vectors")
    store.build(chunks)
    backend = backend_id()

    index = {
        "built_at": _dt.datetime.now().isoformat(),
        "source": "technical-writing.dev",
        "chunk_count": len(chunks),
        "embed_backend": backend,
        "kb_version": _kb_version([c["id"] for c in chunks], backend),
        "by_category": dict(by_category),
        "chunks": [c["id"] for c in chunks],
    }
    (kb_dir / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return index


def rebuild_vectors(kb_dir: Path) -> dict:
    """저장된 청크에서 벡터만 재빌드 (임베딩 백엔드 교체/불일치 대응).

    스크래핑 산출물(청크)은 백엔드와 무관하므로 재수집하지 않는다.
    index.json의 embed_backend/kb_version/built_at만 갱신한다.
    """
    kb_dir = Path(kb_dir)
    chunks = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((kb_dir / "chunks").glob("*.json"))
    ]
    VectorStore(kb_dir / "vectors").build(chunks)
    backend = backend_id()

    index = json.loads((kb_dir / "index.json").read_text(encoding="utf-8"))
    index["built_at"] = _dt.datetime.now().isoformat()
    index["embed_backend"] = backend
    index["kb_version"] = _kb_version([c["id"] for c in chunks], backend)
    (kb_dir / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return index
