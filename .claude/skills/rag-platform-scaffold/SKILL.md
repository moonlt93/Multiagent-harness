---
name: rag-platform-scaffold
description: "supervisor 패턴 + ReAct + HITL interrupt를 갖춘 멀티 에이전트 README 평가 플랫폼의 실제 Python 코드를 LangGraph로 작성하는 가이드. supervisor/worker 노드, ReAct 루프, 벡터 RAG, 상태 스키마, HITL interrupt 구현. '플랫폼 코드', 'LangGraph', 'RAG 구현', '벡터DB', '코드 스캐폴드', 'supervisor 그래프' 작업 시 반드시 사용."
---

# RAG Platform Scaffold — 플랫폼 코드 구현 가이드

이 하네스의 멀티 에이전트 설계를 **실행 가능한 Python 플랫폼 코드**로 구현한다 (LangGraph). rag-platform-engineer 에이전트가 사용한다. 하네스의 노드 구성·게이트 위치·데이터 흐름과 코드가 1:1로 정합해야 한다.

## 정합 원칙

코드는 하네스의 추상 설계를 구현하는 것이지, 별개 시스템이 아니다. 다음이 일치해야 한다:

| 하네스 | 코드 |
|--------|------|
| supervisor 에이전트 (감독자/ReAct/HITL) | `supervisor_node` |
| knowledge-curator | `ingestion` 모듈 + `knowledge_node` |
| readme-evaluator | `evaluator_node` |
| improvement-advisor | `advisor_node` |
| HITL 게이트 1/2 | `interrupt()` 지점 2곳 |
| `_workspace/` 산출물 | 그래프 상태(state) 필드 |

## 프로젝트 구조

```
src/
├── graph/
│   ├── state.py        # 전역 상태 스키마
│   ├── supervisor.py   # supervisor 노드 (라우팅 + ReAct)
│   ├── nodes.py        # knowledge / evaluator / advisor 노드
│   ├── hitl.py         # interrupt 게이트 (유형 확정, 충돌 해결)
│   └── build.py        # 그래프 조립 + 컴파일(checkpointer)
├── rag/
│   ├── embed.py        # 임베딩
│   ├── store.py        # 벡터스토어 (build/load)
│   └── retrieve.py     # 카테고리·쿼리 검색 + 근거 인용 반환
├── ingestion/          # knowledge-base-builder와 공유 (scrape/to_pdf/chunk/index)
├── main.py             # 엔트리포인트: README 경로 입력 → 리포트 출력
pyproject.toml          # 의존성
```

## 상태 스키마 (graph/state.py)

```python
from typing import TypedDict, Literal, Optional

class ReadmeState(TypedDict):
    readme_text: str
    doc_type: Optional[dict]          # {primary_type, toss_category, evidence, confidence}
    doc_type_confirmed: bool          # 게이트 1 통과 여부
    evaluation: Optional[dict]        # 항목별 점수 + 근거
    improvements: Optional[dict]      # before/after 리라이트
    conflicts: list                   # 평가자-제안자 충돌 (게이트 2 트리거)
    human_decision: Optional[dict]    # HITL 응답
    react_trace: list                 # [{thought, action, observation}]
    final_report: Optional[str]
    next: Optional[str]               # supervisor가 정한 다음 노드
```

## supervisor 노드 (ReAct + 라우팅)

supervisor 노드는 매 호출에서 ReAct 한 스텝을 수행하고 다음 노드를 결정한다:

```python
def supervisor_node(state: ReadmeState) -> ReadmeState:
    # Thought: 현재 상태에서 부족한 정보 판단
    # Action 결정: 다음에 어떤 worker를 호출/종합/사람에게 질문
    #   - doc_type 없음          → next = "knowledge"/"evaluator"
    #   - doc_type 있고 미확정    → next = "hitl_doctype"  (게이트 1)
    #   - evaluation·improvements 있고 conflicts 있음 → next = "hitl_conflict" (게이트 2)
    #   - 모두 수집 + 충돌 해소   → next = "synthesize"
    # Observation: 직전 노드 산출물 요약을 react_trace에 append
    ...
    return {**state, "next": decision, "react_trace": [...]}
```

