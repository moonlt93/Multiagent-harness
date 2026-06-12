"""FastAPI 의존성 주입 — 서비스 주입 + 인증 가드.

- get_service: lifespan에서 만든 EvaluationService를 app.state에서 꺼낸다
  (테스트에서 dependency_overrides로 가짜 서비스 주입 가능 — 테스트 용이성).
- require_api_key: 인가 가드(비관심사). READMEEVAL_API_KEY가 설정된 경우에만
  X-API-Key 헤더를 검사한다 — 미설정이면 개발 모드(open).
"""
from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException, Request

from ...application.evaluation_service import EvaluationService


def get_service(request: Request) -> EvaluationService:
    return request.app.state.service


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = os.environ.get("READMEEVAL_API_KEY", "")
    if not expected:
        return  # 개발 모드 — 인증 비활성
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")
