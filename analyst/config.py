"""Settings, loaded from the repo-root .env file.

For the shareable build the agent analyzes a bundled **SQLite** sample database
(Chinook), so there is no server, port, or credentials to configure — just a file
path. Everything is overridable via environment variables.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the repo root once, at import time.
_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    openai_model: str
    db_path: str
    max_rows: int


def _resolve_db_path(raw: str) -> str:
    p = Path(raw)
    if not p.is_absolute():
        p = _ROOT / p
    return str(p)


def _load() -> Settings:
    return Settings(
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        db_path=_resolve_db_path(os.getenv("ANALYST_DB_PATH", "data/chinook.sqlite")),
        max_rows=int(os.getenv("ANALYST_MAX_ROWS", "50")),
    )


settings = _load()