라우팅은 LangGraph `add_conditional_edges`로 `state["next"]`에 따라 분기한다. 감독자 패턴 — supervisor가 상태를 보고 동적으로 다음 워커를 고른다.

## worker 노드

- `knowledge_node`: KB가 없으면 `ingestion`으로 구축, retriever 준비. (하네스의 knowledge-curator)
- `evaluator_node`: `rag/retrieve`로 항목별 근거 검색 → 문서 유형 분류 + 루브릭 채점. (readme-evaluation 스킬 로직)
- `advisor_node`: 약점별 before/after 생성, 평가자와 충돌 시 `state["conflicts"]`에 적재. (improvement-suggestion 스킬 로직)

각 노드는 LLM 호출 시 Claude를 사용한다. **모델 ID·파라미터·도구 정의 형식은 추측하지 말고 `claude-api` 스킬을 참조해 확정한다.**

## HITL interrupt (graph/hitl.py)

LangGraph `interrupt()` + checkpointer로 사람 입력을 받고 재개한다:

```python
from langgraph.types import interrupt

def hitl_doctype(state: ReadmeState) -> ReadmeState:
    # 게이트 1: 문서 유형 판정 후
    decision = interrupt({
        "gate": "doctype",
        "proposed": state["doc_type"],
        "question": "판정된 문서 유형이 맞습니까? 틀리면 정정하세요.",
    })
    return {**state, "doc_type": decision.get("doc_type", state["doc_type"]),
            "doc_type_confirmed": True}

def hitl_conflict(state: ReadmeState) -> ReadmeState:
    # 게이트 2: 평가자-제안자 충돌 시
    decision = interrupt({
        "gate": "conflict",
        "conflicts": state["conflicts"],
        "question": "평가자와 제안자가 충돌합니다. 어느 쪽을 채택할까요?",
    })
    return {**state, "human_decision": decision, "conflicts": []}
```

컴파일 시 `checkpointer`(예: `MemorySaver`/`SqliteSaver`)를 붙여야 interrupt 후 재개가 가능하다. 게이트는 조건부로만 진입한다(유형 명확·충돌 없음 → 건너뜀).

## RAG 파이프라인 (rag/)

- `embed.py`: 청크 텍스트 → 임베딩. 임베딩 모델은 `claude-api` 스킬 또는 사용 가능한 임베딩 제공자에서 확정.
- `store.py`: 벡터스토어 build/load. 로컬 우선(예: FAISS/Chroma)으로 외부 의존 최소화.
- `retrieve.py`: `principle_category` 필터 + 의미 검색. 반환에 출처 메타데이터(URL#섹션)를 포함해 평가가 근거 인용 가능하게 한다.

청크 스키마·카테고리 통제 어휘는 `knowledge-base-builder` 스킬과 동일해야 한다.

## 그래프 조립 (graph/build.py)

```
START → supervisor → (조건부) → knowledge / evaluator / advisor / hitl_doctype / hitl_conflict / synthesize → supervisor ...
synthesize → END
```

supervisor를 허브로 두고 각 노드가 끝나면 supervisor로 돌아와 다음을 결정하는 별 구조(감독자 패턴). 무한 루프 방지를 위해 ReAct 스텝 상한(예: 12)을 둔다.

## 구현 원칙

- **실행 가능 코드**: 의사코드 금지. import·실행 가능하게 작성하고 모듈마다 스모크 테스트.
- **점진적 작성**: state → rag → nodes → supervisor → hitl → build 순으로, 각 단계 임포트 확인 후 다음.
- **로컬 우선 의존성**: 외부 API는 LLM/임베딩에만 한정, 벡터스토어·파서는 로컬 라이브러리 우선.
- **하네스 대응 docstring**: 각 노드 docstring에 대응하는 하네스 에이전트를 명시.

## 완료 기준

- [ ] `src/graph`·`src/rag`·`src/ingestion` 모듈이 임포트됨
- [ ] supervisor 노드가 상태 기반 라우팅 + ReAct trace 기록
- [ ] 두 HITL interrupt가 조건부로 동작 (checkpointer 연결)
- [ ] retriever가 근거 메타데이터 포함 반환
- [ ] `main.py`로 README 입력 → 리포트 산출 (스모크)
- [ ] 모델 ID/파라미터를 `claude-api` 스킬로 확정 (추측 금지)
