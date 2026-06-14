"""advisor 노드 — before/after 개선안 + 충돌 보고 (순차, 게이트 2 트리거)."""
from __future__ import annotations

from pathlib import Path

from ...infrastructure.llm.client import MODEL_LEAD
from ...infrastructure.llm.react_runtime import run_react
from ...infrastructure.rag.retrieve import Retriever
from ..prompts import ADVISE_SCHEMA, ADVISOR_SYSTEM
from ..state import ReadmeState


async def advisor_agent(state: ReadmeState) -> dict:
    retriever = Retriever(Path(state["kb_dir"]))
    weaknesses = [
        it for ev in state.get("domain_evals", [])
        for it in ev.get("items", [])
        if isinstance(it, dict) and it.get("score", 5) <= 3
    ]
    result, trace = await run_react(
        agent="advisor-agent",
        system=ADVISOR_SYSTEM,
        task=f"[약점 목록]\n{weaknesses}\n\n[README]\n{state['readme_text'][:5000]}",
        retriever=retriever,
        result_schema=ADVISE_SCHEMA,
        model=MODEL_LEAD,       # 개선 품질 민감 → 상위 티어
        effort="high",
        max_steps=8,
    )
    if result is None:
        result = {"items": [
            {"label": w.get("label", "(미상)"), "priority": "중간", "before": "(원문)",
             "after": "(폴백 개선안)", "principle": w.get("label", "(미상)"),
             "conflict_with_evaluator": False}
            for w in weaknesses
        ]}
    conflicts = [
        {"item": it.get("label", "?"), "advisor_view": "대폭 개선 필요",
         "evidence": it.get("principle", "")}
        for it in result.get("items", [])
        if isinstance(it, dict) and it.get("conflict_with_evaluator")
    ]
    out: dict = {"improvements": result, "react_trace": trace,
                 "warnings": [t["observation"] for t in trace if t.get("action") == "warning"]}
    if conflicts:
        out["conflicts"] = conflicts
    return out
