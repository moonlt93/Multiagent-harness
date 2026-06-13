# 온보딩 가이드 — README 평가 멀티 에이전트 플랫폼

> 이 프로젝트를 인수인계받는 개발자를 위한 문서다. 컨셉 → 구조 → 정책 → 구현 → API → 테스트 순서로
> 읽으면 코드베이스 전체를 따라갈 수 있다. 각 절은 독립적으로도 참조 가능하다.

---

## 1. 프로젝트 컨셉

**한 줄 요약:** 사용자의 `readMe.md`를 토스 테크니컬 라이팅 원칙([technical-writing.dev](https://technical-writing.dev))으로
평가·개선하는 멀티 에이전트 RAG 플랫폼.

이 저장소는 **같은 설계를 두 가지 형태로** 담고 있다:

| 형태 | 위치 | 역할 |
|---|---|---|
| Claude Code 하네스 | `.claude/agents/`, `.claude/skills/` | Claude Code 세션 안에서 "누가/언제" — 에이전트 역할 정의와 오케스트레이션 규칙 |
| LangGraph 플랫폼 | `src/` | 독립 실행 코드 — "실행". CLI와 FastAPI 두 진입점 제공 |

하네스 문서와 코드가 서로의 거울이다. **한쪽을 바꾸면 다른 쪽도 동기화해야 한다**
(과거에 코드만 재구성하고 하네스 문서를 안 고쳐 정합이 깨진 적이 있다 — `CLAUDE.md` 변경 이력 참조).

핵심 설계 3요소:

1. **Supervisor 패턴** — 중앙 supervisor는 *상태만 보고 판단*하고, 추론은 각 워커가 한다.
2. **ReAct** — 각 도메인 에이전트가 내부에서 Thought → kb_search(도구) → Observation 루프를 돈다.
3. **HITL(human-in-the-loop)** — 사람 확인이 필요한 지점 2곳에서 그래프가 일시정지한다.

---

## 2. 빠른 시작

```bash
# 의존성 (python3 사용 — 이 프로젝트엔 .venv가 없고 시스템에 python 별칭도 없다)
pip install -e .                  # API까지: pip install -e ".[api]"  영속 체크포인터: ".[durable]"
cp .env.example .env              # ANTHROPIC_API_KEY 입력 (없으면 오프라인 폴백으로 구조만 동작)

# CLI 평가 실행
readme-eval ./test/readMe.md      # 또는 python3 -m src.main ./test/readMe.md

# HTTP API
uvicorn src.presentation.api.app:app --reload

# 테스트 (pytest 불필요 — 단독 실행 가능)
python3 tests/test_security.py        # 보안 회귀 4종
python3 tests/test_rag_platform.py    # RAG 정합성 + Run 영속화 9종
python3 -m eval.run_eval --limit 5    # 평가 하네스 (코드 검증 + LLM judge)
```

실행하면 워크스페이스(기본 `_workspace*/`, gitignore 대상)에 KB 인덱스·리포트·실행 기록이 쌓인다 (§8 참조).

---

## 3. 아키텍처

### 3-1. 그래프 흐름 (LangGraph)

```
START → knowledge → supervisor(결정적 상태 판단 — LLM 없음)
                       │
        ┌───── Send 병렬 fan-out ─────┐        각 워커 내부 (react_runtime):
        ▼            ▼               ▼         Thought → kb_search → Observation
  structure-agent language-agent content-agent   → …반복… → submit_result
   (구조/개요)    (명료/간결)   (구체/일관)
        └────────────┴───────────────┘
                       │  (reducer 병합)
   doctype-agent → 🔶게이트1 → [병렬 평가] → advisor-agent → 🔶게이트2(조건부) → synthesize → END
```

- 조립 루트는 [src/graph/build.py](../src/graph/build.py) — **유일하게 전체를 아는 곳**. 모든 워커/게이트는 supervisor로 복귀한다.
- supervisor의 판단 로직은 [src/graph/routing.py](../src/graph/routing.py)의 `_judge()` 한 함수다.
  상태(doc_type 유무, 도메인 평가 완료 여부, 충돌 유무)만 보고 다음 노드를 정하며, `MAX_STEPS=12`로 무한루프를 막는다.
- 병렬 fan-out은 `route()`가 `Send` 리스트를 반환하는 방식. 미완 도메인만 골라 보낸다 (부분 재실행 안전).
- 전역 상태는 [src/graph/state.py](../src/graph/state.py)의 `ReadmeState`. 병렬로 쓰이는 필드
  (`domain_evals`, `react_trace`, `warnings`)는 반드시 `Annotated[list, operator.add]` reducer다.

### 3-2. 클린 아키텍처 4계층 (`src/`)

```
domain/            엔티티 (Pydantic, 의존성 0) — HITL 계약, 평가 결과, Run/RunEvent
application/       유즈케이스 — EvaluationService(실행/재개/조회/영속화), guards(보안), ports
graph/             LangGraph 워크플로우 — state(계약)/routing(제어)/prompts(정책)/nodes(행동)/build(조립)
infrastructure/    llm(client, model_policy, react_runtime) · rag(embed/store/retrieve)
                   · ingestion(scrape/chunk/index) · persistence(checkpointer, run_repository)
presentation/      cli.py(콘솔) · api/(FastAPI — SSE, HITL, 전역 예외 핸들러)
```

의존 방향은 바깥→안 단방향. 프레젠테이션은 `EvaluationService`만 알고, **LangGraph 타입은 graph/와 서비스에서 끝난다**
(라우터·CLI는 domain 모델과 서비스 이벤트 `NodeDone | HitlPending | Completed`만 다룬다).

### 3-3. HITL 게이트 (중요한 버그 이력 포함)

| 게이트 | 시점 | 통과 플래그 |
|---|---|---|
| 게이트 1 | doctype-agent의 문서 유형 판정 후 | `doc_type_confirmed` |
| 게이트 2 | 평가자-제안자 충돌(`conflicts`) 발생 시 (조건부) | `conflict_resolved` |

⚠️ **두 플래그는 반드시 분리 유지.** 과거에 `human_decision` 하나로 판정하다 게이트 2가 영원히 미발동하는
버그가 있었다 — [routing.py](../src/graph/routing.py)의 주석이 그 흔적이다. 게이트 판정 로직을 만질 때 이 불변식을 깨지 마라.

---

## 4. 정책 (설계 결정과 불변식)

코드 곳곳의 "왜 이렇게 했나"를 모아둔 절이다. 수정 전 반드시 읽어라.
근거 스펙은 [docs/multi-agent-platform-spec.md](multi-agent-platform-spec.md) (MUST/SHOULD/MAY + 준수 매트릭스).

### 4-1. 역할 분리
- **supervisor는 결정적이다 — LLM 호출 금지.** 추론이 필요하면 워커 안에서 하라. supervisor에 LLM을 넣으면
  모든 라우팅에 비용·지연·비결정성이 추가된다.
- **노드 격리:** `graph/nodes/` 파일끼리 import 금지. 통신은 state로만 한다.

### 4-2. 모델 정책 ([model_policy.py](../src/infrastructure/llm/model_policy.py))
역할→모델 매핑을 한 곳에 모은다. 노드는 "worker가 필요하다"고만 말한다.

| 롤 | 기본 모델 | 용도 |
|---|---|---|
| lead | claude-opus-4-8 | doctype 분류, advisor 개선안 (판단 민감) |
| worker | claude-sonnet-4-6 | 도메인 채점 (병렬·경량) |
| judge | claude-opus-4-8 | eval LLM-as-judge |
| embed | sentence-transformers/all-MiniLM-L6-v2 | KB 임베딩 (로컬) |

오버라이드: `READMEEVAL_MODEL_{LEAD|WORKER|JUDGE|EMBED}`.
**임베딩 교체는 LLM 교체와 다르다** — 저장된 벡터와 비호환이 되므로 KB 재인덱싱을 수반한다 (§4-3).

### 4-3. RAG 정합성 (이 프로젝트에서 실제로 잡은 버그)
- 인덱스를 빌드한 임베딩 백엔드 ≠ 쿼리 백엔드면 **코사인 유사도가 무의미**해진다
  (전형적 시나리오: 오프라인에서 해시 폴백으로 빌드 → 모델 설치 후 쿼리).
- 방어: 인덱스에 `embed_backend`/`kb_version`(sha256 12자) 메타를 기록하고,
  [knowledge.py](../src/graph/nodes/knowledge.py)가 매 실행 시 현재 백엔드와 대조 → 불일치면
  `rebuild_vectors()`로 **벡터만** 재빌드 (재스크래핑 없음).
- **degraded 침묵 금지:** 해시 폴백 사용·검색 0건·카테고리 폴백은 모두 `state.warnings`로 승격되어
  최종 리포트의 "⚠️ 품질 경고" 섹션에 노출된다. 품질 강등을 조용히 삼키는 코드를 추가하지 마라.

### 4-4. 보안 — 결정적 가드, LLM 에이전트 아님 ([guards.py](../src/application/guards.py))
- 입력 검증(`validate_readme`: 빈/2MB 초과 차단)과 시크릿 마스킹(`scrub_secrets`)은 **정규식 기반 결정적 코드**다.
  LLM 가드를 핫패스에 두면 비용+지연+비결정성만 추가된다 (OWASP: 결정적 통제 우선).
- `scrub_secrets`는 모든 **출력 경계**(리포트 파일, SSE, HITL 감사 기록)에 적용된다. 새 출력 경로를 추가하면 반드시 통과시켜라.
- KB 청크는 untrusted로 래핑되어 프롬프트에 주입된다 (스펙 §11 — KB 주입 방어).
- API 인증은 `READMEEVAL_API_KEY` 설정 시 `X-API-Key` 헤더 (FastAPI `Depends`, [deps.py](../src/presentation/api/deps.py)).

### 4-5. async 규율
- 그래프는 async(`astream`)로 돌고, 워커는 `AsyncAnthropic`을 쓴다.
- **[knowledge_node](../src/graph/nodes/knowledge.py)는 sync def가 불변식이다** — LangGraph가 스레드풀로 돌려주므로
  내부의 동기 임베딩/IO가 이벤트 루프를 막지 않는다. async로 바꾸면 fan-out 전체가 블로킹된다.
- 워커 안에서 동기 검색이 필요하면 `asyncio.to_thread`로 격리한다 ([retrieve.py](../src/infrastructure/rag/retrieve.py)).
- 영속 체크포인터는 [checkpointer_scope()](../src/infrastructure/persistence/checkpointer.py) async CM으로만 열어라 — 커넥션 누수 방지.

### 4-6. 개발 워크플로우
- **모든 작업은 `feature/<작업명>` 브랜치에서.** main 직접 커밋 금지.
- 구조적 변경 시 `CLAUDE.md` 변경 이력 테이블에 한 줄 기록 (날짜/내용/대상/사유) — 하네스 진화 추적용.
- 하네스 문서(`.claude/`)와 `src/` 코드의 정합을 함께 유지하라 (§1).
- `.env`는 절대 커밋 금지 (gitignore 처리됨, 실제 API 키 보유). 커밋 전 `git diff --cached`에 시크릿 패턴 스캔 권장.

---

## 5. 구현 가이드 (모듈별 한 줄 지도)

| 경로 | 무엇 |
|---|---|
| [src/graph/routing.py](../src/graph/routing.py) | supervisor 판단(`_judge`) + Send fan-out(`route`) — 흐름 수정은 여기부터 |
| [src/graph/prompts.py](../src/graph/prompts.py) | 도메인 스펙·프롬프트·결과 JSON 스키마 (순수 데이터 — 채점 기준 수정은 여기) |
| [src/infrastructure/llm/react_runtime.py](../src/infrastructure/llm/react_runtime.py) | ReAct 엔진 — 도구 루프, 재시도, 토큰 계측, retrieval trace(query/chunk_ids/scores) |
| [src/infrastructure/rag/](../src/infrastructure/rag/) | embed(백엔드 식별 포함) → store(numpy 코사인, 카테고리 폴백 표식) → retrieve(인용 포맷) |
| [src/infrastructure/ingestion/](../src/infrastructure/ingestion/) | scrape(technical-writing.dev) → chunk(오버랩 청킹) → index(메타 기록, rebuild_vectors) |
| [src/application/evaluation_service.py](../src/application/evaluation_service.py) | 유즈케이스 허브 — start/stream/resume/get_result + Run 이벤트 영속 + 산출물 저장 |
| [src/infrastructure/persistence/run_repository.py](../src/infrastructure/persistence/run_repository.py) | RunRepository(수명주기) + EventStore(append-only, `after_seq` 재생) |
| [eval/](../eval/) | 20케이스 평가 하네스 — 코드 검증(`_check_case`) + LLM-as-judge |

외부 서비스 의존이 없다: 임베딩은 로컬 모델, 벡터스토어는 numpy, 영속화는 SQLite. 유일한 외부 호출은 Anthropic API와
최초 1회 KB 스크래핑이며, **둘 다 없어도 오프라인 폴백으로 구조는 동작한다** (결과는 degraded 경고와 함께).

---

## 6. API (FastAPI — SSE + HITL)

모든 엔드포인트는 `READMEEVAL_API_KEY` 설정 시 `X-API-Key` 인증. 오류는 RFC 7807 스타일 problem-json
(422 입력 검증 / 404 스레드 없음 / 502 LLM 업스트림 — [app.py](../src/presentation/api/app.py) 전역 핸들러).

```
POST /evaluations {"readme_text": …}          → 202 {thread_id, events_url}
GET  /evaluations/{tid}/events  (SSE)          → event: node {node} … 반복
                                                 event: hitl {gate, question, options}  ← 스트림 종료(일시정지)
POST /evaluations/{tid}/hitl {"result": "승인"} → 202 (재개 예약 — 실행은 다음 구독에서)
GET  /evaluations/{tid}/events  (SSE 재구독)    → node… → event: completed {결과}
GET  /evaluations/{tid}                        → 결과 스냅샷 (pending/running/waiting_human/completed)
```

설계 포인트:
- **HITL은 "응답 접수"와 "재개 실행"이 분리**되어 있다. POST /hitl은 `Command(resume=…)`을 큐잉만 하고,
  실제 재개는 클라이언트가 events를 재구독할 때 일어난다. 클라이언트는 hitl 이벤트 후 반드시 재구독해야 한다.
- SSE로 나가는 모든 데이터는 `scrub_secrets`를 통과한다 ([routes.py](../src/presentation/api/routes.py)의 `_sse`).
- CLI([cli.py](../src/presentation/cli.py))도 같은 서비스 이벤트를 구독한다 — HITL만 `input()`으로 처리. 동작 차이가 보이면 서비스 계층 버그다.

---

## 7. 데이터 & 산출물

워크스페이스(기본 `_workspace*/`) 구조:

| 산출물 | 내용 |
|---|---|
| `kb/index.json`, `kb/chunks/`, `kb/vectors/` | KB 인덱스 — `embed_backend`/`kb_version` 메타 포함 |
| `threads/{tid}/final_report.md` | 최종 리포트 (시크릿 스크럽 + ⚠️품질 경고 + KB 버전 푸터) |
| `threads/{tid}/02_*.json`, `03_*.json` | 중간 산출물 (유형 판정·평가·개선안) |
| `threads/{tid}/token_usage.json` | 워커별 토큰 집계 (스펙 §9) |
| `threads/{tid}/react_trace.md` | ReAct 전체 추적 |
| `runs.sqlite` | **Run 영속화** — 아래 참조 |

`runs.sqlite` 두 테이블 (서버 재시작 후에도 조회·감사 가능):
- `runs` — 수명주기: `pending → running → waiting_human → completed/failed`. `run_id` = LangGraph thread_id(1:1).
  `kb_version`이 기록되어 "어떤 KB로 평가했나" 재현성을 보장한다.
- `run_events` — append-only (PK=`run_id,seq`): `run_created/run_started/node_completed/tool_called/hitl_pending/hitl_answered/run_completed/run_failed`.
  `tool_called`(kb_search) payload의 query/chunk_ids/scores가 **retrieval 품질 평가(recall@k)의 원천 데이터**다.

체크포인터(그래프 상태)와 Run 저장소는 별개다 — 체크포인터는 "그래프가 어디까지 갔나", Run 저장소는 "플랫폼이 무엇을 실행했나".

### 환경변수 요약

| 변수 | 용도 | 기본값 |
|---|---|---|
| `ANTHROPIC_API_KEY` | LLM 호출 (셸 환경변수 > `.env` 순) | 없으면 오프라인 폴백 |
| `READMEEVAL_MODEL_{LEAD\|WORKER\|JUDGE\|EMBED}` | 롤별 모델 오버라이드 | §4-2 표 |
| `READMEEVAL_CHECKPOINT` | `sqlite[:경로]` — 영속 체크포인터 | 메모리 |
| `READMEEVAL_WORKSPACE` | API 워크스페이스 루트 | `_workspace_api` |
| `READMEEVAL_API_KEY` | 설정 시 X-API-Key 인증 활성 | 비활성 |

---

## 8. 테스트 & 평가

모든 테스트는 **API 키 없이, pytest 없이** 단독 실행된다 (미니 러너 내장 — pytest가 있으면 그대로도 돈다).

| 명령 | 검증 대상 |
|---|---|
| `python3 tests/test_security.py` | 신뢰경계(KB 주입 래핑), 시크릿 스크러버, 키 노출 차단 — 4종 |
| `python3 tests/test_rag_platform.py` | 모델 정책, 백엔드 메타·불일치 재인덱스, 카테고리 폴백 표식, retrieval trace 페이로드, 0건 경고, 리포트 경고 렌더링, Run 영속(재시작 시뮬), 서비스 수명주기 통합 — 9종 |
| `python3 -m eval.run_eval [--no-judge] [--limit N]` | 20케이스 E2E — 코드 검증(유형 정확도+점수 임계) + LLM-as-judge. 오프라인이면 SKIP(offline) |

테스트 작성 컨벤션: 외부 의존은 Fake로 대체한다 — `FakeAnthropic`(react_runtime 모듈 속성 교체),
`FakeGraph`(astream/aget_state 흉내). [tests/test_rag_platform.py](../tests/test_rag_platform.py)의 패턴을 따라라.
**회귀 가드 원칙:** 버그를 고치면 반드시 그 시나리오를 재현하는 테스트를 남긴다
(예: `test_backend_mismatch_triggers_reindex`는 §4-3 버그의 재현이다).

---

## 9. 알려진 한계 & 다음 과제

[docs/reviewer/readMe.md](reviewer/readMe.md)(플랫폼화 아키텍트 리뷰)의 마일스톤 중 RAG 우선순위 ①~④는 반영 완료. 남은 것:

1. **진행 중 run의 재시작 복원 미완** — 기록·감사(`runs.sqlite`)는 재시작을 견디지만,
   `EvaluationService._pending`/`._workspaces`는 인메모리 캐시라 서버 재시작 시 in-flight run을 이어가려면
   체크포인터 재바인딩 로직이 필요하다 (reviewer 문서 M2).
2. **retrieval 품질 eval 부재** — `tool_called` 이벤트로 데이터는 쌓이고 있다. 골든셋(질문→기대 chunk_ids)을 만들어
   recall@k를 `eval/`에 추가하는 것이 다음 단계다.
3. **SSE 이벤트 재생 미연결** — `EventStore.for_run(after_seq=…)`은 준비됐지만 API의 Last-Event-ID 헤더 처리는 미구현.
4. **KB 소스 단일** — technical-writing.dev 하나. 소스 추가 시 `ingestion/`과 `principle_category` 매핑 확장 필요.

작업을 시작하기 전 `CLAUDE.md`의 변경 이력 테이블을 훑어라 — 이 프로젝트가 어떤 피드백으로 어떻게 진화해왔는지가
가장 빠른 컨텍스트다.
