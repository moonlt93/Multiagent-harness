"""역할(role)→모델 정책 — reviewer 문서 M8의 축소판 + RAG 확장.

모델 선택을 노드 코드에 흩뿌리지 않고 역할 단위로 모은다. 노드는
"lead/worker/judge가 필요하다"고만 말하고, 어떤 모델인지는 여기서 결정한다.

RAG 확장: **임베딩 모델도 하나의 역할(embed)이다.** 임베딩 교체는 저장된
벡터와의 비호환을 의미하므로(코사인 무의미) KB 전체 재인덱싱을 수반한다 —
LLM 교체보다 마이그레이션이 무겁고, 반드시 인덱스 메타(embed_backend)와
함께 추적해야 한다 (rag/embed.py·ingestion/index.py 참조).

오버라이드: 환경변수 READMEEVAL_MODEL_{LEAD|WORKER|JUDGE|EMBED}
"""
from __future__ import annotations

import os

_DEFAULTS: dict[str, str] = {
    "lead": "claude-opus-4-8",       # doctype 분류·advisor 개선 (판단 민감)
    "worker": "claude-sonnet-4-6",   # 도메인 채점 워커 (병렬·경량)
    "judge": "claude-opus-4-8",      # eval LLM-as-judge
    "embed": "sentence-transformers/all-MiniLM-L6-v2",  # KB 임베딩 (로컬)
}


def model_for(role: str) -> str:
    """역할에 배정된 모델 ID. 환경변수 오버라이드 > 기본값."""
    if role not in _DEFAULTS:
        raise KeyError(f"알 수 없는 모델 롤: {role} (지원: {sorted(_DEFAULTS)})")
    return os.environ.get(f"READMEEVAL_MODEL_{role.upper()}") or _DEFAULTS[role]
