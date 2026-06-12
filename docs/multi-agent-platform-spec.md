# Multi-Agent Platform Best Practice Spec

> 웹 리서치 기반 멀티 에이전트 플랫폼 모범 사례 명세. 요구 수준은 RFC 2119 관례를 따른다:
> **MUST**(필수) / **SHOULD**(강력 권장) / **MAY**(선택). 출처는 문서 하단.
>
> 작성: 2026-06-12 · 적용 대상: 본 README 평가 플랫폼(src/) 및 향후 멀티 에이전트 시스템

---

## 1. 적용 판단 — 멀티 에이전트를 써야 하는가

- **MUST** 멀티 에이전트 채택 전 단일 에이전트로 충분한지 먼저 검토한다. 멀티 에이전트는 단일 대비 **~15배 토큰**을 소모하므로, 작업 가치가 비용을 정당화할 때만 쓴다. [Anthropic]
- 멀티 에이전트가 유리한 조건: ① **무거운 병렬화**(독립 하위 작업 다수), ② 단일 컨텍스트 윈도우 초과 정보량, ③ 다수의 복잡한 도구. [Anthropic]
- 단일 에이전트가 유리한 조건: 전 단계가 공유 컨텍스트를 요구하거나(대부분의 코딩 작업), 병렬화 여지가 적을 때. [Anthropic]

## 2. 아키텍처 패턴

- **MUST** 패턴을 명시적으로 선택하고 문서화한다. 기본 패턴: **fan-out**(병렬 분기), **pipeline**(순차), **supervisor**(중앙 조율), 파생으로 debate(멀티 에이전트+심판), swarm(동적 생성). 실전은 대부분 **하이브리드**다. [DigitalApplied, TrueFoundry]
- **Supervisor 패턴 규칙**:
  - supervisor는 요청 분해 → 위임 → 진행 모니터링 → 산출 검증 → 종합만 담당한다. **콘텐츠 추론은 워커의 책임**이며, supervisor의 판단은 가능한 한 **결정적(상태 기반)**으로 유지해 추적 가능성을 확보한다. [Kore.ai, 본 프로젝트 리뷰]
  - 적합 조건: 추론 투명성·품질 보증·추적성이 실시간 응답성보다 중요한 다중 도메인 워크플로우. [Kore.ai]
- **SHOULD** 워커는 **도메인별 단일 책임**으로 분리하고, 각자 별도 컨텍스트 윈도우에서 동작시켜 병렬 추론과 정보 압축을 얻는다. [Anthropic]
- **SHOULD** 독립적인 워커는 병렬 실행한다(fan-out). 단, 동기 배치 실행은 가장 느린 워커가 전체를 막는 병목을 만든다 — 장기 과제에선 비동기 실행을 검토하되 상태 일관성·에러 전파 복잡도 증가를 감수 조건으로 명시한다. [Anthropic]
- **MAY** 대규모(50+ 에이전트)에선 도메인 클러스터별 supervisor가 상위 조정자에 보고하는 계층 분해를 쓴다. [DecodeTheFuture]

## 3. 위임(Delegation) 명세

- **MUST** 워커에게 위임할 때 4요소를 명시한다: **① 목표(objective) ② 출력 형식 ③ 도구 사용 지침 ④ 작업 경계**. 모호한 지시("~를 조사해")는 중복 작업과 어긋난 결과를 낳는다. [Anthropic]
- **MUST** 복잡도에 비례한 **effort scaling 규칙**을 프롬프트에 내장한다 (예: 단순 사실 확인=에이전트 1·도구 호출 3~10회 / 비교=2~4 에이전트 / 복합 리서치=10+ 에이전트). 과소·과잉 스폰(단순 질의에 50개 서브에이전트) 방지. [Anthropic]
- **SHOULD** 워커 간 직접적 잡담/과잉 업데이트를 막는다 — 통신은 산출물(파일/상태)과 supervisor 경유를 기본으로.

## 4. 추론 설계 (ReAct / Thinking)

- **MUST** 단계적 추론(Thought→Action→Observation)은 **워커 내부**에서 수행하고, 매 스텝을 추적 가능한 trace로 남긴다. thinking을 통제 가능한 스크래치패드로 사용한다. [Anthropic]
- **MUST** 추론 루프에 **스텝 상한**을 둔다 (무한 탐색 방지 — "존재하지 않는 출처를 끝없이 뒤지는" 실패 모드). [Anthropic]
- **SHOULD** 검색형 워커는 **넓은 질의로 시작해 점진적으로 좁힌다** (전문가의 리서치 행동 모방). 처음부터 과도하게 구체적인 질의는 결과 0건으로 이어진다. [Anthropic]
- **SHOULD** 도구 결과 후 interleaved thinking으로 품질 평가·갭 식별·다음 질의 보정을 한다. [Anthropic]
- **MAY** 독립 도구 호출 3개 이상은 동시 실행 (최대 90% 시간 단축). [Anthropic]

