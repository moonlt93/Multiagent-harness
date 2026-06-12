"""HITL interrupt 게이트 (hitl.py에서 이동).

- 게이트 1: 문서 유형 판정 후 (항상 발동)
- 게이트 2: 평가자-제안자 충돌 시 (조건부)
LangGraph interrupt()로 사람 입력을 받고 재개한다. checkpointer 필수.

interrupt 규칙(스펙 §7): try/except로 감싸지 않는다 · 노드당 호출 1회 고정 ·
JSON-safe 값만 전달한다. payload 계약은 domain.models.HitlRequest와 동일.
"""
from __future__ import annotations

from langgraph.types import interrupt

from ..state import ReadmeState


def hitl_doctype_node(state: ReadmeState) -> dict:
    """게이트 1: 판정 유형을 사람에게 제시하고 확인·정정받는다."""
    decision = interrupt(
        {
            "gate": "doctype",
            "proposed": state.get("doc_type"),
            "question": "판정된 문서 유형이 맞습니까? 틀리면 doc_type을 정정해 응답하세요.",
        }
    )
    doc_type = (decision or {}).get("doc_type") or state.get("doc_type")
    return {
        "doc_type": doc_type,
        "doc_type_confirmed": True,
        "human_decision": {"gate": "doctype", "result": (decision or {}).get("result", "승인")},
    }


def hitl_conflict_node(state: ReadmeState) -> dict:
    """게이트 2: 평가자/제안자 충돌을 제시하고 채택 결정을 받는다."""
    decision = interrupt(
        {
            "gate": "conflict",
            "conflicts": state.get("conflicts"),
            "question": "평가자와 제안자가 충돌합니다. 어느 쪽을 채택할까요? "
            "{'adopt': 'evaluator'|'advisor'} 형태로 응답하세요.",
        }
    )
    return {
        "human_decision": {"gate": "conflict", **(decision or {"adopt": "evaluator"})},
        "conflict_resolved": True,  # 게이트 2 전용 플래그 (human_decision은 게이트 1도 쓰므로 판정에 사용 금지)
        "conflicts": [],  # 해소 표시
    }
