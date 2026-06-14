# CLAUDE.md

## 하네스: README 평가 멀티 에이전트 플랫폼

**목표:** 사용자의 `readMe.md`를 토스 테크니컬 라이팅 원칙(technical-writing.dev)으로 평가·개선하고, supervisor 패턴 + ReAct + HITL을 갖춘 실제 RAG 플랫폼 코드를 생성한다.

**트리거:** README 평가/문서 평가/리드미 개선/KB 구축/플랫폼 코드 생성 관련 요청 시 `readme-platform-orchestrator` 스킬을 사용하라. 후속 작업(재평가, 부분 수정, KB 갱신, 이전 결과 개선)도 동일 스킬. 단순 질문은 직접 응답 가능.

**아키텍처:** 감독자(supervisor) 패턴 + 에이전트 팀. supervisor는 **결과 상태에 따른 판단·분배만** 하고, 단계적 추론(ReAct)은 각 워커(knowledge-curator, rag-platform-engineer, readme-evaluator, improvement-advisor)가 자기 도메인에서 수행. 독립 도메인은 병렬 실행. HITL 게이트 2곳 — ① 문서 유형 판정 후, ② 평가자-제안자 충돌 시 (게이트별 통과 플래그 분리 필수).

**변경 이력:**
| 날짜 | 변경 내용 | 대상 | 사유 |
|------|----------|------|------|
| 2026-06-11 | 초기 구성 (에이전트 5 + 스킬 5) | 전체 | - |
| 2026-06-11 | 플랫폼 코드 생성 (LangGraph supervisor/ReAct/HITL/RAG) | src/ | "하네스 + 코드 생성 병행" 요구 |
| 2026-06-11 | 아키텍처 재구성: ReAct를 도메인 에이전트 내부로 이동, supervisor는 상태 판단만, Send 병렬 fan-out | src/graph/ | "도메인별 병렬 에이전트가 자체 ReAct, supervisor는 판단만" 피드백 |
| 2026-06-12 | 게이트 2 미발동 버그 수정(conflict_resolved 분리) + StopIteration 가드 + thread_id 유니크화 + 빈 입력 가드 + 청킹 오버랩 수정 + 02/03 산출물 저장 | src/ | 서브에이전트 코드 리뷰 (CRITICAL 1, HIGH 2, MEDIUM 4) |
| 2026-06-12 | 하네스 문서 동기화: supervisor=상태 판단만, 도메인 분할·병렬 fan-out 반영 | agents/supervisor.md, agents/readme-evaluator.md, skills/readme-platform-orchestrator | 리뷰 지적 — 재구성 미반영(정합 붕괴) |
| 2026-06-12 | 멀티 에이전트 플랫폼 모범 사례 스펙 정의 (웹 리서치 기반, MUST/SHOULD/MAY + 준수 매트릭스) | docs/multi-agent-platform-spec.md | 플랫폼 표준화 요구 |
| 2026-06-12 | 스펙 기반 리팩토링: §11 KB 주입 방어(untrusted 래핑) + §12 모델 티어링(워커=Sonnet) + §8 재시도 + §3·§4 프롬프트 + §10 eval 하네스(20케이스+judge) | src/, eval/ | 스펙 감사 — MUST 위반 정정 |
| 2026-06-12 | 잔여 SHOULD 처리: §6 영속 체크포인터 + §9 워커 토큰 계측(token_usage.json) + §11 보안 회귀 테스트(tests/) | src/graph/checkpointer.py, react_agent.py, main.py, tests/ | 스펙 SHOULD 완결 — 전 항목 충족 |
| 2026-06-12 | LangGraph 코어 리뷰 반영: 체크포인터 close 누수→async checkpointer_scope + 임베딩 fan-out 전 예열 + 워커 async 전환(AsyncAnthropic) + main/eval astream 스트리밍 | src/graph/, src/main.py, eval/ | Fan-out/Supervisor 동시성 리뷰 — 버그2 + 고부하 async |
| 2026-06-12 | 클린 아키텍처 전면 재배치(C안): domain/application/infrastructure/presentation 4계층 + graph를 state/routing/prompts/nodes/build로 분리 + FastAPI(SSE/HITL/전역핸들러) 신설 + 비관심사 보안 가드(guards.py: 입력검증·시크릿 스크러버, API 인증 Depends — LLM 에이전트 아닌 결정적 코드) + retrieve 이벤트루프 블로킹 픽스(to_thread) | src/ 전체, pyproject | FastAPI/클린아키텍처 리뷰 — 계층 분리·DI·예외 규격화 |
| 2026-06-12 | RAG 정합성 + Run 영속화: ① 임베딩 백엔드 메타(embed_backend/kb_version) 기록·불일치 시 벡터 재인덱스 ② degraded 신호(해시 폴백·검색 0건·카테고리 폴백)→state.warnings→리포트 노출 ③ Run/RunRepository/EventStore(SQLite) — tool_called 이벤트에 retrieval 페이로드(query/chunk_ids/scores), run 메타에 kb_version ④ ModelPolicy(lead/worker/judge/embed 롤 + env 오버라이드) | src/, tests/test_rag_platform.py | docs/reviewer 플랫폼 리뷰 — RAG 좌석 우선순위 ①~④ 반영 |
| 2026-06-15 | 워커 출력 계약 가드 + HITL 입력 검증: ① react_runtime `_schema_violations`(최상위 required + 배열-객체 원소 형태 검증 → 위반 시 결과 거부·노드 폴백) ② advisor 오염 데이터 방어(isinstance·.get 이중 안전망) ③ HITL doctype 게이트를 토스 4유형 한글 enum(학습/문제해결/참조/설명→영문 매핑)으로 강제 — 빈 입력=승인, 오입력=재시도(1회), 재실패=제안 유지 진행 ④ 회귀 테스트 2건 | src/infrastructure/llm/react_runtime.py, src/graph/nodes/advisor.py, src/presentation/cli.py, tests/test_rag_platform.py | CLI 실사용 크래시(advisor str-items AttributeError) + HITL 자유입력 검증 부재 |
