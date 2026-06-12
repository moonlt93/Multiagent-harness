"""비관심사(cross-cutting) 보안 가드 — 결정적 코드, LLM 에이전트 아님.

설계 결정: 입력 검증·시크릿 유출 탐지·인가는 규칙으로 판정 가능한 관심사다.
LLM 가드 에이전트를 핫패스에 두면 모든 요청에 비용+지연+비결정성이 추가되고,
패턴 매칭 정확도는 정규식보다 낮다 (스펙 §11 / OWASP: 결정적 통제 우선).
의미적 주입 판별이 필요해지면 eval 파이프라인(오프라인)에 LLM judge로 추가한다.

적용 지점:
- validate_readme: 서비스 진입 시 (CLI/API 공통)
- scrub_secrets: 산출물·리포트·SSE가 경계를 나가기 직전 (유출 차단)
- 인증/인가: presentation/api/deps.py의 require_api_key (FastAPI Depends)
"""
from __future__ import annotations

import re

MAX_README_BYTES = 2 * 1024 * 1024  # 2MB — LLM 입력 상한과 비용 보호

# 시크릿 패턴 (확장 가능). 오탐보다 미탐이 위험하므로 보수적으로 넓게.
_SECRET_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("anthropic_api_key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")),
    ("openai_api_key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{16,}")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]


class ReadmeValidationError(ValueError):
    """입력 README가 평가 불가능한 경우."""


def validate_readme(text: str) -> str:
    """진입 가드: 빈 문서/과대 입력 차단. 통과 시 원문 반환."""
    if not text or not text.strip():
        raise ReadmeValidationError("빈 README — 평가할 내용이 없습니다.")
    if len(text.encode("utf-8", errors="ignore")) > MAX_README_BYTES:
        raise ReadmeValidationError(
            f"README가 {MAX_README_BYTES // (1024*1024)}MB를 초과합니다.")
    return text


def scrub_secrets(text: str) -> tuple[str, list[str]]:
    """유출 가드: 출력 경계에서 시크릿 패턴을 마스킹. (정화본, 발견유형목록) 반환.

    LLM이 입력 README나 KB에서 본 키를 리포트에 그대로 옮겨 적는 경로를 차단한다.
    """
    findings: list[str] = []
    clean = text
    for name, pattern in _SECRET_PATTERNS:
        if pattern.search(clean):
            findings.append(name)
            clean = pattern.sub(f"[REDACTED:{name}]", clean)
    return clean, findings
