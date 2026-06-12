"""synthesize 노드 — 최종 리포트 결정적 렌더링 (LLM 미사용, 취합 토큰 0)."""
from __future__ import annotations

from ..state import ReadmeState


def synthesize_node(state: ReadmeState) -> dict:
    dt = state.get("doc_type") or {}
    lines = ["# README 평가 리포트", ""]
    lines.append(f"**문서 유형:** {dt.get('primary_type')} / {dt.get('toss_category')}")
    decision = state.get("human_decision")
    lines.append("\n## 항목별 점수 (도메인 에이전트 병렬 평가)")
    for ev in state.get("domain_evals", []):
        lines.append(f"\n### {ev.get('domain', '?')}-agent")
        # 비정상/부분 제출에도 종합이 죽지 않도록 전부 .get() 접근
        for it in ev.get("items", []):
            lines.append(
                f"- {it.get('label', '?')}: {it.get('score', '-')}/5 — "
                f"{it.get('rationale', '')} {it.get('citation', '')}"
            )
    lines.append("\n## 개선 예시")
    for it in (state.get("improvements") or {}).get("items", []):
        lines.append(f"### {it.get('label', '?')} ({it.get('priority', '-')})")
        lines.append(f"- Before: {it.get('before', '')}")
        lines.append(f"- After: {it.get('after', '')}")
        lines.append(f"- 근거: {it.get('principle', '')}")
    if decision:
        lines.append(f"\n## HITL 결정\n- {decision}")

    # degraded 가시화 — 해시 폴백·검색 0건·재인덱스 등은 점수 신뢰도에 직결되므로
    # 리포트에서 숨기지 않는다 (중복은 제거, 순서 보존)
    warns = list(dict.fromkeys(state.get("warnings", [])))
    if warns:
        lines.append("\n## ⚠️ 품질 경고 (degraded)")
        lines.extend(f"- {w}" for w in warns)
    if state.get("kb_version"):
        lines.append(f"\n*KB 버전: {state['kb_version']}*")
    return {"final_report": "\n".join(lines)}
