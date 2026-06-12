---
name: readme-platform-orchestrator
description: "README 평가 멀티 에이전트 플랫폼을 조율하는 오케스트레이터. supervisor(감독자) 패턴 + ReAct + 에이전트 팀으로 readMe.md를 평가하고, 토스 테크니컬 라이팅 KB를 구축하며, 실제 RAG 플랫폼 코드를 생성한다. 'README 평가해줘', '문서 평가', 'readme 분석', 'KB 구축', '플랫폼 코드 생성', '리드미 개선' 요청 시 사용. 후속 작업: 평가 다시/재실행, 부분 수정, 업데이트, 보완, 이전 결과 개선, 특정 항목만 재평가, KB 갱신 요청 시에도 반드시 이 스킬을 사용."
---

# README Platform Orchestrator — 감독자 에이전트 팀 조율

`readMe.md`를 토스 테크니컬 라이팅 원칙으로 평가하는 멀티 에이전트 플랫폼을 조율한다. supervisor(감독자) 패턴 + ReAct 의사결정 + 에이전트 팀으로 구성하며, HITL 게이트 2곳을 적용하고, "하네스 + 코드 생성 병행"으로 실제 RAG 플랫폼 코드도 산출한다.

## 실행 모드: 에이전트 팀 (감독자 패턴)

- **리더 = supervisor** (이 오케스트레이터를 실행하는 메인 에이전트가 supervisor 역할을 수행). **결과 상태에 따른 판단·분배·HITL 게이트만 담당** — 단계적 추론(ReAct)은 각 워커가 자기 도메인에서 수행한다.
- **팀원(워커) 4명**: knowledge-curator, rag-platform-engineer, readme-evaluator, improvement-advisor.
- **병렬 원칙**: 독립적인 평가 도메인(구조/문장/내용)은 동시에 진행한다. 순차 의존은 유형 확정(게이트 1)→평가→개선 제안뿐이다.

## 코드 플랫폼(src/)과의 대응

이 하네스 설계를 LangGraph로 구현한 `src/`는 다음과 같이 대응한다 (1:1 정합 유지 필수):

| 하네스 | src/ 코드 | 비고 |
|---|---|---|
| supervisor (상태 판단만) | `graph/routing.py` — 결정적 `_judge`+`route`, LLM 호출 없음 | |
| readme-evaluator | **도메인 4노드로 분할**: `doctype_agent`(순차) + `structure/language/content_agent`(병렬 `Send` fan-out) | 각자 `infrastructure/llm/react_runtime.py`의 ReAct 루프(kb_search 반복)로 추론 |
| improvement-advisor | `advisor_agent` (ReAct) | 충돌 시 게이트 2 트리거 |
| knowledge-curator | `graph/nodes/knowledge.py` + `infrastructure/ingestion/` | |
| HITL 게이트 1/2 | `graph/nodes/gates.py` `interrupt()` 2곳 — 통과 플래그는 게이트별 분리(`doc_type_confirmed`/`conflict_resolved`) | 공용 필드 판정 금지 |
| 중간 산출물 | `02_doctype.json`/`02_evaluation.json`/`03_improvements.json`/`hitl_decisions.json` (main.py가 저장) | 하네스 모드는 .md, 코드 모드는 .json |

## 에이전트 구성

| 팀원 | 에이전트 타입 | 역할 | 스킬 | 출력 |
|------|-------------|------|------|------|
| knowledge-curator | knowledge-curator | KB 구축(스크래핑·PDF·청킹) | knowledge-base-builder | `_workspace/kb/` |
| rag-platform-engineer | rag-platform-engineer | 플랫폼 코드 생성(LangGraph supervisor/ReAct/HITL/RAG) | rag-platform-scaffold | `src/` |
| readme-evaluator | readme-evaluator | 문서 유형 분류 + 루브릭 채점(RAG) | readme-evaluation | `_workspace/02_evaluation.md`, `02_doctype.json` |
| improvement-advisor | improvement-advisor | before/after 개선 예시 | improvement-suggestion | `_workspace/03_improvements.md`, `03_conflicts.json` |
| (리더) supervisor | supervisor | ReAct 조율·종합·HITL | (이 스킬) | `_workspace/react_trace.md`, `final_report.md` |

> 모든 Agent/TeamCreate 호출에 `model: "opus"`를 명시한다.

## 워크플로우

### Phase 0: 컨텍스트 확인 (후속 작업 지원)

1. `_workspace/` 존재 여부 확인.
2. 실행 모드 결정:
   - **미존재** → 초기 실행. Phase 1로.
   - **존재 + 부분 수정 요청** ("개선안만 다시", "이 항목만 재평가") → 부분 재실행. 해당 워커만 재지시, 나머지 산출물 보존.
   - **존재 + 새 README 제공** → 새 실행. 기존 `_workspace/`를 `_workspace_{YYYYMMDD_HHMMSS}/`로 이관 후 Phase 1.