## 5. 도구(Tool) 설계

- **MUST** 도구 설명은 "에이전트-도구 인터페이스가 인간-컴퓨터 인터페이스만큼 중요하다"는 기준으로 작성한다 — 나쁜 설명 하나가 에이전트를 완전히 잘못된 길로 보낸다. 각 도구는 뚜렷이 구분되는 목적 + **언제 호출하는지**(트리거 조건)를 설명에 포함한다. [Anthropic]
- **SHOULD** 명시적 휴리스틱을 제공한다: 가용 도구 먼저 검토 → 의도에 맞는 도구 매칭 → 범용보다 특화 도구 우선. [Anthropic]
- **MAY** 에이전트로 도구를 테스트시켜 설명을 자가 개선한다 (40% 완수 시간 개선 사례). [Anthropic]

## 6. 상태 관리

- **MUST** 병렬 워커가 쓰는 상태 필드는 **reducer로 병합**하고, 단일 쓰기 필드와 구분한다. reducer 없는 필드에 병렬 쓰기는 금지. [LangGraph]
- **MUST** **게이트/단계별 통과 플래그는 분리**한다 — 공용 필드 하나로 여러 게이트를 판정하면 한 게이트 통과가 다른 게이트를 영구히 가린다 (본 프로젝트에서 실제 발견된 결함 패턴). [본 프로젝트 리뷰]
- **MUST** 체크포인트 기반 **내구 실행(durable execution)**: 실패 시 처음부터 재시작이 아니라 실패 지점에서 재개. 실행 식별자(thread_id)는 실행마다 유니크하게 — 고정 시 이전 체크포인트가 새 실행에 끌려온다. [Anthropic, LangGraph, 본 프로젝트 리뷰]
- **SHOULD** 컨텍스트 한계 접근 전에 계획·완료 단계를 외부 메모리(파일/스토어)에 저장하고, 재생성 대신 조회한다. [Anthropic]
- **SHOULD** 프로덕션 HITL은 체크포인트를 영속 백엔드(PostgreSQL/Redis)에 저장한다 — 승인 검토는 분·시간·일 단위로 걸릴 수 있다. [GrowwStacks]

## 7. Human-in-the-Loop (HITL)

- **MUST** 게이트 배치 기준: **"에이전트가 이걸 나한테 묻지 않고 해도 괜찮은가?"** — 접근 승인, 설정 변경, 파괴적 행동, 외부 발신은 명시적 승인 필수. [Permit.io, OWASP]
- **MUST** 승인 워크플로우 4요소: ① 행동 직전 pause(interrupt) ② 승인자 알림 ③ 제안 행동+에이전트 근거를 보여주는 검토 인터페이스 ④ 진행/수정/취소 재개 메커니즘. [MachineLearningMastery]
- **MUST** (LangGraph 구현 시) interrupt 규칙: try/except로 감싸지 말 것, 호출 순서를 항상 동일하게 유지할 것, JSON-safe 값만 전달할 것. [LangChain Docs]
- **SHOULD** **calibrated automation**: 고신뢰·일상 행동은 자율 실행, 저신뢰·고위험만 승인 큐로 — 전부 묻는 시스템은 자동화가 아니다. [Permit.io]
- **SHOULD** 게이트는 조건부 발동을 기본으로 하되(불필요한 중단 최소화), 전제를 바꾸는 판정(예: 문서 유형)은 항상 확인한다. [본 프로젝트 설계]

## 8. 신뢰성 / 에러 핸들링

- **MUST** **우아한 강등(graceful degradation)**: 도구/API 실패를 에이전트에게 알리고 폴백으로 계속 진행 — 전체 그래프를 죽이지 않는다. 실패·누락은 최종 산출물에 명시한다. [Anthropic, 본 프로젝트]
- **MUST** 재시도 정책을 명시한다 (예: 1회 재시도 후 누락 명시하고 진행).
- **SHOULD** rainbow deployment: 구버전/신버전 간 트래픽 점진 이동으로 실행 중 에이전트 중단 방지. [Anthropic]

## 9. 관측성(Observability)

