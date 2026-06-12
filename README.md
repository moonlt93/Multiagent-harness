# README 평가 멀티 에이전트 플랫폼

supervisor 패턴 + ReAct + human-in-the-loop을 갖춘 멀티 에이전트 README 평가 플랫폼.
토스 테크니컬 라이팅 가이드([technical-writing.dev](https://technical-writing.dev))를 RAG 지식 베이스로 삼아
`readMe.md`를 평가하고 개선 예시를 제시한다. **CLI와 FastAPI(SSE/HITL) 두 프레젠테이션을 제공한다.**

> 이 코드는 Claude Code 하네스(`.claude/agents`, `.claude/skills`)의 설계를 LangGraph로 구현한 것이다.
> 하네스가 "누가/언제", 이 코드가 "실행"을 담당한다. 모듈별 대응은 각 파일 docstring 참조.

## 아키텍처

**supervisor는 결과 상태에 따른 판단만 하고(결정적, LLM 없음), 추론(ReAct)은 도메인별 책임 에이전트 내부에서 단계적으로 일어난다.** 독립 도메인은 `Send`로 병렬 실행된다.

```
START → knowledge → supervisor(상태 판단만)
                       │
        ┌───── Send 병렬 fan-out ─────┐        각 에이전트 내부 (react_runtime):
        ▼            ▼               ▼         Thought → kb_search(도구) → Observation
  structure-agent language-agent content-agent   → …반복… → submit_result
   (구조/개요)    (명료/간결)   (구체/일관/유형)
        └────────────┴───────────────┘
                       │  (reducer 병합)
   doctype-agent → 🔶게이트1 → [병렬 평가] → advisor-agent → 🔶게이트2(조건부) → synthesize → END
```

### 클린 아키텍처 레이어

```
src/
├── domain/            # 엔티티 (Pydantic, 의존성 0) — HITL 계약·평가 결과 모델
├── application/       # 유즈케이스 — EvaluationService(실행/재개/조회/영속화),
│   │                  #   guards(입력 검증·시크릿 스크러버 — 결정적 비관심사 보안), ports
├── graph/             # LangGraph 워크플로우 (역할별 분리)
│   ├── state.py       #   데이터 계약 (reducer)
│   ├── routing.py     #   supervisor 판단·Send fan-out (제어)
│   ├── prompts.py     #   도메인 스펙·프롬프트·스키마 (정책 — 순수 데이터)
│   ├── nodes/         #   행동 — knowledge/doctype/domains/advisor/gates/synthesize
│   └── build.py       #   조립 루트 (유일하게 전체를 아는 곳)
├── infrastructure/
│   ├── llm/           #   client(모델 티어) + react_runtime(ReAct 엔진 = SDK 어댑터)
│   ├── rag/           #   임베딩·벡터스토어·검색
│   ├── ingestion/     #   스크래핑·청킹·인덱싱
│   └── persistence/   #   checkpointer_scope (async CM — 영속 세이버 수명 관리)
└── presentation/
    ├── cli.py         #   콘솔 어댑터 (HITL = input())
    └── api/           #   FastAPI — SSE 스트리밍, HITL 엔드포인트, 전역 예외 핸들러
```

| 계층 규칙 | 내용 |
|---|---|
| 노드 격리 | `graph/nodes/`는 서로 import 금지 — 상태로만 통신 |
| LangGraph 경계 | LangGraph 타입은 `graph/`+서비스에서 끝남 — 라우터/CLI는 도메인 모델만 |
| 비관심사 보안 | 입력 검증·시크릿 마스킹은 `guards.py`(결정적 코드), 인가는 API `Depends` — LLM 에이전트 아님 |
| 블로킹 금지 | async 워커 안의 동기 임베딩 검색은 `asyncio.to_thread`로 격리 |

## 모델

- 역할→모델 정책(`infrastructure/llm/model_policy.py`): 리드 **claude-opus-4-8** · 워커 **claude-sonnet-4-6** · judge · **embed**(임베딩도 역할) — `READMEEVAL_MODEL_{LEAD|WORKER|JUDGE|EMBED}`로 교체
- 임베딩: 로컬 `all-MiniLM-L6-v2` (없으면 해시 폴백 — **품질 경고로 가시화**) — 외부 임베딩 API 불필요
- 벡터스토어: 로컬 numpy 코사인 — 외부 벡터DB 불필요. 인덱스에 `embed_backend`/`kb_version` 메타 기록, 쿼리 백엔드 불일치 시 자동 재인덱스(코사인 무의미 방지)

## 설치 & 실행

```bash
pip install -e .                       # API까지 쓰려면: pip install -e ".[api]"
cp .env.example .env                   # .env에 ANTHROPIC_API_KEY 입력 (없으면 오프라인 폴백)

# CLI
readme-eval ./path/to/README.md        # 또는: python -m src.main ./path/to/README.md

# HTTP API
uvicorn src.presentation.api.app:app   # READMEEVAL_API_KEY 설정 시 X-API-Key 인증 활성
```

### API 흐름 (SSE + HITL)

```
POST /evaluations {"readme_text": …}        → 202 {thread_id}
GET  /evaluations/{tid}/events  (SSE)        → node…/hitl(게이트 질문 후 일시정지)
POST /evaluations/{tid}/hitl {"result":"승인"} → 202 (재개 예약)
GET  /evaluations/{tid}/events  (SSE 재구독)  → node…/completed
GET  /evaluations/{tid}                      → 평가 결과(JSON)
```

키 우선순위: 셸 환경변수 > 프로젝트 루트 `.env` (`src/config.py`가 로드, `.gitignore`로 커밋 제외).
영속 체크포인트(HITL 장기 대기/재시작 재개): `READMEEVAL_CHECKPOINT=sqlite[:경로]`.

산출물: `{workspace}/final_report.md`(시크릿 스크럽 + ⚠️품질 경고 + KB 버전) · `02_*.json`/`03_*.json` · `token_usage.json` · `react_trace.md`.
Run 영속화: `{workspace}/runs.sqlite` — run 수명주기(pending→running→waiting_human→completed/failed) + append-only 이벤트(`tool_called`에 retrieval query/chunk_ids/scores, `hitl_answered` 감사 기록). 서버 재시작 후에도 조회 가능.

## 평가/테스트

```bash
python -m eval.run_eval --limit 5      # 20케이스 평가 하네스 (코드 검증 + LLM-as-judge)
python tests/test_security.py          # 보안 회귀 (신뢰경계·스크러버·키노출) — CLI 전용
```

## 의존성

`anthropic`, `langgraph`, `sentence-transformers`, `numpy`, `httpx`, `beautifulsoup4`, `python-dotenv`
(+ extras: `[api]` fastapi/uvicorn, `[durable]` AsyncSqliteSaver) — `pyproject.toml` 참조.
