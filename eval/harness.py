"""그래프 비대화형 구동기 (평가용).

main.run()은 콘솔 input()으로 HITL을 받는다. 평가에서는 그게 불가능하므로,
interrupt를 만나면 게이트별로 자동 응답한다:
- 게이트 1(doctype): 분류된 유형을 그대로 승인 (정확도는 별도로 채점)
- 게이트 2(conflict): evaluator 채택 (기본값)
"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from langgraph.types import Command

from src.graph.build import build_graph
from src.infrastructure.persistence.checkpointer import checkpointer_scope


async def _arun_case(doc: str, *, kb_dir: str, thread_id: str) -> dict:
    config = {"configurable": {"thread_id": thread_id}}
    inp: object = {"readme_text": doc, "kb_dir": kb_dir, "conflicts": [], "steps": 0}
    async with checkpointer_scope() as saver:
        app = build_graph(checkpointer=saver)
        while True:
            payload = None
            async for chunk in app.astream(inp, config, stream_mode="updates"):
                if "__interrupt__" in chunk:
                    payload = chunk["__interrupt__"][0].value
            if payload is None:
                break
            gate = payload.get("gate")
            answer = {"result": "auto-approve"} if gate == "doctype" else (
                {"adopt": "evaluator"} if gate == "conflict" else {})
            inp = Command(resume=answer)
        result = (await app.aget_state(config)).values
    return {
        "doc_type": result.get("doc_type") or {},
        "domain_evals": result.get("domain_evals", []),
        "improvements": result.get("improvements") or {},
        "final_report": result.get("final_report", ""),
    }


def run_case(doc: str, *, kb_dir: str, thread_id: str) -> dict:
    """README 텍스트 → {doc_type, domain_evals, improvements, final_report}. 폴백 안전(sync 래퍼)."""
    return asyncio.run(_arun_case(doc, kb_dir=kb_dir, thread_id=thread_id))


def flatten_scores(domain_evals: list[dict]) -> dict[str, int]:
    """도메인별 평가 → {항목명: 점수} 평탄화."""
    out: dict[str, int] = {}
    for ev in domain_evals:
        for it in ev.get("items", []):
            label = it.get("label")
            score = it.get("score")
            if label is not None and isinstance(score, (int, float)):
                out[label] = int(score)
    return out


def shared_kb_dir() -> str:
    """전 케이스가 공유할 KB 디렉토리 (1회 구축 후 재사용)."""
    d = Path(tempfile.gettempdir()) / "readme_eval_kb"
    (d / "kb").mkdir(parents=True, exist_ok=True)
    return str(d / "kb")