- **MUST** 전 에이전트의 결정 패턴을 추적한다: 누가, 몇 번째 스텝에서, 어떤 도구를, 왜 호출했는지 — 에이전트별 태깅된 trace. [Anthropic, LangChain]
- **SHOULD** 고수준 모니터링(대화 내용 없이 의사결정 패턴·상호작용 구조)으로 근본 원인을 진단한다. [Anthropic]
- **SHOULD** 토큰/비용 계측을 워커 단위로 수집한다 (15배 비용 구조에서 어느 워커가 예산을 소모하는지).

## 10. 평가(Evaluation)

- **MUST** 작게 시작한다: 실사용 패턴을 대표하는 **~20개 테스트 케이스**로 즉시 시작 (대규모 평가셋 대기 금지). [Anthropic]
- **MUST** **LLM-as-judge + 코드 기반 평가 병행**: 루브릭(정확성·인용 정확도·완전성·출처 품질·도구 효율) 기반 0.0~1.0 점수 + pass/fail. 주기적 인간 리뷰로 자동화가 놓치는 엣지 케이스(환각·출처 편향)를 잡는다. [Anthropic, Braintrust]
- **SHOULD** 상태형 에이전트는 **end-state 평가**: 중간 단계 전부 검증 대신 올바른 최종 상태 도달 여부를 판정, 복잡 워크플로우는 체크포인트 단위로 분해. [Anthropic]
- **SHOULD** 프로덕션 트래픽의 1~5%(비용 허용 시 10~20%)를 샘플링해 온라인 평가 — 드리프트 조기 경보. 동일 평가 정의를 로컬/CI/프로덕션에서 일관 실행. [Braintrust, LangChain]

## 11. 보안

- **MUST** **최소 권한**: 에이전트는 실제로 필요한 목표·도구·데이터만 받는다. 도구별 권한 스코프 명시. [OWASP]
- **MUST** **신뢰 경계 분리**: 비신뢰 콘텐츠(검색 결과, 스크래핑 문서, 사용자 입력)가 특권 지시를 덮어쓰지 못하게 분리 — 주입 성공이 광범위 데이터 접근·무제한 쓰기·비가역 행동으로 이어지지 않는 구조. [OWASP, NHI]
- **MUST** 파괴적 작업(삭제·설정 변경·외부 발신)은 명시적 인간 승인. [OWASP]
- **MUST** 자격증명은 코드/프롬프트/trace에 노출 금지 — 환경변수/.env(+gitignore)/시크릿 매니저로 관리. 에이전트 trace·리포트에 키가 새는 경로가 없는지 리뷰 항목에 포함.
- **SHOULD** 에이전트를 1급 신원(identity)으로 취급해 스코프된 권한 부여. 주입·메모리 오염·도구 남용의 기지(旣知) 실패에 대한 회귀 테스트 유지. [OWASP, Teleport]

## 12. 비용 통제

- **MUST** 모델 티어링을 설계에 반영한다: 리드(고성능) + 워커(경량) 조합이 비용 대비 성능 우위 (Opus 리드 + Sonnet 워커가 단일 Opus 대비 90.2% 우위 사례). [Anthropic]
- **SHOULD** effort/thinking 수준을 워커 역할별로 차등화한다 (판단자=결정적·LLM 미사용, 단순 워커=낮은 effort, 핵심 추론=높은 effort).
- **SHOULD** 프롬프트 캐싱·외부 메모리 조회로 재생성 비용을 줄인다.

---

## 13. 본 플랫폼 준수 현황 (2026-06-12 갱신 — 서브에이전트 감사로 자가진단 편향 정정)

> 직전 자가진단이 §11·§12를 ⚠️로, §4·§8을 ✅로 낙관 편향했음이 감사에서 드러나 정정함.
> 이후 우선순위(§11→§12→§8→§4/§3→§10)대로 리팩토링 완료.

