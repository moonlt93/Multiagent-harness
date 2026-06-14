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


# 토스 라이팅 가이드의 4가지 문서 유형 — 한글 입력을 내부 영문 코드로 매핑한다.
# 사람은 한글로 고르고(학습/문제해결/참조/설명), doc_type.toss_category에는 영문이 저장된다.
_TOSS_KO_TO_EN = {
    "학습": "tutorial",
    "문제해결": "how-to",
    "참조": "reference",
    "설명": "explanation",
}


def _ask_human(request: HitlRequest) -> HitlAnswer:
    """HITL 게이트 콘솔 처리 (HitlRequest/HitlAnswer 계약 기반)."""
    print("\n" + "=" * 60)
    print(f"🔶 HITL 게이트: {request.gate}")
    print(request.question)
    if request.gate == "doctype":
        return _ask_doctype(request)
    if request.gate == "conflict":
        print(f"충돌: {request.conflicts}")
        ans = input("채택 (evaluator/advisor) [evaluator]: ").strip() or "evaluator"
        if ans not in ("evaluator", "advisor"):
            print(f"  ⚠ '{ans}'은(는) 유효하지 않음 — evaluator로 처리합니다.")
            ans = "evaluator"
        return HitlAnswer(adopt=ans)  # type: ignore[arg-type]
    return HitlAnswer()


def _ask_doctype(request: HitlRequest) -> HitlAnswer:
    """토스 4유형 정정 게이트.

    자유 입력을 그대로 받지 않고 enum으로 강제한다. 빈 입력(Enter)은 제안 승인(기본값),
    한글 토스 유형이면 toss_category를 정정, 그 외에는 재시도(1회), 또 실패하면
    제안을 그대로 승인하고 진행한다 — 잘못된 값이 doc_type에 새는 것을 막는다.
    """
    proposed = dict(request.proposed or {})
    options = " / ".join(_TOSS_KO_TO_EN)  # "학습 / 문제해결 / 참조 / 설명"
    print(f"제안된 유형: primary={proposed.get('primary_type')} "
          f"/ 토스={proposed.get('toss_category')}")
    for _ in range(2):  # 최초 1회 + 재시도 1회
        ans = input(f"승인하려면 Enter, 정정하려면 토스 유형({options}) 입력: ").strip()
        if not ans:
            return HitlAnswer(result="승인")  # 기본값 = 제안 유지
        if ans in _TOSS_KO_TO_EN:
            proposed["toss_category"] = [_TOSS_KO_TO_EN[ans]]
            return HitlAnswer(doc_type=proposed, result=f"정정→{ans}")
        print(f"  ⚠ '{ans}'은(는) 유효한 토스 유형이 아닙니다 "
              f"({options} 중 하나, 또는 Enter로 승인).")
    print("  ⚠ 정정 입력이 반복 실패 — 제안된 유형을 그대로 승인하고 진행합니다.")
    return HitlAnswer(result="승인(폴백)")


def main() -> int:
    parser = argparse.ArgumentParser(description="README 평가 멀티 에이전트 플랫폼")
    parser.add_argument("readme", help="평가할 readMe.md 경로")
    parser.add_argument("--workspace", default="_workspace", help="작업 디렉토리")
    args = parser.parse_args()
    run(args.readme, args.workspace)
    return 0


if __name__ == "__main__":
    sys.exit(main())
