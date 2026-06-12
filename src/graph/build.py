"""그래프 조립 + 컴파일 — 유일하게 전체를 아는 조립 루트.

구조: supervisor(상태 판단 허브, routing.py) + 노드(행동, nodes/) + 정책(prompts.py).

START → knowledge → supervisor ──route──┬→ doctype_agent ──┐
                        ▲               ├→ hitl_doctype ───┤
                        │               ├→ Send 병렬 ───────┤  structure/language/content
                        │               ├→ advisor_agent ──┤  (동시 실행, reducer로 병합)
                        │               ├→ hitl_conflict ──┤
                        └───────────────┴→ synthesize → END
"""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from .nodes import (
    advisor_agent,
    content_agent,
    doctype_agent,
    hitl_conflict_node,
    hitl_doctype_node,
    knowledge_node,
    language_agent,
    structure_agent,
    synthesize_node,
)
from .routing import route, supervisor_node
from .state import ReadmeState

_NODES = {
    "doctype_agent": doctype_agent,
    "structure_agent": structure_agent,
    "language_agent": language_agent,
    "content_agent": content_agent,
    "advisor_agent": advisor_agent,
    "hitl_doctype": hitl_doctype_node,
    "hitl_conflict": hitl_conflict_node,
    "synthesize": synthesize_node,
}


def build_graph(checkpointer=None):
    """컴파일된 앱 반환. checkpointer 미지정 시 MemorySaver(인메모리).

    영속 체크포인터는 호출측이 `checkpointer_scope()`(async CM)로 수명을 관리해
    `build_graph(checkpointer=saver)`로 주입한다 — 커넥션 누수 방지.
    """
    g = StateGraph(ReadmeState)
    g.add_node("knowledge", knowledge_node)
    g.add_node("supervisor", supervisor_node)
    for name, fn in _NODES.items():
        g.add_node(name, fn)

    g.add_edge(START, "knowledge")
    g.add_edge("knowledge", "supervisor")

    # supervisor → 노드명 또는 Send 리스트(병렬 fan-out)
    g.add_conditional_edges("supervisor", route)

    # 모든 워커/게이트는 supervisor로 복귀 — 병렬 fan-out된 도메인 에이전트들은
    # 같은 superstep에 끝나면 supervisor가 1회만 실행되며 병합 상태를 본다.
    for name in _NODES:
        if name != "synthesize":
            g.add_edge(name, "supervisor")
    g.add_edge("synthesize", END)

    return g.compile(checkpointer=checkpointer or MemorySaver())