| 스펙 항목 | 등급 | 상태 | 비고 |
|---|:--:|:---:|---|
| §2 supervisor=결정적 판단만 | MUST | ✅ | `supervisor.py` LLM 호출 0건(grep 확인) |
| §2 독립 워커 병렬 실행 | SHOULD | ✅ | `Send` fan-out (동기 배치 — 비동기는 미래 과제) |
| §3 위임 4요소 | MUST | ✅ | system+task+result_schema |
| §3 effort scaling 휴리스틱 | MUST | ✅ | **수정** — 워커 프롬프트에 "항목당 1~3회/유형 2~4회" 명시 |
| §4 워커 ReAct + 스텝 상한 + trace | MUST | ✅ | `react_agent.py` |
| §4 넓은→좁은 질의 전략 | SHOULD | ✅ | **수정** — kb_search 설명 + 워커 프롬프트에 명시 |
| §4 interleaved 갭 평가 | SHOULD | ✅ | **수정** — "갭 보고 좁혀라" 지시 + adaptive thinking |
| §5 도구 트리거 조건 설명 | MUST | ✅ | kb_search/submit_result |
| §6 reducer/게이트플래그/thread_id 분리 | MUST | ✅ | 리뷰 후 수정 완료 |
| §6 체크포인트 영속 백엔드 | SHOULD | ✅ | `checkpointer_scope`(async CM) — env `READMEEVAL_CHECKPOINT=sqlite`로 AsyncSqliteSaver, 스코프 종료 시 커넥션 정리 |
| §7 HITL interrupt 규칙 | MUST | ✅ | `hitl.py` 비래핑·순서고정·JSON-safe |
| §7 calibrated automation | SHOULD | ✅ | 게이트2 충돌 시에만 |
| §8 graceful degradation | MUST | ✅ | API 오류 폴백 + 누락 명시 |
| §8 재시도 정책(1회) | MUST | ✅ | **수정** — 지수 백오프 1회 재시도 후 폴백 |
| §9 에이전트별 trace | MUST | ✅ | `react_trace.md` |
| §9 워커 단위 토큰 계측 | SHOULD | ✅ | **수정** — `run_react` usage 누적 → `token_usage.json` 에이전트별 집계 |
| §10 ~20 케이스 + LLM-as-judge | MUST | ✅ | **수정** — `eval/`(cases.jsonl 20건 + run_eval + judge) |
| §11 최소 권한 | MUST | ✅ | 워커 도구 2개(읽기·제출), 파괴적 도구 없음 |
| §11 신뢰 경계(KB 주입 방어) | MUST | ✅ | **수정** — `<untrusted_reference>` 래핑 + system 보안 규칙 |
| §11 주입/오염 회귀 테스트 | SHOULD | ✅ | **수정** — `tests/test_security.py` (래핑·신뢰경계·키노출 3종) |
| §11 자격증명 비노출 | MUST | ✅ | .env/.gitignore, trace 키 노출 없음 |
| §12 모델 티어링 | MUST | ✅ | **수정** — 워커=Sonnet, doctype/advisor=Opus, 판단자=LLM 미사용 |
| §12 effort 역할별 차등 | SHOULD | ✅ | **수정** — 워커 medium, 리드 high |

**전 항목(MUST+SHOULD) 충족.** 남은 선택 강화 여지: §6 Postgres/Redis(현재 SQLite), §2 비동기 fan-out, §9 비용($) 환산.

---

## 출처

- [Anthropic — How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system) (핵심 소스: 위임·effort scaling·도구 설계·평가·신뢰성)
- [Multi-Agent Orchestration: 5 Patterns That Work in 2026 — DigitalApplied](https://www.digitalapplied.com/blog/multi-agent-orchestration-5-patterns-that-work)
- [Choosing the right orchestration pattern — Kore.ai](https://www.kore.ai/blog/choosing-the-right-orchestration-pattern-for-multi-agent-systems)
- [Multi Agent Architecture: Patterns & Production Reality — TrueFoundry](https://www.truefoundry.com/blog/multi-agent-architecture)
- [Multi-Agent Systems Explained — DecodeTheFuture](https://decodethefuture.org/en/multi-agent-systems-explained/)
- [Human-in-the-Loop for AI Agents — Permit.io](https://www.permit.io/blog/human-in-the-loop-for-ai-agents-best-practices-frameworks-use-cases-and-demo)
- [Human-in-the-loop — LangChain Docs](https://docs.langchain.com/oss/python/langchain/human-in-the-loop)
- [HITL Agents in LangGraph: Production-Ready Approach — GrowwStacks](https://growwstacks.com/blog/human-in-the-loop-ai-agents-langgraph)
- [Building a HITL Approval Gate — MachineLearningMastery](https://machinelearningmastery.com/building-a-human-in-the-loop-approval-gate-for-autonomous-agents/)
- [Agent Observability Guide 2026 — Braintrust](https://www.braintrust.dev/articles/agent-observability-complete-guide-2026)
- [Agent Observability — LangChain](https://www.langchain.com/resources/agent-observability)
- [LLM-As-Judge: 7 Best Practices — Monte Carlo](https://montecarlo.ai/blog-llm-as-judge/)
- [AI Agent Security Cheat Sheet — OWASP](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html)
- [OWASP Top 10 for Agentic Applications 2026 — Teleport](https://goteleport.com/blog/owasp-top-10-agentic-applications/)