3. KB 재사용 판단: `_workspace/kb/index.json`이 있으면 재수집하지 않고 재사용 (사용자가 "KB 갱신" 명시 시에만 재구축).

### Phase 1: 준비

1. 사용자 입력에서 평가 대상 `readMe.md` 경로 확인. 없으면 사용자에게 요청.
2. `_workspace/` 및 `_workspace/00_input/` 생성, README 사본 저장.
3. 평가 목적 파악 (단순 평가 / 플랫폼 코드까지 / KB 갱신 포함).

### Phase 2: 팀 구성

1. 팀 생성:
   ```
   TeamCreate(
     team_name: "readme-eval-team",
     members: [
       { name: "knowledge-curator",     agent_type: "knowledge-curator",     model: "opus", prompt: "knowledge-base-builder 스킬로 technical-writing.dev KB를 구축/재사용. 청크 스키마·출처 메타데이터 보존." },
       { name: "rag-platform-engineer", agent_type: "rag-platform-engineer", model: "opus", prompt: "rag-platform-scaffold 스킬로 LangGraph supervisor/ReAct/HITL/RAG 코드 작성. 하네스 설계와 1:1 정합. claude-api 스킬로 모델 확정." },
       { name: "readme-evaluator",      agent_type: "readme-evaluator",      model: "opus", prompt: "readme-evaluation 스킬로 문서 유형 분류 후 게이트 1 대기, 확정 유형으로 루브릭 채점. 근거 인용 필수." },
       { name: "improvement-advisor",   agent_type: "improvement-advisor",   model: "opus", prompt: "improvement-suggestion 스킬로 약점별 before/after 작성. 평가자와 충돌 시 conflicts.json으로 게이트 2 보고." }
     ]
   )
   ```
2. 작업 등록 (의존성 명시):
   ```
   TaskCreate(tasks: [
     { title: "KB 구축",        assignee: "knowledge-curator" },
     { title: "플랫폼 코드 생성", assignee: "rag-platform-engineer" },
     { title: "문서 유형 분류",   assignee: "readme-evaluator",    depends_on: ["KB 구축"] },
     { title: "README 채점",     assignee: "readme-evaluator",    depends_on: ["문서 유형 분류"] },
     { title: "개선 제안",       assignee: "improvement-advisor", depends_on: ["README 채점"] }
   ])
   ```

### Phase 3: KB 구축 + 코드 생성 (병렬)

**실행 모드:** 에이전트 팀 (자체 조율)

- knowledge-curator가 KB를 구축한다 (또는 기존 KB 재사용 보고). 완료 시 인덱스 경로를 readme-evaluator·improvement-advisor에 SendMessage로 공유.
- rag-platform-engineer가 플랫폼 코드를 작성한다 (KB 구축과 병렬 가능, 청크 스키마만 knowledge-curator와 정합). 단순 평가만 요청된 경우 이 작업은 건너뛸 수 있음 — Phase 1에서 판단.
- 리더(supervisor)는 ReAct로 진행을 모니터링하며 `react_trace.md`에 기록.

### Phase 4: 문서 유형 분류 → HITL 게이트 1

**실행 모드:** 에이전트 팀

1. readme-evaluator가 README의 문서 유형을 분류하여 `02_doctype.json` 생성 → supervisor에 보고.
2. **🔶 HITL 게이트 1 (문서 유형 판정 후):** supervisor가 AskUserQuestion으로 판정 유형 + 근거를 사람에게 제시하고 확인·정정받는다.
   - 사람이 승인 → 그 유형으로 진행.
   - 사람이 정정 → 정정된 유형을 readme-evaluator에 SendMessage로 전달, 재분류 없이 그 유형으로 채점 지시.
   - confidence가 낮아 후보가 2개면 사람이 선택.
3. 이 게이트는 항상 발동한다 (유형은 평가의 전제).

### Phase 5: 채점 + 개선 제안 → HITL 게이트 2

**실행 모드:** 에이전트 팀

1. readme-evaluator가 확정 유형으로 루브릭 채점 → `02_evaluation.md` (근거 인용 포함).
2. improvement-advisor가 약점별 before/after 작성 → `03_improvements.md`.
3. **🔶 HITL 게이트 2 (평가 충돌 시, 조건부):** improvement-advisor가 `03_conflicts.json`을 보고하면 supervisor가 두 입장·근거를 정리하여 AskUserQuestion으로 채택 결정을 요청.
   - 충돌 없음 → 게이트 건너뜀.
   - 충돌 있음 → 사람의 결정에 따라 평가/개선안 조정.

