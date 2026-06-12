---
name: knowledge-base-builder
description: "토스 테크니컬 라이팅 가이드(technical-writing.dev)를 웹 스크래핑하여 PDF/마크다운으로 획득하고, 의미 단위로 청킹하여 검색 가능한 평가 지식 베이스(KB)를 구축한다. 'KB 구축', '지식 베이스', '스크래핑', '문서 수집', '청킹', 'PDF 내재화', 'KB 갱신/재색인' 작업 시 반드시 사용. README 평가의 근거 소스를 만드는 단계."
---

# Knowledge Base Builder — 토스 라이팅 KB 구축

`technical-writing.dev`(토스 테크니컬 라이팅 가이드)를 수집·PDF화·청킹하여 README 평가의 근거 KB를 만든다. knowledge-curator 에이전트가 사용한다.

## 왜 이 단계가 중요한가

평가는 "토스 원칙에 비추어 얼마나 잘 썼는가"를 판정한다. 그 원칙의 출처가 KB다. KB가 부실하거나 출처 추적이 안 되면 평가 점수가 근거 없는 의견이 된다. 그래서 ① 원문 충실 수집, ② 출처 메타데이터 보존, ③ 일관된 청킹이 핵심이다.

## 시드 URL 및 크롤 전략

**시드(진입점):** `https://technical-writing.dev/tutorial/basic-documents.html`

**수집 대상 (튜토리얼 + Step 가이드):**
- 기본 문서 작성 (basic-documents)
- 문서 구조 만들기 (document-structure)
- AI로 글쓰기 (writing-with-ai)
- Step 1: 문서 유형 선택 (학습형/문제해결형/참조형/설명형)
- Step 2: 정보 구조 (제목·개요·구조)
- Step 3: 문장 다듬기 (명료성·간결성·구체성·일관성)

**크롤 절차:**
1. 시드 페이지를 WebFetch로 가져와 네비게이션/목차에서 내부 튜토리얼 링크를 수집한다.
2. 발견한 각 튜토리얼/Step 페이지를 WebFetch로 순회 수집한다. 같은 호스트(`technical-writing.dev`) 내부 링크만 따라간다.
3. 크로스 호스트 리다이렉트는 반환된 URL로 재요청한다.
4. 페이지 구조(제목 위계, 예시 코드블록, before/after 예시)를 보존하여 저장한다.

> 사이트 구조가 바뀌어 링크 수집이 실패하면, 위 "수집 대상" 목록의 알려진 페이지를 직접 요청하는 것으로 폴백한다.

## PDF 내재화

각 페이지를 다음 두 형태로 `_workspace/kb/raw/`에 저장한다:
- **구조 보존 마크다운** (`{slug}.md`) — 청킹의 1차 소스. 제목 위계·예시 보존.
- **PDF** (`{slug}.pdf`) — 원문 스냅샷(내재화 산출물). 마크다운 → PDF 변환(예: `weasyprint`/`md-to-pdf`)으로 생성하거나, 변환 도구가 없으면 마크다운만 보존하고 PDF는 코드 파이프라인 단계로 이관한다.

각 파일 상단에 출처 메타데이터(원본 URL, 수집 일시, 페이지 제목)를 frontmatter로 기록한다.

## 청킹 규칙

목표: **의미 단위 청크**. 한 청크 = 하나의 라이팅 원칙 또는 하나의 예시.

| 규칙 | 내용 |
|------|------|
| 경계 | 섹션(제목) 단위로 먼저 분할. 섹션이 길면 원칙/예시 단위로 재분할 |
| 크기 | 대략 200~500 토큰. before/after 예시는 쌍을 한 청크로 유지(쪼개지 않음) |
| 오버랩 | 인접 청크 간 1~2문장 오버랩으로 문맥 보존 |
| 보존 | 코드블록·before/after 예시는 원문 그대로. 요약·변형 금지 |

**오버피팅 금지:** 특정 페이지에만 맞는 청킹 규칙을 만들지 않는다. 위 일반 규칙을 모든 페이지에 동일 적용한다.

## 청크 메타데이터 스키마

각 청크는 `_workspace/kb/chunks/{id}.json`에 다음 스키마로 저장한다:

```json
{
  "id": "kb-0001",
  "source_url": "https://technical-writing.dev/tutorial/...",
  "section": "문장 다듬기 > 간결성",
  "principle_category": "conciseness",
  "doc_type_tags": ["reference", "library"],
  "text": "원문 청크 텍스트 (원칙/예시 보존)"
}
```

`principle_category`는 토스 가이드 축에 맞춰 통제 어휘로 부여한다:
`document_type`(문서 유형 선택), `information_architecture`(정보 구조), `clarity`(명료성), `conciseness`(간결성), `specificity`(구체성), `consistency`(일관성), `overview`(개요), `headings`(제목 위계), `writing_with_ai`(AI 글쓰기).

`doc_type_tags`는 해당 청크가 어떤 README 유형 평가에 특히 관련되는지 표시(없으면 빈 배열 = 범용).

## KB 인덱스

`_workspace/kb/index.json`에 전체 청크 목록 + 카테고리별 인덱스를 만든다. readme-evaluator/improvement-advisor가 카테고리·키워드로 검색한다. 코드 파이프라인 단계에서는 이 인덱스를 임베딩 벡터스토어로 적재한다(`rag-platform-scaffold` 참조).

```json
{
  "built_at": "2026-06-11T...",
  "source": "technical-writing.dev",
  "chunk_count": 0,
  "by_category": { "clarity": ["kb-0003", "kb-0009"], "...": [] },
  "chunks": ["kb-0001", "..."]
}
```

## 코드 파이프라인 (코드 생성 병행 시)

수집·청킹을 재현하는 Python 모듈을 `src/ingestion/`에 작성한다. 구성:
- `scrape.py` — 시드에서 링크 수집 + 페이지 순회 (requests/httpx + BeautifulSoup 또는 trafilatura)
- `to_pdf.py` — 마크다운 → PDF 변환
- `chunk.py` — 위 청킹 규칙 구현 (섹션 분할 + 크기 제한 + 오버랩)
- `index.py` — 청크 → 메타데이터 JSON + 인덱스 + (선택) 임베딩 적재

청크 스키마와 카테고리 통제 어휘는 위 정의와 코드가 동일해야 한다. 임베딩/벡터스토어 선택은 `rag-platform-scaffold`와 정합.

## 증분 갱신

`_workspace/kb/index.json`이 이미 존재하면 전체 재수집하지 않는다. supervisor가 "KB 갱신"을 명시할 때만 페이지를 다시 가져오고, 변경된 페이지의 청크만 교체한다. 그 외에는 기존 KB 재사용을 보고한다.

## 완료 기준

- [ ] 수집 대상 페이지 전부 또는 누락 목록과 함께 수집됨
- [ ] 모든 청크에 출처 URL + principle_category 메타데이터 존재
- [ ] index.json 생성, chunk_count > 0
- [ ] (코드 병행 시) `src/ingestion/` 파이프라인이 동일 산출물을 재현
