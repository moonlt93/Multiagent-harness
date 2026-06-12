"""Run 메타데이터·이벤트 영속화 (SQLite) — reviewer 문서 P0의 첫 슬라이스.

- RunRepository: runs 테이블 — 실행 단위의 수명주기 기록 (재시작 후 조회 가능)
- EventStore:    run_events 테이블 — append-only 이벤트 이력 (감사·재생의 원천)

설계: 호출당 커넥션(짧은 메타 쓰기 — 풀링 불필요), 인터페이스는 Postgres로
교체 가능하게 표준 SQL만 사용. 그래프 상태(체크포인트)와는 별개다 —
체크포인트는 "그래프가 어디까지 갔나", 여기는 "플랫폼이 무엇을 실행했나".
"""
from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from pathlib import Path
from typing import Optional

from ...domain.run_models import Run, RunEvent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    graph_name   TEXT NOT NULL,
    status       TEXT NOT NULL,
    workspace    TEXT NOT NULL,
    kb_version   TEXT,
    error        TEXT,
    created_at   TEXT NOT NULL,
    started_at   TEXT,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS run_events (
    run_id     TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    type       TEXT NOT NULL,
    payload    TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""


def _connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(_SCHEMA)
    return con


class RunRepository:
    def __init__(self, db_path: Path):
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        _connect(self._path).close()  # 스키마 선생성

    def create(self, run: Run) -> None:
        with _connect(self._path) as con:
            con.execute(
                "INSERT INTO runs (run_id, graph_name, status, workspace, kb_version,"
                " error, created_at, started_at, completed_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (run.run_id, run.graph_name, run.status, run.workspace, run.kb_version,
                 run.error, run.created_at.isoformat(),
                 run.started_at.isoformat() if run.started_at else None,
                 run.completed_at.isoformat() if run.completed_at else None),
            )

    def update(self, run_id: str, *, status: Optional[str] = None,
               kb_version: Optional[str] = None, error: Optional[str] = None,
               mark_started: bool = False, mark_completed: bool = False) -> None:
        sets, args = [], []
        if status is not None:
            sets.append("status = ?"); args.append(status)
        if kb_version is not None:
            sets.append("kb_version = ?"); args.append(kb_version)
        if error is not None:
            sets.append("error = ?"); args.append(error)
        if mark_started:  # 최초 시작 시각만 기록 (HITL 재개로 덮어쓰지 않음)
            sets.append("started_at = COALESCE(started_at, ?)")
            args.append(_dt.datetime.now().isoformat())
        if mark_completed:
            sets.append("completed_at = ?"); args.append(_dt.datetime.now().isoformat())
        if not sets:
            return
        with _connect(self._path) as con:
            con.execute(f"UPDATE runs SET {', '.join(sets)} WHERE run_id = ?",
                        (*args, run_id))

    def get(self, run_id: str) -> Run | None:
        with _connect(self._path) as con:
            row = con.execute(
                "SELECT run_id, graph_name, status, workspace, kb_version, error,"
                " created_at, started_at, completed_at FROM runs WHERE run_id = ?",
                (run_id,)).fetchone()
        if row is None:
            return None
        keys = ["run_id", "graph_name", "status", "workspace", "kb_version", "error",
                "created_at", "started_at", "completed_at"]
        return Run.model_validate(dict(zip(keys, row)))


class EventStore:
    def __init__(self, db_path: Path):
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        _connect(self._path).close()

    def append(self, run_id: str, type_: str, payload: dict | None = None) -> int:
        """이벤트 추가 → seq 반환. 단일 트랜잭션에서 MAX(seq)+1 (append-only)."""
        with _connect(self._path) as con:
            (seq,) = con.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM run_events WHERE run_id = ?",
                (run_id,)).fetchone()
            con.execute(
                "INSERT INTO run_events (run_id, seq, type, payload, created_at)"
                " VALUES (?,?,?,?,?)",
                (run_id, seq, type_,
                 json.dumps(payload or {}, ensure_ascii=False, default=str),
                 _dt.datetime.now().isoformat()),
            )
        return seq

    def for_run(self, run_id: str, *, after_seq: int = 0) -> list[RunEvent]:
        """seq 순 이벤트 재생 (after_seq 이후만 — SSE Last-Event-ID 대비)."""
        with _connect(self._path) as con:
            rows = con.execute(
                "SELECT run_id, seq, type, payload, created_at FROM run_events"
                " WHERE run_id = ? AND seq > ? ORDER BY seq",
                (run_id, after_seq)).fetchall()
        return [
            RunEvent(run_id=r[0], seq=r[1], type=r[2],
                     payload=json.loads(r[3]), created_at=r[4])
            for r in rows
        ]
