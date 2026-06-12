"""그래프 전역 상태.

설계: 도메인 에이전트들이 **병렬**로 결과를 쓰므로, 병렬 쓰기가 일어나는 필드는
reducer(operator.add)로 합친다. supervisor는 이 상태를 읽고 판단만 한다.
"""
from __future__ import annotations

import operator
from typing import Annotated, Optional, TypedDict


class ReadmeState(TypedDict, total=False):
    # 입력
    readme_text: str
    kb_dir: str

    # doctype-agent 산출 + 게이트 1
    doc_type: Optional[dict]          # {primary_type, toss_category, evidence, confidence}
    doc_type_confirmed: bool          # 게이트 1 통과 여부

    # 도메인 에이전트 병렬 산출 (Send fan-out → reducer로 병합)
    domain_evals: Annotated[list, operator.add]   # [{domain, items:[{label,score,...}]}]

    # advisor-agent 산출 + 게이트 2
    improvements: Optional[dict]      # {items: [{label, priority, before, after, ...}]}
    conflicts: list                   # 평가자-제안자 충돌 → 게이트 2 트리거
    conflict_resolved: bool           # 게이트 2 통과 여부 (게이트 1과 분리 — 공유 시 게이트 2 미발동 버그)
    human_decision: Optional[dict]    # 마지막 HITL 응답 (기록용)

    # KB/품질 (degraded 가시화 — 침묵 강등 금지)
    kb_version: Optional[str]         # 인덱스 버전 해시 (재현성 — run 메타에 기록)
    warnings: Annotated[list, operator.add]     # 품질 경고 (해시 폴백, 검색 0건, 재인덱스 등)

    # 추적/제어
    react_trace: Annotated[list, operator.add]  # 각 에이전트의 ReAct 스텝 + supervisor 판단
    judgment: Optional[str]           # supervisor의 최근 판단 사유
    final_report: Optional[str]
    steps: int                        # supervisor 판단 횟수 (무한루프 방지)
