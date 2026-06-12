"""도메인 엔티티 — 의존성 0 (Pydantic만). 외부 프레임워크/인프라 import 금지.

그래프 내부는 성능상 dict로 흐르지만, **계층 경계(서비스↔프레젠테이션)**에서는
반드시 이 모델로 검증한다. HITL payload 계약(HitlRequest/HitlAnswer)도 여기가 원본.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class DocType(BaseModel):
    primary_type: str = "unknown"
    toss_category: list[str] = Field(default_factory=list)
    evidence: str = ""
    confidence: float = 0.0


class ScoreItem(BaseModel):
    label: str
    score: int = 0
    rationale: str = ""
    citation: str = ""


class DomainEval(BaseModel):
    domain: str
    items: list[ScoreItem] = Field(default_factory=list)


class ImprovementItem(BaseModel):
    label: str
    priority: str = ""
    before: str = ""
    after: str = ""
    principle: str = ""
    conflict_with_evaluator: bool = False


class Improvements(BaseModel):
    items: list[ImprovementItem] = Field(default_factory=list)


class HitlRequest(BaseModel):
    """interrupt payload 계약 (graph/nodes/gates.py와 동일 구조)."""
    gate: Literal["doctype", "conflict"]
    question: str = ""
    proposed: Optional[dict] = None      # 게이트 1: 제안된 doc_type
    conflicts: list = Field(default_factory=list)  # 게이트 2: 충돌 목록


class HitlAnswer(BaseModel):
    """사람 응답. 게이트별 사용 필드가 다르다 — to_resume()이 resume dict로 변환."""
    result: Optional[str] = None         # 게이트 1: "승인" 등
    doc_type: Optional[dict] = None      # 게이트 1: 정정 유형
    adopt: Optional[Literal["evaluator", "advisor"]] = None  # 게이트 2

    def to_resume(self) -> dict:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class EvaluationResult(BaseModel):
    thread_id: str
    status: Literal["pending", "running", "waiting_human", "completed"] = "pending"
    doc_type: Optional[DocType] = None
    domain_evals: list[DomainEval] = Field(default_factory=list)
    improvements: Optional[Improvements] = None
    final_report: str = ""
