"""평가 라우터 — Router는 Service만 안다 (LangGraph 비인지).

흐름:
  POST /evaluations            → 202 {thread_id, events_url}
  GET  /evaluations/{tid}/events (SSE) → node/hitl/completed 이벤트 스트림
  POST /evaluations/{tid}/hitl → HITL 응답 접수(202) → events 재구독 시 재개
  GET  /evaluations/{tid}      → 결과 스냅샷
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ...application.evaluation_service import (
    Completed,
    EvaluationService,
    HitlPending,
    NodeDone,
)
from ...application.guards import scrub_secrets
from ...domain.models import EvaluationResult, HitlAnswer
from .deps import get_service, require_api_key
from .schemas import EvaluationCreate, EvaluationCreated

router = APIRouter(prefix="/evaluations", tags=["evaluations"],
                   dependencies=[Depends(require_api_key)])


def _sse(event: str, data: dict) -> str:
    payload, _ = scrub_secrets(json.dumps(data, ensure_ascii=False))  # 출구 가드
    return f"event: {event}\ndata: {payload}\n\n"


@router.post("", status_code=202, response_model=EvaluationCreated)
async def create_evaluation(
    body: EvaluationCreate, service: EvaluationService = Depends(get_service),
) -> EvaluationCreated:
    tid = service.start(body.readme_text)
    return EvaluationCreated(thread_id=tid, events_url=f"/evaluations/{tid}/events")


@router.get("/{tid}/events")
async def stream_events(
    tid: str, service: EvaluationService = Depends(get_service),
) -> StreamingResponse:
    async def gen():
        async for event in service.stream(tid):
            if isinstance(event, NodeDone):
                yield _sse("node", {"node": event.node})
            elif isinstance(event, HitlPending):
                yield _sse("hitl", event.request.model_dump())
                return  # 일시정지 — POST /hitl 후 재구독
            elif isinstance(event, Completed):
                yield _sse("completed", event.result.model_dump())

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


@router.post("/{tid}/hitl", status_code=202)
async def submit_hitl(
    tid: str, answer: HitlAnswer, service: EvaluationService = Depends(get_service),
) -> dict:
    service.resume(tid, answer)
    return {"status": "resumed", "events_url": f"/evaluations/{tid}/events"}


@router.get("/{tid}", response_model=EvaluationResult)
async def get_evaluation(
    tid: str, service: EvaluationService = Depends(get_service),
) -> EvaluationResult:
    return await service.get_result(tid)
