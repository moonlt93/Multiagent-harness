"""Run 수명주기 모델 — 플랫폼 실행 단위 (reviewer 문서 Milestone 1의 첫 슬라이스).

README 평가는 graph_name="readme_eval"로 등록된 하나의 워크플로우다.
실행 메타데이터(Run)와 이벤트 이력(RunEvent)은 프로세스 메모리가 아니라
RunRepository/EventStore(SQLite)에 영속된다 — 서버 재시작 후에도 run을
조회·감사할 수 있다.

RAG 계약: Run.kb_version은 평가에 사용된 KB(청크 구성 + 임베딩 백엔드)를
식별한다 — 같은 README라도 KB가 다르면 결과 비교가 무의미하므로 재현성의 키다.
"""
from __future__ import annotations

import datetime as _dt
from typing import Literal, Optional

from pydantic import BaseModel, Field

RunStatus = Literal["pending", "running", "waiting_human", "completed", "failed"]


class Run(BaseModel):
    run_id: str                        # = checkpointer thread_id (1:1 매핑)
    graph_name: str = "readme_eval"
    status: RunStatus = "pending"
    workspace: str
    kb_version: Optional[str] = None   # 어떤 KB로 평가했는가 (재현성)
    error: Optional[str] = None
    created_at: _dt.datetime = Field(default_factory=_dt.datetime.now)
    started_at: Optional[_dt.datetime] = None
    completed_at: Optional[_dt.datetime] = None


class RunEvent(BaseModel):
    """run 단위 이벤트 (append-only).

    type: run_created | run_started | node_completed | tool_called |
          hitl_pending | hitl_answered | run_completed | run_failed
    tool_called(kb_search)의 payload에는 query/chunk_ids/scores가 담긴다 —
    retrieval 품질 평가(recall@k)와 인용 추적의 원천 데이터.
    """
    run_id: str
    seq: int
    type: str
    payload: dict = Field(default_factory=dict)
    created_at: _dt.datetime = Field(default_factory=_dt.datetime.now)
