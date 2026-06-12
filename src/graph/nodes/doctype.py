"""doctype 노드 — 문서 유형 분류 에이전트 (순차, 게이트 1 이전)."""
from __future__ import annotations

from pathlib import Path

from ...infrastructure.llm.client import MODEL_LEAD
from ...infrastructure.llm.react_runtime import run_react
from ...infrastructure.rag.retrieve import Retriever
from ..prompts import DOCTYPE_SCHEMA, DOCTYPE_SYSTEM
from ..state import ReadmeState


async def doctype_agent(state: ReadmeState) -> dict:
    retriever = Retriever(Path(state["kb_dir"]))
    result, trace = await run_react(
        agent="doctype-agent",
        system=DOCTYPE_SYSTEM,
        task=f"[README]\n{state['readme_text'][:5000]}",
        retriever=retriever,
        result_schema=DOCTYPE_SCHEMA,
        model=MODEL_LEAD,       # 게이트1 전제 → 상위 티어
        effort="high",
    )
    if result is None:  # 오프라인/실패 폴백
        result = {"primary_type": "library", "toss_category": ["reference"],
                  "evidence": "(폴백)", "confidence": 0.5}
    return {"doc_type": result, "react_trace": trace,
            "warnings": [t["observation"] for t in trace if t.get("action") == "warning"]}
