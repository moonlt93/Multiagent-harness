"""Supervisor — 순수 상태 판단자 (추론은 하지 않는다).

설계 원칙:
- 추론(ReAct)은 각 도메인 에이전트 내부에서 일어난다 (react_agent.run_react).
- supervisor는 **결과의 상태**만 보고 결정한다: 다음에 누구를 실행할지,
  병렬 fan-out이 필요한지(Send), 사람 질의(HITL)가 필요한지.
- 판단은 결정적(deterministic) — LLM 호출 없음. 모든 판단은 trace에 기록.

흐름:
  doc_type 없음        → doctype_agent
  doc_type 미확정       → hitl_doctype        (게이트 1: 사람 질의)
  도메인 평가 미완       → Send 병렬 fan-out    (structure/language/content)
  개선안 없음           → advisor_agent
  충돌 보고됨           → hitl_conflict        (게이트 2: 사람 질의)
  모두 완료             → synthesize
"""
from __future__ import annotations

from langgraph.types import Send

from .prompts import DOMAIN_SPECS
from .state import ReadmeState

EXPECTED_DOMAINS = tuple(DOMAIN_SPECS)  # ("structure", "language", "content")
MAX_STEPS = 12


def _judge(state: ReadmeState) -> tuple[str, str]:
    """(결정, 사유). 결정은 노드명 또는 'fanout'/'synthesize'."""
    if state.get("steps", 0) >= MAX_STEPS:
        return "synthesize", "판단 횟수 상한 — 현재 상태로 종합"
    if not state.get("doc_type"):
        return "doctype_agent", "문서 유형 미판정 → doctype-agent 실행"
    if not state.get("doc_type_confirmed"):
        return "hitl_doctype", "유형 판정 완료·미확정 → 게이트 1 사람 질의"
    done = {ev["domain"] for ev in state.get("domain_evals", [])}
    missing = [d for d in EXPECTED_DOMAINS if d not in done]
    if missing:
        return "fanout", f"도메인 평가 미완({missing}) → 병렬 fan-out"
    if not state.get("improvements"):
        return "advisor_agent", "평가 완료 → advisor-agent 실행"
    # 주의: human_decision은 게이트 1도 채우므로 판정 기준으로 쓰면 게이트 2가 영원히 미발동.
    # 반드시 게이트 2 전용 플래그(conflict_resolved)로 판정한다.
    if state.get("conflicts") and not state.get("conflict_resolved"):
        return "hitl_conflict", "평가-제안 충돌 보고 → 게이트 2 사람 질의"
    return "synthesize", "모든 결과 수집·충돌 해소 → 종합"


def supervisor_node(state: ReadmeState) -> dict:
    decision, reason = _judge(state)
    step = state.get("steps", 0) + 1
    return {
        "judgment": decision,
        "steps": step,
        "react_trace": [{
            "agent": "supervisor", "step": step,
            "thought": reason, "action": decision,
            "observation": {
                "doc_type": bool(state.get("doc_type")),
                "confirmed": bool(state.get("doc_type_confirmed")),
                "domains_done": sorted({ev["domain"] for ev in state.get("domain_evals", [])}),
                "improvements": bool(state.get("improvements")),
                "conflicts": len(state.get("conflicts") or []),
            },
        }],
    }


def route(state: ReadmeState):
    """conditional edge — 노드명 또는 Send 리스트(병렬 fan-out) 반환."""
    decision = state.get("judgment", "synthesize")
    if decision != "fanout":
        return decision
    done = {ev["domain"] for ev in state.get("domain_evals", [])}
    payload = {
        "readme_text": state["readme_text"],
        "kb_dir": state["kb_dir"],
        "doc_type": state.get("doc_type"),
    }
    return [
        Send(f"{d}_agent", payload)
        for d in EXPECTED_DOMAINS if d not in done
    ]
