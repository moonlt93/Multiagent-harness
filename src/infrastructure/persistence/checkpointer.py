"""체크포인터 선택 (스펙 §6 — 내구 실행).

그래프가 async(.astream/.ainvoke)이므로 영속 백엔드도 async 세이버를 쓴다.
async 컨텍스트 매니저(`checkpointer_scope`)로 제공하여, 세이버 커넥션이
실행 스코프 안에서 열리고 끝나면 깔끔히 닫히도록 한다(버그1 — close 누수 방지).

기본은 MemorySaver(인메모리, 의존성 0). 환경변수로 영속 백엔드를 켠다:
  READMEEVAL_CHECKPOINT=sqlite[:경로]   # 예: sqlite 또는 sqlite:/tmp/ckpt.db
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from langgraph.checkpoint.memory import MemorySaver

DEFAULT_DB = ".readme_eval_checkpoints.sqlite"


@asynccontextmanager
async def checkpointer_scope():
    """async with로 사용. 체크포인터를 yield하고, 종료 시 영속 커넥션을 닫는다."""
    spec = os.environ.get("READMEEVAL_CHECKPOINT", "").strip()

    if spec == "sqlite" or spec.startswith("sqlite:"):
        path = spec.split(":", 1)[1] if ":" in spec else DEFAULT_DB
        try:
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        except ModuleNotFoundError:
            print("[경고] langgraph-checkpoint-sqlite 미설치 → MemorySaver로 폴백")
            yield MemorySaver()
            return
        # AsyncSqliteSaver는 async CM — 스코프 종료 시 커넥션 자동 정리
        async with AsyncSqliteSaver.from_conn_string(path) as saver:
            yield saver
        return

    if spec and spec != "memory":
        print(f"[경고] 알 수 없는 체크포인터 '{spec}' → MemorySaver")
    yield MemorySaver()  # 기본/메모리: 닫을 자원 없음
