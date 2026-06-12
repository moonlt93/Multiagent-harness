"""환경 설정 — 프로젝트 루트 .env에서 자격증명을 로드한다.

우선순위: 이미 설정된 환경변수 > .env 파일 (override=False).
즉 셸에서 export한 키가 있으면 그것이 우선이고, 없으면 .env를 쓴다.
"""
from __future__ import annotations

import functools
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"


@functools.lru_cache(maxsize=1)
def load_env() -> bool:
    """루트 .env 로드 (1회). 파일이 없어도 에러 없이 False 반환."""
    return load_dotenv(ENV_FILE, override=False)
