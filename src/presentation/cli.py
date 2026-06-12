"""CLI 어댑터 (구 main.py) — 프레젠테이션 계층.

서비스 이벤트를 구독해 진행을 출력하고, HitlPending이면 콘솔 input()으로
HitlAnswer를 만들어 재개한다. 그래프/LangGraph 지식은 서비스 뒤에 숨는다.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from ..application.evaluation_service import (
    Completed,
    EvaluationService,
    HitlPending,
    NodeDone,
)
from ..application.guards import ReadmeValidationError
from ..domain.models import HitlAnswer, HitlRequest
from ..graph.build import build_graph
from ..infrastructure.persistence.checkpointer import checkpointer_scope


async def _arun(readme_path: str, workspace: str) -> str:
    readme_text = Path(readme_path).read_text(encoding="utf-8")
    ws = Path(workspace)

    async with checkpointer_scope() as saver:  # 영속 세이버 커넥션을 스코프로 관리
        service = EvaluationService(build_graph(checkpointer=saver), ws)
        try:
            tid = service.start(readme_text, workspace=ws, kb_dir=ws / "kb")
        except ReadmeValidationError as e:
            print(f"[중단] {e}")
            return ""

        report = ""
        done = False
        while not done:
            async for event in service.stream(tid):
                if isinstance(event, NodeDone):
                    print(f"  ▶ {event.node} 완료")
                elif isinstance(event, HitlPending):
                    service.resume(tid, _ask_human(event.request))
                elif isinstance(event, Completed):
                    report = event.result.final_report
                    done = True

    print(report)
    print(f"\n[저장됨] {ws / 'final_report.md'}")
    return report


def run(readme_path: str, workspace: str = "_workspace") -> str:
    """sync 엔트리 — async 오케스트레이션을 이벤트 루프로 구동."""
    return asyncio.run(_arun(readme_path, workspace))


def _ask_human(request: HitlRequest) -> HitlAnswer:
    """HITL 게이트 콘솔 처리 (HitlRequest/HitlAnswer 계약 기반)."""
    print("\n" + "=" * 60)
    print(f"🔶 HITL 게이트: {request.gate}")
    print(request.question)
    if request.gate == "doctype":
        print(f"제안된 유형: {request.proposed}")
        ans = input("승인하려면 Enter, 정정하려면 유형명 입력: ").strip()
        if ans:
            proposed = dict(request.proposed or {})
            proposed["primary_type"] = ans
            return HitlAnswer(doc_type=proposed, result=f"정정→{ans}")
        return HitlAnswer(result="승인")
    if request.gate == "conflict":
        print(f"충돌: {request.conflicts}")
        ans = input("채택 (evaluator/advisor) [evaluator]: ").strip() or "evaluator"
        return HitlAnswer(adopt=ans)  # type: ignore[arg-type]
    return HitlAnswer()


def main() -> int:
    parser = argparse.ArgumentParser(description="README 평가 멀티 에이전트 플랫폼")
    parser.add_argument("readme", help="평가할 readMe.md 경로")
    parser.add_argument("--workspace", default="_workspace", help="작업 디렉토리")
    args = parser.parse_args()
    run(args.readme, args.workspace)
    return 0


if __name__ == "__main__":
    sys.exit(main())
