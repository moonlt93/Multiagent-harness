"""API DTO — 요청/응답 스키마 (도메인 모델과 경계 분리).

응답에는 domain 모델(EvaluationResult, HitlRequest)을 재사용한다 —
현 규모에서 별도 응답 DTO는 순수 중복. 요청만 API 전용으로 정의.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from ...domain.models import HitlAnswer  # noqa: F401 — 요청 본문으로 재사용


class EvaluationCreate(BaseModel):
    readme_text: str = Field(..., description="평가할 README 원문")


class EvaluationCreated(BaseModel):
    thread_id: str
    events_url: str
    status: str = "pending"


class ProblemDetail(BaseModel):
    """전역 예외 핸들러의 규격화 응답 (RFC 7807 스타일)."""
    type: str
    title: str
    detail: str = ""
