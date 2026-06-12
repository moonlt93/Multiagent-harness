"""FastAPI 앱 팩토리.

- lifespan: checkpointer_scope(async CM)로 영속 세이버 수명 관리 + 그래프 1회 컴파일
  → 앱 종료 시 커넥션 자동 정리 (CLI와 동일한 자원 규율).
- 전역 예외 핸들러: LLM 업스트림 오류/존재하지 않는 스레드/검증 실패를
  RFC 7807 스타일 problem-json으로 규격화.

실행: uvicorn src.presentation.api.app:app --reload
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

import anthropic
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ...application.evaluation_service import EvaluationService, ThreadNotFound
from ...application.guards import ReadmeValidationError
from ...graph.build import build_graph
from ...infrastructure.persistence.checkpointer import checkpointer_scope
from .routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    workspace_root = Path(os.environ.get("READMEEVAL_WORKSPACE", "_workspace_api"))
    async with checkpointer_scope() as saver:
        app.state.service = EvaluationService(
            build_graph(checkpointer=saver), workspace_root)
        yield
    # checkpointer_scope 종료 → 영속 커넥션 정리


def create_app() -> FastAPI:
    app = FastAPI(title="README 평가 멀티 에이전트 플랫폼", lifespan=lifespan)
    app.include_router(router)

    @app.exception_handler(ReadmeValidationError)
    async def _invalid_readme(_: Request, exc: ReadmeValidationError):
        return JSONResponse(status_code=422, content={
            "type": "invalid_readme", "title": "입력 검증 실패", "detail": str(exc)})

    @app.exception_handler(ThreadNotFound)
    async def _not_found(_: Request, exc: ThreadNotFound):
        return JSONResponse(status_code=404, content={
            "type": "thread_not_found", "title": "평가 스레드 없음", "detail": str(exc)})

    @app.exception_handler(anthropic.APIError)
    async def _llm_error(_: Request, exc: anthropic.APIError):
        # 워커 내부 폴백을 뚫고 경계까지 올라온 LLM 오류 — 502로 규격화
        return JSONResponse(status_code=502, content={
            "type": "llm_upstream_error", "title": "LLM 호출 실패",
            "detail": str(getattr(exc, "message", exc))})

    return app


app = create_app()
