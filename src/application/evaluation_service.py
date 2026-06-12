"""EvaluationService — 유즈케이스 계층.

그래프 실행/HITL 재개/결과 조회/산출물 영속화를 캡슐화한다.
프레젠테이션(CLI/API)은 이 서비스만 알고, LangGraph 타입은 여기서 끝난다
(밖으로는 domain 모델과 서비스 이벤트만 노출).
"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import AsyncIterator, Literal

from langgraph.types import Command
from pydantic import BaseModel

from ..domain.models import (
    DocType,
    DomainEval,
    EvaluationResult,
    HitlAnswer,
    HitlRequest,
    Improvements,
)
from ..domain.run_models import Run
from ..infrastructure.persistence.run_repository import EventStore, RunRepository
from .guards import scrub_secrets, validate_readme


class ThreadNotFound(KeyError):
    """존재하지 않는 thread_id 조회 (API에서 404로 매핑)."""


# --------- 서비스 이벤트 (프레젠테이션이 구독) ---------

class NodeDone(BaseModel):
    type: Literal["node"] = "node"
    node: str


class HitlPending(BaseModel):
    type: Literal["hitl"] = "hitl"
    request: HitlRequest


class Completed(BaseModel):
    type: Literal["completed"] = "completed"
    result: EvaluationResult


ServiceEvent = NodeDone | HitlPending | Completed


class EvaluationService:
    """그래프 1개 + 스레드별 워크스페이스. 상태는 체크포인터에 있다(서비스는 얇게)."""

    def __init__(self, graph, workspace_root: Path,
                 run_repo: RunRepository | None = None,
                 event_store: EventStore | None = None):
        self._graph = graph
        self._root = Path(workspace_root)
        self._pending: dict[str, object] = {}    # tid → 다음 입력(초기 dict 또는 Command)
        self._workspaces: dict[str, Path] = {}   # tid → 산출물 디렉토리
        # Run 수명주기·이벤트는 SQLite에 영속 (재시작 후에도 조회·감사 가능).
        # _pending/_workspaces는 실행 캐시이고, 기록의 원천은 저장소다.
        db = self._root / "runs.sqlite"
        self._runs = run_repo or RunRepository(db)
        self._events = event_store or EventStore(db)

    # --------- 시작/재개 ---------

    def start(self, readme_text: str, *, workspace: Path | None = None,
              kb_dir: Path | None = None) -> str:
        """입력 가드 통과 후 thread 등록. 실행은 stream() 구독 시 시작된다."""
        readme_text = validate_readme(readme_text)  # 가드: 빈/과대 입력 차단
        tid = f"eval-{_dt.datetime.now():%Y%m%d%H%M%S%f}"
        ws = Path(workspace) if workspace else (self._root / "threads" / tid)
        ws.mkdir(parents=True, exist_ok=True)
        kb = Path(kb_dir) if kb_dir else (self._root / "kb")
        kb.mkdir(parents=True, exist_ok=True)
        self._workspaces[tid] = ws
        self._pending[tid] = {
            "readme_text": readme_text, "kb_dir": str(kb),
            "conflicts": [], "steps": 0,
        }
        self._runs.create(Run(run_id=tid, workspace=str(ws)))
        self._events.append(tid, "run_created", {"graph_name": "readme_eval"})
        return tid

    def resume(self, tid: str, answer: HitlAnswer) -> None:
        """HITL 응답 접수 — 다음 stream() 구독에서 Command(resume)으로 재개."""
        if tid not in self._workspaces:
            raise ThreadNotFound(tid)
        self._pending[tid] = Command(resume=answer.to_resume())
        # 인적 결정은 append-only 감사 기록 (출구 스크럽 후 저장)
        clean, _ = scrub_secrets(json.dumps(answer.to_resume(), ensure_ascii=False, default=str))
        self._events.append(tid, "hitl_answered", json.loads(clean))

    # --------- 실행 스트림 ---------

    async def stream(self, tid: str) -> AsyncIterator[ServiceEvent]:
        """노드 완료를 흘리다가, interrupt면 HitlPending 후 일시정지, 끝나면 Completed."""
        if tid not in self._workspaces:
            raise ThreadNotFound(tid)
        inp = self._pending.pop(tid, None)
        if inp is None:
            raise ThreadNotFound(f"{tid}: 시작/재개 입력이 없음 (이미 소비됨)")

        config = {"configurable": {"thread_id": tid}}
        interrupt_payload = None
        self._runs.update(tid, status="running", mark_started=True)
        self._events.append(tid, "run_started")
        try:
            async for chunk in self._graph.astream(inp, config, stream_mode="updates"):
                if "__interrupt__" in chunk:
                    interrupt_payload = chunk["__interrupt__"][0].value
                else:
                    for node, update in chunk.items():
                        yield NodeDone(node=node)
                        self._events.append(tid, "node_completed", {"node": node})
                        self._record_tool_calls(tid, update)
        except Exception as e:
            self._runs.update(tid, status="failed", error=str(e)[:500])
            self._events.append(tid, "run_failed", {"error": str(e)[:500]})
            raise

        if interrupt_payload is not None:
            self._runs.update(tid, status="waiting_human")
            self._events.append(tid, "hitl_pending", {
                "gate": interrupt_payload.get("gate"),
                "question": interrupt_payload.get("question"),
            })
            yield HitlPending(request=HitlRequest.model_validate(interrupt_payload))
            return

        result = await self.get_result(tid)
        values = (await self._graph.aget_state(config)).values
        self._persist(tid, values)
        self._runs.update(tid, status="completed", mark_completed=True,
                          kb_version=values.get("kb_version"))
        self._events.append(tid, "run_completed", {"kb_version": values.get("kb_version")})
        yield Completed(result=result)

    def _record_tool_calls(self, tid: str, update) -> None:
        """노드 업데이트의 react_trace에서 kb_search 호출을 tool_called 이벤트로 영속.

        query/chunk_ids/scores가 run 단위로 남아 retrieval 품질 평가(recall@k)와
        인용 추적의 데이터가 된다 (reviewer 문서 EventStore 계약의 RAG 확장).
        """
        if not isinstance(update, dict):
            return
        for t in update.get("react_trace", []):
            if isinstance(t, dict) and t.get("tool") == "kb_search":
                self._events.append(tid, "tool_called", {
                    "agent": t.get("agent"), "tool": "kb_search",
                    "query": t.get("query"), "category": t.get("category"),
                    "chunk_ids": t.get("chunk_ids", []), "scores": t.get("scores", []),
                })

    # --------- 조회 ---------

    async def get_result(self, tid: str) -> EvaluationResult:
        if tid not in self._workspaces:
            raise ThreadNotFound(tid)
        snap = await self._graph.aget_state({"configurable": {"thread_id": tid}})
        values = snap.values or {}
        if not values and tid not in self._pending:
            raise ThreadNotFound(tid)

        report, _ = scrub_secrets(values.get("final_report") or "")  # 유출 가드
        status: str = "pending"
        if report:
            status = "completed"
        elif any(getattr(t, "interrupts", ()) for t in getattr(snap, "tasks", ()) or ()):
            status = "waiting_human"
        elif values:
            status = "running"

        return EvaluationResult(
            thread_id=tid,
            status=status,  # type: ignore[arg-type]
            doc_type=DocType.model_validate(values["doc_type"]) if values.get("doc_type") else None,
            domain_evals=[DomainEval.model_validate(e) for e in values.get("domain_evals", [])],
            improvements=Improvements.model_validate(values["improvements"])
            if values.get("improvements") else None,
            final_report=report,
        )

    # --------- 산출물 영속화 (구 main.py에서 이관) ---------

    def _persist(self, tid: str, values: dict) -> None:
        ws = self._workspaces[tid]

        def dump(name: str, data) -> None:
            (ws / name).write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

        report, findings = scrub_secrets(values.get("final_report") or "")
        if findings:  # 유출 시도 흔적은 운영 가시화
            dump("security_findings.json", {"redacted_patterns": findings})
        (ws / "final_report.md").write_text(report, encoding="utf-8")

        dump("02_doctype.json", values.get("doc_type"))
        dump("02_evaluation.json", {"doc_type": values.get("doc_type"),
                                    "domain_evals": values.get("domain_evals", [])})
        dump("03_improvements.json", values.get("improvements"))
        if values.get("human_decision"):
            dump("hitl_decisions.json", values["human_decision"])

        trace = values.get("react_trace", [])
        # §9 워커 단위 토큰 집계
        usage_by_agent: dict[str, dict] = {}
        for t in trace:
            if t.get("action") == "usage" and isinstance(t.get("observation"), dict):
                u = t["observation"]
                agg = usage_by_agent.setdefault(
                    t["agent"], {"model": u.get("model"), "input_tokens": 0,
                                 "output_tokens": 0, "calls": 0})
                agg["input_tokens"] += u.get("input_tokens", 0)
                agg["output_tokens"] += u.get("output_tokens", 0)
                agg["calls"] += u.get("calls", 0)
        if usage_by_agent:
            dump("token_usage.json", {
                "by_agent": usage_by_agent,
                "total_input_tokens": sum(a["input_tokens"] for a in usage_by_agent.values()),
                "total_output_tokens": sum(a["output_tokens"] for a in usage_by_agent.values()),
            })

        trace_md, _ = scrub_secrets("\n".join(
            f"[{t.get('agent', '?')} #{t.get('step', '-')}] "
            f"Thought: {t.get('thought', '')} | Action: {t.get('action', '')}"
            for t in trace
        ))
        (ws / "react_trace.md").write_text(trace_md, encoding="utf-8")

    def workspace_of(self, tid: str) -> Path:
        if tid not in self._workspaces:
            raise ThreadNotFound(tid)
        return self._workspaces[tid]

    # --------- Run 수명주기 조회 (영속 저장소 — 재시작 후에도 유효) ---------

    def run_info(self, tid: str) -> Run:
        run = self._runs.get(tid)
        if run is None:
            raise ThreadNotFound(tid)
        return run

    def run_events(self, tid: str, *, after_seq: int = 0):
        return self._events.for_run(tid, after_seq=after_seq)
