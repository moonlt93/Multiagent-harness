"""technical-writing.dev 수집.

하네스 대응: knowledge-base-builder 스킬의 "시드 URL 및 크롤 전략".
시드에서 내부 튜토리얼 링크를 수집하고 각 페이지를 구조 보존 텍스트로 가져온다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

SEED_URL = "https://technical-writing.dev/tutorial/basic-documents.html"
HOST = "technical-writing.dev"

# 사이트 구조 변경 시 폴백으로 직접 요청할 알려진 페이지
KNOWN_PAGES = [
    "https://technical-writing.dev/tutorial/basic-documents.html",
    "https://technical-writing.dev/tutorial/document-structure.html",
    "https://technical-writing.dev/tutorial/writing-with-ai.html",
]


@dataclass
class Page:
    url: str
    title: str
    sections: list[dict] = field(default_factory=list)  # [{"heading", "text"}]


def _discover_links(html: str, base: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    found: list[str] = []
    for a in soup.find_all("a", href=True):
        absolute = urljoin(base, a["href"])
        parsed = urlparse(absolute)
        if parsed.netloc == HOST and "/tutorial/" in parsed.path:
            clean = absolute.split("#")[0]
            if clean not in found:
                found.append(clean)
    return found


def _parse_page(url: str, html: str) -> Page:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else url
    sections: list[dict] = []
    current = {"heading": title, "text": ""}
    # 제목 위계를 보존하며 섹션 단위로 본문을 모은다
    for el in soup.find_all(["h1", "h2", "h3", "p", "li", "pre", "code"]):
        if el.name in ("h1", "h2", "h3"):
            if current["text"].strip():
                sections.append(current)
            current = {"heading": el.get_text(strip=True), "text": ""}
        else:
            text = el.get_text(" ", strip=True)
            if text:
                current["text"] += text + "\n"
    if current["text"].strip():
        sections.append(current)
    return Page(url=url, title=title, sections=sections)


def scrape_guide(
    seed: str = SEED_URL, *, timeout: float = 20.0, max_pages: int = 12
) -> list[Page]:
    """시드에서 출발해 튜토리얼 페이지를 순회 수집. 실패 시 KNOWN_PAGES 폴백."""
    pages: list[Page] = []
    visited: set[str] = set()
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        try:
            resp = client.get(seed)
            resp.raise_for_status()
        except Exception:
            queue = list(KNOWN_PAGES)
        else:
            queue = _discover_links(resp.text, seed) or list(KNOWN_PAGES)
            pages.append(_parse_page(seed, resp.text))
            visited.add(seed.split("#")[0])

        for url in queue:
            if url in visited or len(pages) >= max_pages:
                continue
            visited.add(url)
            try:
                r = client.get(url)
                r.raise_for_status()
                pages.append(_parse_page(url, r.text))
            except Exception:
                continue  # 페이지 실패는 건너뛰고 누락으로 처리
    return pages
