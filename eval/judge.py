"""LLM-as-judge — 루브릭 기반 평가 리포트 품질 채점 (스펙 §10).

코드 기반 검증(유형 정확도·점수 임계)이 못 잡는 정성 품질을 0.0~1.0으로 채점한다.
judge는 상위 티어 모델(MODEL_LEAD)을 쓰고, 동일 루브릭으로 일관 적용한다.
"""
from __future__ import annotations

from src.infrastructure.llm import client as llm

_RUBRIC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "grounding": {"type": "number", "description": "근거 인용 충실도 0~1"},
        "actionability": {"type": "number", "description": "개선안의 적용 가능성 0~1"},
        "rubric_fit": {"type": "number", "description": "문서 유형에 맞는 평가였는가 0~1"},
        "overall": {"type": "number", "description": "종합 0~1"},
        "pass": {"type": "boolean", "description": "overall>=0.6 통과"},
        "comment": {"type": "string"},
    },
    "required": ["grounding", "actionability", "rubric_fit", "overall", "pass", "comment"],
}

_RUBRIC = (
    "너는 README 평가 리포트의 품질을 심사하는 심판이다. 아래 루브릭으로 0.0~1.0 채점하라.\n"
    "- grounding: 각 점수가 토스 라이팅 원칙 근거(출처 인용)로 뒷받침되는가\n"
    "- actionability: 개선안이 추상 조언이 아니라 적용 가능한 before/after인가\n"
    "- rubric_fit: 판정된 문서 유형에 적합한 항목으로 평가했는가\n"
    "- overall: 종합 품질. pass는 overall>=0.6\n"
    "근거 없이 후하게 주지 마라."
)


def judge_report(report: str) -> dict:
    """평가 리포트 1건을 채점. 오프라인이면 None 표식 반환."""
    if not llm.available():
        return {"skipped": True, "reason": "offline"}
    return llm.complete_json(
        f"{_RUBRIC}\n\n[심사 대상 리포트]\n{report[:6000]}",
        _RUBRIC_SCHEMA,
        model=llm.MODEL_LEAD,
        effort="medium",
        max_tokens=4000,
    )
