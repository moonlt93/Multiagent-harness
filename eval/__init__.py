"""평가 하네스 (스펙 §10).

- cases.jsonl: 정답 라벨 포함 ~20 테스트 케이스
- harness.py: 그래프를 비대화형으로 구동(HITL 자동 승인)하고 결과 수집
- judge.py: LLM-as-judge 루브릭 채점 (코드 기반 검증과 병행)
- run_eval.py: 코드 평가(유형 정확도·점수 임계) + judge 종합, pass/fail 집계
"""
