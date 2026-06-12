"""도메인 평가 노드 — structure/language/content (병렬 fan-out 대상).

격리 원칙: 세 노드는 서로를 모르고(상호 import 금지) 상태로만 통신한다.
reducer 필드(domain_evals, react_trace)에만 병렬 쓰기 — 단일 필드 쓰기 금지.
"""
from __future__ import annotations

from pathlib import Path

from ...infrastructure.llm.client import MODEL_WORKER
from ...infrastructure.llm.react_runtime import run_react
from ...infrastructure.rag.retrieve import Retriever
from ..prompts import DOMAIN_SPECS, EVAL_SCHEMA, domain_system
from ..state import ReadmeState


def _make_domain_agent(domain: str):
    spec = DOMAIN_SPECS[domain]

    async def node(state: ReadmeState) -> dict:
        retriever = Retriever(Path(state["kb_dir"]))
        doc_type = state.get("doc_type") or {}
        result, trace = await run_react(
            agent=f"{domain}-agent",
            system=domain_system(domain),
            task=(
                f"문서 유형: {doc_type.get('primary_type')} / {doc_type.get('toss_category')}\n"
                f"[README]\n{state['readme_text'][:5000]}"
            ),
            retriever=retriever,
            result_schema=EVAL_SCHEMA,
            model=MODEL_WORKER,     # 경량 도메인 워커 → 하위 티어
            effort="medium",
        )
        if result is None:
            result = {"items": [
                {"label": lb, "score": 3, "rationale": "(폴백)", "citation": "[근거 미발견]"}
                for lb in spec["items"]
            ]}
        return {
            "domain_evals": [{"domain": domain, **result}],
            "react_trace": trace,
            # degraded 신호 승격 — 검색 0건/카테고리 폴백을 리포트·supervisor에 가시화
            "warnings": [t["observation"] for t in trace if t.get("action") == "warning"],
        }

    node.__name__ = f"{domain}_agent"
    return node


structure_agent = _make_domain_agent("structure")
language_agent = _make_domain_agent("language")
content_agent = _make_domain_agent("content")
