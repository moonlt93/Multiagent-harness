"""RAG 정합성 + Run 영속화 회귀 테스트 (reviewer 문서 반영분 ①~④).

API 호출 없이 순수 로직만 검증한다. 실행:
  python -m pytest tests/test_rag_platform.py -q   (pytest 있으면)
  python tests/test_rag_platform.py                (없어도 단독 실행)

검증 대상:
  ① 임베딩 백엔드 메타 기록 + 불일치 시 재인덱스 (코사인 무의미 버그 가드)
  ② degraded 신호(해시 폴백·검색 0건·카테고리 폴백) → warnings → 리포트
  ③ Run/RunEvent SQLite 영속 + tool_called(retrieval 페이로드)·kb_version 계약
  ④ 역할→모델 정책 (embed 롤 포함, 환경변수 오버라이드)
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _fake_chunks() -> list[dict]:
    return [
        {"id": "c1", "text": "제목은 내용을 요약해야 한다", "source_url": "tw.dev/a",
         "section": "headings", "principle_category": "headings"},
        {"id": "c2", "text": "문장은 간결하게 쓴다", "source_url": "tw.dev/b",
         "section": "conciseness", "principle_category": "conciseness"},
    ]


# --- ④ 모델 정책 ---

def test_model_policy_roles_and_env_override():
    from src.infrastructure.llm.model_policy import model_for

    assert model_for("worker") == "claude-sonnet-4-6"
    assert model_for("embed").startswith("sentence-transformers/")
    os.environ["READMEEVAL_MODEL_WORKER"] = "claude-test-override"
    try:
        assert model_for("worker") == "claude-test-override"
    finally:
        del os.environ["READMEEVAL_MODEL_WORKER"]
    try:
        model_for("nope")
        raise AssertionError("알 수 없는 롤이 통과됨")
    except KeyError:
        pass


# --- ① 인덱스-임베딩 백엔드 정합성 ---

def test_index_records_embed_backend():
    from src.infrastructure.ingestion.index import build_index
    from src.infrastructure.rag.embed import backend_id
    from src.infrastructure.rag.store import VectorStore

    with tempfile.TemporaryDirectory() as td:
        kb = Path(td) / "kb"
        index = build_index(_fake_chunks(), kb)
        assert index["embed_backend"] == backend_id()
        assert len(index["kb_version"]) == 12
        on_disk = json.loads((kb / "index.json").read_text(encoding="utf-8"))
        assert on_disk["embed_backend"] == backend_id()
        assert VectorStore(kb / "vectors").stored_backend() == backend_id()


def test_backend_mismatch_triggers_reindex():
    """해시 폴백으로 빌드된(또는 백엔드가 바뀐) 인덱스를 만나면 벡터만 재빌드."""
    from src.graph.nodes.knowledge import knowledge_node
    from src.infrastructure.ingestion.index import build_index
    from src.infrastructure.rag.embed import backend_id
    from src.infrastructure.rag.store import VectorStore

    with tempfile.TemporaryDirectory() as td:
        kb = Path(td) / "kb"
        build_index(_fake_chunks(), kb)
        # 다른 백엔드로 빌드된 것처럼 메타 조작 (오프라인 해시 폴백 시나리오)
        meta = kb / "vectors" / "meta.json"
        meta.write_text(json.dumps({"embed_backend": "hash-fallback-v1-OLD", "count": 2}),
                        encoding="utf-8")

        out = knowledge_node({"kb_dir": str(kb)})

        assert any("재인덱스" in w for w in out["warnings"]), out["warnings"]
        assert VectorStore(kb / "vectors").stored_backend() == backend_id()  # 복원됨
        assert out["kb_version"]  # run 메타로 올라갈 버전 존재


def test_category_fallback_is_marked():
    """카테고리 매칭 0건 → 전체 폴백이 침묵하지 않고 결과에 표식된다."""
    from src.infrastructure.rag.store import VectorStore

    with tempfile.TemporaryDirectory() as td:
        store = VectorStore(Path(td) / "v")
        store.build(_fake_chunks())
        hits = store.search("제목", category="overview")  # 존재하지 않는 카테고리
        assert hits and all(h.get("category_fallback") == "overview" for h in hits)
        hits2 = store.search("제목", category="headings")  # 정상 매칭
        assert hits2 and not any(h.get("category_fallback") for h in hits2)


# --- ② + ③ 계약: kb_search trace의 retrieval 페이로드 & 0건 warning ---

def _run_react_once(retriever) -> list[dict]:
    import src.infrastructure.llm.react_runtime as ra

    class Blk:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class Resp:
        stop_reason = None
        usage = Blk(input_tokens=1, output_tokens=1)

        def __init__(self, content):
            self.content = content

    seq = iter([
        Resp([Blk(type="tool_use", name="kb_search", id="t1",
                  input={"query": "제목 원칙", "category": "headings"})]),
        Resp([Blk(type="tool_use", name="submit_result", id="t2", input={"items": []})]),
    ])

    class FakeMessages:
        async def create(self, **kw):
            return next(seq)

    class FakeClient:
        messages = FakeMessages()

    class FakeAnthropic:
        APIError = Exception

        def __init__(self, client):
            self._client = client

        def AsyncAnthropic(self):
            return self._client

    ra.anthropic = FakeAnthropic(FakeClient())
    ra.llm.available = lambda: True
    _, trace = asyncio.run(ra.run_react(
        agent="t-agent", system="채점하라", task="README", retriever=retriever,
        result_schema={"type": "object"},
    ))
    return trace


def test_kb_search_trace_carries_retrieval_payload():
    class HitRetriever:
        @staticmethod
        def cite(c):
            return f"[출처: {c['source_url']}#{c['section']}]"

        def retrieve(self, *a, **k):
            return [{"id": "c1", "score": 0.91, "text": "제목은 내용을 요약",
                     "source_url": "tw.dev/a", "section": "headings"}]

    trace = _run_react_once(HitRetriever())
    kb = [t for t in trace if t.get("tool") == "kb_search"]
    assert kb and kb[0]["chunk_ids"] == ["c1"] and kb[0]["scores"] == [0.91]
    assert kb[0]["query"] == "제목 원칙" and kb[0]["category"] == "headings"
    assert not [t for t in trace if t.get("action") == "warning"]


def test_kb_search_zero_hit_emits_warning():
    class EmptyRetriever:
        @staticmethod
        def cite(c):
            return ""

        def retrieve(self, *a, **k):
            return []

    trace = _run_react_once(EmptyRetriever())
    warns = [t["observation"] for t in trace if t.get("action") == "warning"]
    assert warns and "0건" in warns[0], warns


def test_synthesize_renders_warnings_and_kb_version():
    from src.graph.nodes.synthesize import synthesize_node

    report = synthesize_node({
        "doc_type": {"primary_type": "library", "toss_category": ["reference"]},
        "domain_evals": [], "improvements": {"items": []},
        "warnings": ["w1: 검색 0건", "w1: 검색 0건", "w2: 해시 폴백"],
        "kb_version": "abc123def456",
    })["final_report"]
    assert "품질 경고" in report
    assert report.count("w1: 검색 0건") == 1  # 중복 제거
    assert "KB 버전: abc123def456" in report


# --- ③ Run/EventStore 영속화 ---

def test_run_repository_persists_across_instances():
    from src.domain.run_models import Run
    from src.infrastructure.persistence.run_repository import EventStore, RunRepository

    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "runs.sqlite"
        repo, events = RunRepository(db), EventStore(db)
        repo.create(Run(run_id="r1", workspace=str(td)))
        repo.update("r1", status="running", mark_started=True)
        events.append("r1", "run_started")
        events.append("r1", "tool_called", {"tool": "kb_search", "chunk_ids": ["c1"]})
        repo.update("r1", status="completed", mark_completed=True, kb_version="kbv1")

        # 재시작 시뮬레이션 — 새 인스턴스로 다시 연다
        repo2, events2 = RunRepository(db), EventStore(db)
        run = repo2.get("r1")
        assert run and run.status == "completed" and run.kb_version == "kbv1"
        assert run.started_at and run.completed_at
        evs = events2.for_run("r1")
        assert [e.seq for e in evs] == [1, 2]
        assert evs[1].payload["chunk_ids"] == ["c1"]
        assert [e.seq for e in events2.for_run("r1", after_seq=1)] == [2]  # SSE 재생 대비


def test_service_records_run_lifecycle_and_tool_events():
    """서비스 통합: start→stream→완료가 Run 상태 전이 + 이벤트로 영속되는가."""
    from src.application.evaluation_service import Completed, EvaluationService

    final_values = {
        "final_report": "# 리포트", "kb_version": "kbv-test-1",
        "domain_evals": [], "react_trace": [], "improvements": {"items": []},
    }

    class FakeGraph:
        async def astream(self, inp, config, stream_mode):
            yield {"knowledge": {"warnings": [], "kb_version": "kbv-test-1"}}
            yield {"structure_agent": {"react_trace": [
                {"tool": "kb_search", "agent": "structure-agent",
                 "query": "개요", "category": None,
                 "chunk_ids": ["c9"], "scores": [0.7]},
            ]}}
            yield {"synthesize": {"final_report": "# 리포트"}}

        async def aget_state(self, config):
            class Snap:
                values = final_values
                tasks = ()
            return Snap()

    async def _go(root: Path):
        service = EvaluationService(FakeGraph(), root)
        tid = service.start("# 테스트 README\n\n설명이 충분히 길다.")
        assert service.run_info(tid).status == "pending"
        got = [e async for e in service.stream(tid)]
        assert isinstance(got[-1], Completed)
        return service, tid

    with tempfile.TemporaryDirectory() as td:
        service, tid = asyncio.run(_go(Path(td)))
        run = service.run_info(tid)
        assert run.status == "completed" and run.kb_version == "kbv-test-1"
        types = [e.type for e in service.run_events(tid)]
        assert types[0] == "run_created" and types[-1] == "run_completed"
        assert types.count("node_completed") == 3 and "tool_called" in types
        tool = next(e for e in service.run_events(tid) if e.type == "tool_called")
        assert tool.payload["chunk_ids"] == ["c9"] and tool.payload["agent"] == "structure-agent"


# --- 계약 가드: 워커 출력 형태 위반 거부 (KeyError/AttributeError 회귀) ---

def test_schema_violation_rejects_malformed_output():
    from src.graph.prompts import DOCTYPE_SCHEMA, EVAL_SCHEMA
    from src.infrastructure.llm.react_runtime import _schema_violations

    assert _schema_violations({"items": ["문자열만"]}, EVAL_SCHEMA)      # 객체 아닌 원소
    assert _schema_violations({}, EVAL_SCHEMA)                          # 필수 키 누락
    assert _schema_violations("nope", EVAL_SCHEMA)                      # 객체 아님
    assert _schema_violations({"primary_type": "app"}, DOCTYPE_SCHEMA)  # 키 누락
    assert not _schema_violations(
        {"items": [{"label": "x", "score": 3, "rationale": "", "citation": ""}]}, EVAL_SCHEMA)
    assert not _schema_violations({"items": []}, EVAL_SCHEMA)           # 빈 배열은 통과


def test_advisor_survives_malformed_domain_items():
    """도메인 평가 items가 문자열 배열로 오염돼도 advisor가 크래시하지 않는다(실사용 회귀)."""
    import src.graph.nodes.advisor as adv

    async def _no_llm(*a, **k):
        return None, []   # 오프라인/계약 거부 → 노드 폴백 경로

    orig = adv.run_react
    adv.run_react = _no_llm
    try:
        with tempfile.TemporaryDirectory() as td:
            out = asyncio.run(adv.advisor_agent({
                "kb_dir": td, "readme_text": "# x",
                "domain_evals": [{"domain": "structure",
                                  "items": ["정보구조 미흡", "개요 없음"]}],  # 형태 오류
            }))
        assert "improvements" in out and isinstance(out["improvements"]["items"], list)
    finally:
        adv.run_react = orig


# --- 미니 테스트 러너 (pytest 없이도 동작) ---

def _run_all():
    tests = [
        test_model_policy_roles_and_env_override,
        test_index_records_embed_backend,
        test_backend_mismatch_triggers_reindex,
        test_category_fallback_is_marked,
        test_kb_search_trace_carries_retrieval_payload,
        test_kb_search_zero_hit_emits_warning,
        test_synthesize_renders_warnings_and_kb_version,
        test_run_repository_persists_across_instances,
        test_service_records_run_lifecycle_and_tool_events,
        test_schema_violation_rejects_malformed_output,
        test_advisor_survives_malformed_domain_items,
    ]
    passed = 0
    for t in tests:
        try:
            t()
            print(f"  ✅ {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  ❌ {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{passed}/{len(tests)} passed")
    return passed == len(tests)


if __name__ == "__main__":
    raise SystemExit(0 if _run_all() else 1)
