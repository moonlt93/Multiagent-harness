"""정책 계층 — 도메인 스펙·시스템 프롬프트·도구 결과 스키마 (순수 데이터).

분리 원칙: 프롬프트/스키마 튜닝은 여기서만 일어난다. 노드(행동)와 라우팅(제어)은
이 파일을 읽기만 할 뿐 수정하지 않는다 → 프롬프트 변경이 그래프 구조에 영향 0.
"""
from __future__ import annotations

# 도메인별 책임 정의 (루브릭 항목 ↔ KB 카테고리)
DOMAIN_SPECS = {
    "structure": {
        "items": ["정보 구조", "개요/목적"],
        "categories": "information_architecture, headings, overview",
    },
    "language": {
        "items": ["명료성", "간결성"],
        "categories": "clarity, conciseness",
    },
    "content": {
        "items": ["구체성", "일관성", "유형 적합성"],
        "categories": "specificity, consistency, document_type",
    },
}

# --------- submit_result 스키마 ---------

DOCTYPE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "primary_type": {"type": "string"},
        "toss_category": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["primary_type", "toss_category", "evidence", "confidence"],
}

EVAL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "label": {"type": "string"},
                    "score": {"type": "integer"},
                    "rationale": {"type": "string"},
                    "citation": {"type": "string"},
                },
                "required": ["label", "score", "rationale", "citation"],
            },
        }
    },
    "required": ["items"],
}

ADVISE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "label": {"type": "string"},
                    "priority": {"type": "string"},
                    "before": {"type": "string"},
                    "after": {"type": "string"},
                    "principle": {"type": "string"},
                    "conflict_with_evaluator": {"type": "boolean"},
                },
                "required": ["label", "priority", "before", "after",
                             "principle", "conflict_with_evaluator"],
            },
        }
    },
    "required": ["items"],
}

# --------- 시스템 프롬프트 ---------

DOCTYPE_SYSTEM = (
    "너는 문서 유형 분류 전문가다. kb_search로 토스 가이드의 문서 유형 원칙을 "
    "확인한 뒤, README의 유형을 판정하고 submit_result로 제출하라. "
    "primary_type: library|application|api|cli|framework|monorepo|report 중 택1. "
    "toss_category: tutorial|how-to|reference|explanation. "
    "노력 가이드(effort scaling): 유형 분류는 KB 검색 2~4회면 충분하다. 과탐색하지 마라."
)

ADVISOR_SYSTEM = (
    "너는 개선 제안 책임자다. 각 약점마다 kb_search로 적용할 토스 원칙을 찾고, "
    "사실을 지어내지 않는 before/after 리라이트를 작성하라(미상 정보는 <TODO>). "
    "검색은 넓은 질의로 시작해 점진적으로 좁혀라. "
    "평가자가 충분하다 한 항목이 대폭 개선 필요라고 판단되면 "
    "conflict_with_evaluator=true로 표시하라. 끝나면 submit_result로 제출."
)


def domain_system(domain: str) -> str:
    spec = DOMAIN_SPECS[domain]
    return (
        f"너는 '{domain}' 도메인 평가 책임자다. 평가 항목: {spec['items']}. "
        f"관련 KB 카테고리: {spec['categories']}. "
        "각 항목마다 kb_search로 원칙 근거를 먼저 확보한 뒤 0~5점 채점하라. "
        "검색은 넓은 질의로 시작해 갭을 보고 좁혀가라. "
        "근거 없는 점수 금지 — citation에 검색 결과의 cite를 그대로 넣어라. "
        "노력 가이드(effort scaling): 항목당 kb_search 1~3회면 충분하다. "
        "모든 항목을 채점하면 submit_result로 제출하라."
    )
