"""의미 단위 청킹.

하네스 대응: knowledge-base-builder 스킬의 "청킹 규칙" + "청크 메타데이터 스키마".
섹션 단위로 분할, 길면 크기 제한으로 재분할, 인접 청크 간 1문장 오버랩.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .scrape import Page

# principle_category 통제 어휘 (스킬과 동일)
CATEGORY_KEYWORDS = {
    "document_type": ["유형", "type", "학습", "참조", "튜토리얼", "tutorial", "reference"],
    "information_architecture": ["구조", "structure", "정보", "architecture"],
    "headings": ["제목", "heading", "위계", "목차"],
    "overview": ["개요", "overview", "목적", "소개"],
    "clarity": ["명료", "clarity", "모호", "이해"],
    "conciseness": ["간결", "concise", "군더더기", "짧"],
    "specificity": ["구체", "specific", "예시", "example", "명령어"],
    "consistency": ["일관", "consistency", "통일"],
    "writing_with_ai": ["ai", "llm", "프롬프트"],
}

MAX_CHARS = 1200  # 대략 200~500 토큰 범위


def _categorize(text: str, heading: str) -> str:
    haystack = (heading + " " + text).lower()
    best, score = "information_architecture", 0
    for cat, kws in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw.lower() in haystack)
        if hits > score:
            best, score = cat, hits
    return best


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    sentences = re.split(r"(?<=[.。\n])\s+", text)
    chunks, buf, prev = [], "", ""
    for s in sentences:
        if len(buf) + len(s) > MAX_CHARS and buf:
            chunks.append(buf.strip())
            # 직전 '문장'을 다음 청크 앞에 붙여 1문장 오버랩으로 문맥 보존
            buf = f"{prev} {s}".strip() if prev else s
        else:
            buf = f"{buf} {s}".strip()
        prev = s
    if buf.strip():
        chunks.append(buf.strip())
    return chunks


def chunk_pages(pages: "list[Page]") -> list[dict]:
    """Page 리스트 → 청크 리스트. 각 청크는 스킬의 메타데이터 스키마를 따른다."""
    chunks: list[dict] = []
    idx = 1
    for page in pages:
        for section in page.sections:
            for piece in _split_long(section["text"]):
                if not piece.strip():
                    continue
                chunks.append(
                    {
                        "id": f"kb-{idx:04d}",
                        "source_url": page.url,
                        "section": f"{page.title} > {section['heading']}",
                        "principle_category": _categorize(piece, section["heading"]),
                        "doc_type_tags": [],
                        "text": piece.strip(),
                    }
                )
                idx += 1
    return chunks
