"""평가 실행기 (스펙 §10).

코드 기반 검증 + LLM-as-judge를 케이스셋 전체에 적용하고 pass/fail 집계.

사용:
  python -m eval.run_eval                 # 전체 (judge 포함)
  python -m eval.run_eval --no-judge      # 코드 검증만 (빠름/무료)
  python -m eval.run_eval --limit 5       # 앞 5건만

오프라인(API 키 없음)이면 그래프가 폴백으로 동작 → 코드 검증은 'SKIP(offline)'.
하네스 구조 자체는 그대로 검증되며, 키가 있으면 실제 채점이 돈다.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path

from src.infrastructure.llm import client as llm

from .harness import flatten_scores, run_case, shared_kb_dir
from .judge import judge_report

CASES = Path(__file__).parent / "cases.jsonl"


def _load_cases() -> list[dict]:
    return [json.loads(l) for l in CASES.read_text(encoding="utf-8").splitlines() if l.strip()]


def _check_case(case: dict, result: dict) -> tuple[bool, list[str]]:
    """코드 기반 검증: 유형 정확도 + 점수 임계. (pass, 실패사유들)."""
    fails: list[str] = []
    got_type = result["doc_type"].get("primary_type")
    if got_type != case["expect_primary_type"]:
        fails.append(f"유형: 기대 {case['expect_primary_type']} ≠ 실제 {got_type}")

    scores = flatten_scores(result["domain_evals"])
    if scores:
        avg = sum(scores.values()) / len(scores)
        if "expect_min_score" in case and avg < case["expect_min_score"]:
            fails.append(f"평균점수 {avg:.1f} < 기대 최소 {case['expect_min_score']}")
        if "expect_max_score" in case and avg > case["expect_max_score"]:
            fails.append(f"평균점수 {avg:.1f} > 기대 최대 {case['expect_max_score']}")
    else:
        fails.append("점수 없음(폴백/실패)")
    return (not fails), fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-judge", action="store_true", help="LLM-as-judge 생략")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    cases = _load_cases()
    if args.limit:
        cases = cases[: args.limit]
    online = llm.available()
    kb_dir = shared_kb_dir()
    print(f"평가 케이스 {len(cases)}건 | 모드: {'ONLINE' if online else 'OFFLINE(폴백)'} | judge: {not args.no_judge and online}\n")

    code_pass = judge_pass = judged = 0
    rows = []
    for i, case in enumerate(cases, 1):
        tid = f"eval-{case['id']}-{_dt.datetime.now():%H%M%S%f}"
        try:
            result = run_case(case["doc"], kb_dir=kb_dir, thread_id=tid)
        except Exception as e:
            rows.append((case["id"], "ERROR", str(e)[:60]))
            continue

        if not online:
            rows.append((case["id"], "SKIP", "offline 폴백 — 구조만 통과"))
            continue

        ok, fails = _check_case(case, result)
        code_pass += ok
        detail = "OK" if ok else "; ".join(fails)

        if not args.no_judge:
            j = judge_report(result["final_report"])
            if not j.get("skipped"):
                judged += 1
                judge_pass += bool(j.get("pass"))
                detail += f" | judge={j.get('overall', 0):.2f}"
        rows.append((case["id"], "PASS" if ok else "FAIL", detail))

    print(f"{'케이스':<22} {'결과':<6} 상세")
    print("-" * 80)
    for cid, verdict, detail in rows:
        print(f"{cid:<22} {verdict:<6} {detail}")

    print("\n" + "=" * 80)
    if online:
        n = len([r for r in rows if r[1] in ("PASS", "FAIL")])
        print(f"코드 검증: {code_pass}/{n} 통과 ({code_pass/n*100:.0f}%)" if n else "코드 검증: 0건")
        if judged:
            print(f"LLM-judge: {judge_pass}/{judged} 통과 (overall>=0.6)")
    else:
        print("OFFLINE — ANTHROPIC_API_KEY 설정 후 실제 채점이 실행됩니다. (.env 또는 export)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
