"""Preflight checks. Run after editing .env and starting Langfuse:

    uv run python check.py

Verifies: OpenAI key present, DB read-only connection works, the write-guard
actually blocks writes, and Langfuse is reachable.
"""
from __future__ import annotations

import os

from analyst import db
from analyst.config import settings
from analyst.observability import langfuse_enabled


def main() -> None:
    ok = True

    key = os.getenv("OPENAI_API_KEY", "")
    if key.startswith("sk-") and "REPLACE" not in key.upper() and len(key) > 24:
        print("✓ OPENAI_API_KEY present")
    else:
        ok = False
        print("✗ OPENAI_API_KEY missing or still the placeholder — paste your key into .env")

    try:
        out = db.list_tables()
        print(f"✓ DB read-only connection OK ({settings.db_path})  ({out.splitlines()[-1]})")
    except Exception as e:
        ok = False
        print(f"✗ DB connection failed: {e}")

    try:
        db.run_sql("update Artist set Name = Name")
        ok = False
        print("✗ write-guard FAILED — a write slipped through the guard!")
    except Exception:
        print("✓ write-guard works (a write was rejected before hitting SQLite)")

    try:
        import sqlite3

        con = sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True)
        con.execute("create table _x (i int)")
        con.close()
        ok = False
        print("✗ read-only mode FAILED — a raw write succeeded!")
    except Exception:
        print("✓ read-only mode works (raw write rejected by the SQLite driver itself)")

    langfuse_ok: bool | None = None  # None = not configured
    if langfuse_enabled():
        try:
            import urllib.request

            host = os.getenv("LANGFUSE_HOST", "http://localhost:3060")
            with urllib.request.urlopen(host + "/api/public/health", timeout=5) as r:
                langfuse_ok = r.status == 200
                print(f"✓ Langfuse reachable at {host} (HTTP {r.status})")
        except Exception as e:
            langfuse_ok = False
            print(f"✗ Langfuse not reachable ({os.getenv('LANGFUSE_HOST')}): {e}")
    else:
        print("… Langfuse keys not set (tracing off)")

    if ok and langfuse_ok is not False:
        print("\nAll good — run:  uv run python chat.py")
    elif ok and langfuse_ok is False:
        print("\nCore checks pass, so the agent WILL run — but Langfuse is down, so traces")
        print("won't be recorded. Fix Langfuse (see README), then re-run this.")
    else:
        print("\nSome checks failed; see above.")


if __name__ == "__main__":
    main()