### Phase 6: 종합 (ReAct)

1. supervisor가 `02_evaluation.md` + `03_improvements.md` + HITL 결정들을 Read.
2. 유형별 가중치를 적용해 종합 점수 산출.
3. `final_report.md` 생성: 종합 점수 + 항목별 평가(근거 인용) + 우선순위별 개선 예시 + HITL 결정 기록 + ReAct 추론 요약.
4. 사용자 지정 경로(또는 README와 같은 위치)에 최종 리포트 출력.

### Phase 7: 정리

1. 팀원 종료 요청 (SendMessage), 팀 정리 (TeamDelete).
2. `_workspace/` 보존 (감사 추적용).
3. 사용자에게 결과 요약 + 피드백 요청 (하네스 진화).

## 데이터 흐름

```
[리더=supervisor] ──TeamCreate──┐
   │                            ├→ knowledge-curator → _workspace/kb/ ─────┐
   │ (ReAct 루프)               ├→ rag-platform-engineer → src/            │
   │                            │                                          ↓ (KB)
   │   게이트1 ←── 02_doctype.json ←── readme-evaluator ──채점──→ 02_evaluation.md
   │   (AskUser)                                                           │
   │                                                                       ↓
   │   게이트2 ←── 03_conflicts.json ←── improvement-advisor ──→ 03_improvements.md
   │   (조건부)                                                            │
   └──────────────── Read + 가중 종합 ─────────────────────────────────────┘
                              ↓
                      final_report.md
```

## 데이터 전달 프로토콜

- **태스크 기반**(TaskCreate/Update): 작업 분배·의존성·진행 추적.
- **메시지 기반**(SendMessage): KB 인덱스 경로 공유, 게이트 결과 전달, 워커 재지시.
- **파일 기반**(`_workspace/`): 모든 중간 산출물. 파일명 컨벤션 `{phase}_{artifact}`.
- 최종 산출물만 사용자 경로에 출력, `_workspace/`는 보존.

## 에러 핸들링

| 상황 | 전략 |
|------|------|
| 워커 1명 실패/중지 | 리더 감지 → SendMessage 상태 확인 → 1회 재시작. 재실패 시 해당 영역 "미수집" 명시하고 진행 |
| KB 검색 0건 | knowledge-curator 재색인 1회. 그래도 없으면 일반 라이팅 원칙으로 폴백, 리포트에 "KB 근거 없음" 명시 |
| 문서 유형 모호 | 게이트 1에서 후보 2개 제시, 사람이 선택 |
| HITL 응답 없음 | 게이트 1: 평가자 판정 유지. 게이트 2: 평가자 입장 채택. 리포트에 "사람 확인 미완료" 표시 |
| 평가자-제안자 충돌 | 자동 채택 금지 → 게이트 2로 사람 결정. 미응답 시 출처 병기하여 양쪽 보존 |
| ReAct 무한 루프 | 스텝 상한(12) 도달 시 현재까지 결과로 종합 |

## 테스트 시나리오

### 정상 흐름
1. 사용자가 `readMe.md` 경로 제공 ("이 리드미 평가해줘").
2. Phase 0: `_workspace/` 없음 → 초기 실행.
3. Phase 2: 팀 4명 + 작업 5개 구성.
4. Phase 3: KB 구축(technical-writing.dev) + (요청 시)코드 생성.
5. Phase 4: 유형 "라이브러리" 판정 → 게이트 1, 사람 승인.
6. Phase 5: 채점 + 개선안. 충돌 없음 → 게이트 2 건너뜀.
7. Phase 6: 가중 종합 → `final_report.md` 생성.
8. 예상 결과: 근거 인용된 점수 + before/after 개선 예시 리포트.

### 에러 흐름
1. Phase 5에서 improvement-advisor가 "설치 섹션" 충돌을 `03_conflicts.json`으로 보고.
2. 게이트 2 발동 → supervisor가 평가자/제안자 입장을 AskUserQuestion으로 제시.
3. 사람이 "제안자 채택" 선택.
4. readme-evaluator의 해당 항목 점수를 supervisor가 조정, 개선안 유지.
5. 종합 시 리포트에 "게이트 2: 설치 섹션 — 제안자 채택" 결정 기록.

## 후속 작업 (재호출) 처리

- "개선안만 다시" → improvement-advisor만 재지시, 평가 결과 재사용.
- "이 항목만 재평가" → readme-evaluator에 해당 항목만 재채점 지시.
- "KB 갱신" → knowledge-curator만 재수집.
- "다른 리드미" → 기존 `_workspace/` 이관 후 새 실행.
Phase 0에서 이를 판별하여 필요한 워커만 재가동한다.
