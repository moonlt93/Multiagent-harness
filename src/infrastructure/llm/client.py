"""Claude 호출 단일 진입점.

모델 ID/파라미터는 claude-api 스킬로 확정한 값을 사용한다:
- 모델: claude-opus-4-8 (최신 Opus, 하네스 기본값)
- adaptive thinking + output_config.effort (budget_tokens/temperature 미사용 — 4.8에서 400)
- 긴 출력은 streaming으로 받아 타임아웃 방지

인증: 셸 환경변수(ANTHROPIC_API_KEY) 우선, 없으면 프로젝트 루트 .env에서 로드(src.config).
"""
from __future__ import annotations

import json
import os
from typing import Any

import anthropic

from ...config import load_env

from .model_policy import model_for

# §12 모델 티어링 — 리드/핵심 추론은 상위 티어, 경량 도메인 워커는 하위 티어.
# 실제 모델 ID는 model_policy(역할→모델)가 결정한다. 환경변수로 교체 가능.
MODEL = model_for("lead")          # 기본/상위 티어
MODEL_LEAD = model_for("lead")     # doctype 분류·advisor 개선(판단 민감)
MODEL_WORKER = model_for("worker") # 도메인 채점 워커(병렬·경량)
MODEL_JUDGE = model_for("judge")   # eval LLM-as-judge


def _client() -> anthropic.Anthropic:
    load_env()  # .env → 환경변수 (이미 설정돼 있으면 미덮어씀)
    return anthropic.Anthropic()


def complete_json(
    prompt: str,
    schema: dict[str, Any],
    *,
    system: str | None = None,
    model: str | None = None,
    effort: str = "high",
    max_tokens: int = 16000,
) -> dict[str, Any]:
    """structured output(json_schema)으로 검증된 JSON을 받는다. LLM-as-judge(eval)가 사용."""
    client = _client()
    response = client.messages.create(
        model=model or MODEL,
        max_tokens=max_tokens,
        system=system or anthropic.NOT_GIVEN,
        thinking={"type": "adaptive"},
        output_config={
            "effort": effort,
            "format": {"type": "json_schema", "schema": schema},
        },
        messages=[{"role": "user", "content": prompt}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude refusal: {getattr(response, 'stop_details', None)}")
    text = "".join(b.text for b in response.content if b.type == "text")
    if not text:
        # thinking-only 응답 등 텍스트 블록 0개 — raw StopIteration 대신 명시적 에러
        raise RuntimeError("Claude 응답에 텍스트 블록이 없음 (structured output 실패)")
    return json.loads(text)


def available() -> bool:
    """API 키가 설정되어 실제 호출이 가능한지 (.env 포함)."""
    load_env()
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
