"""호환 shim — CLI 구현은 presentation/cli.py로 이동했다.

`python -m src.main` / `from src.main import run` 호출 호환을 위해 유지.
"""
from .presentation.cli import main, run

__all__ = ["main", "run"]

if __name__ == "__main__":
    import sys
    sys.exit(main())
