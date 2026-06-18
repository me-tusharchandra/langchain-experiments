"""Read-only access layer for the analyst agent (SQLite backend).

Three independent layers of write-protection (defense in depth):
  1. The database is opened in SQLite **read-only mode** (URI `?mode=ro`), so the
     driver itself refuses every write — the analog of a least-privileged DB user.
  2. `PRAGMA query_only = ON` is set on every connection as a second guard.
  3. `_assert_read_only` rejects anything that isn't a single SELECT/WITH/EXPLAIN
     statement before it ever reaches SQLite (and returns the reason as text so the
     agent can self-correct).
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing

from .config import settings

_ALLOWED_START = re.compile(r"^(select|with|explain)\b", re.IGNORECASE)

# Whole-word keywords that must never appear (catches writes hidden inside CTEs
# or subqueries; plain write *statements* are already blocked by _ALLOWED_START).
_FORBIDDEN = (
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "attach", "detach", "pragma", "vacuum", "reindex", "begin", "commit",
    "rollback", "into",
)


class QueryNotAllowed(ValueError):
    """Raised when a query is not a permitted read-only statement."""


def _assert_read_only(sql: str) -> str:
    s = sql.strip().rstrip(";").strip()
    if not s:
        raise QueryNotAllowed("Empty query.")
    if ";" in s:
        raise QueryNotAllowed("Only a single statement is allowed (remove the ';').")
    if not _ALLOWED_START.match(s):
        raise QueryNotAllowed(
            "Only read-only queries are allowed. Start with SELECT, WITH or EXPLAIN."
        )
    low = s.lower()
    for kw in _FORBIDDEN:
        if re.search(r"(?<![a-z_])" + re.escape(kw) + r"(?![a-z_])", low):
            raise QueryNotAllowed(f"Disallowed keyword '{kw}' found in query.")
    return s


def _connect() -> sqlite3.Connection:
    uri = f"file:{settings.db_path}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    return con


def _rows_to_text(cols: list[str], rows: list, max_cell: int = 80) -> str:
    if not rows:
        return "(0 rows)"
    widths = {c: len(c) for c in cols}
    disp: list[dict] = []
    for r in rows:
        row = {}
        for c in cols:
            v = r[c]
            v = "NULL" if v is None else str(v)
            v = v.replace("\n", " ").replace("\t", " ")
            if len(v) > max_cell:
                v = v[: max_cell - 1] + "…"
            row[c] = v
            widths[c] = min(max(widths[c], len(v)), max_cell)
        disp.append(row)
    header = " | ".join(c.ljust(widths[c]) for c in cols)
    sep = "-+-".join("-" * widths[c] for c in cols)
    body = "\n".join(" | ".join(row[c].ljust(widths[c]) for c in cols) for row in disp)
    return f"{header}\n{sep}\n{body}"


def _table_names(con: sqlite3.Connection) -> list[str]:
    return [
        r["name"]
        for r in con.execute(
            "select name from sqlite_master where type in ('table','view') "
            "and name not like 'sqlite_%' order by name"
        )
    ]


def run_sql(query: str, max_rows: int | None = None) -> str:
    """Execute one read-only query and return the rows as a text table."""
    max_rows = max_rows or settings.max_rows
    s = _assert_read_only(query)
    if re.match(r"^(select|with)\b", s, re.IGNORECASE) and not re.search(
        r"\blimit\b\s+\d+\s*$", s, re.IGNORECASE
    ):
        s_exec = f"{s}\nLIMIT {max_rows}"
    else:
        s_exec = s
    with closing(_connect()) as con:
        cur = con.execute(s_exec)
        if cur.description is None:
            return "(statement executed; no rows returned)"
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows)
    out = _rows_to_text(cols, rows)
    capped = ", capped — refine with WHERE/GROUP BY" if len(rows) >= max_rows else ""
    return f"{out}\n\n[{len(rows)} row(s){capped}]"


def list_tables() -> str:
    """List tables/views in the database with row counts."""
    lines = ["Tables in the database (name — row count):", ""]
    with closing(_connect()) as con:
        names = _table_names(con)
        for name in names:
            try:
                n = con.execute(f'select count(*) from "{name}"').fetchone()[0]
                lines.append(f"  {name}  (~{n:,} rows)")
            except Exception:
                lines.append(f"  {name}")
    lines.append(f"\n[{len(names)} objects]")
    return "\n".join(lines)


def describe_table(table: str) -> str:
    """Return columns + foreign keys for a single table (case-insensitive name)."""
    wanted = table.strip().strip('"').lower()
    with closing(_connect()) as con:
        names = _table_names(con)
        match = next((n for n in names if n.lower() == wanted), None)
        if match is None:
            return f"Table '{table}' not found. Call list_tables to see valid names."
        cols = con.execute(f'PRAGMA table_info("{match}")').fetchall()
        fks = con.execute(f'PRAGMA foreign_key_list("{match}")').fetchall()
    lines = [match, "", "Columns:"]
    for c in cols:
        # PRAGMA table_info columns: cid, name, type, notnull, dflt_value, pk
        nn = " NOT NULL" if c["notnull"] else ""
        pk = " PRIMARY KEY" if c["pk"] else ""
        dflt = f" default {c['dflt_value']}" if c["dflt_value"] is not None else ""
        lines.append(f"  {c['name']}: {c['type'] or '?'}{pk}{nn}{dflt}")
    if fks:
        lines += ["", "Foreign keys:"]
        for f in fks:
            # PRAGMA foreign_key_list columns: id, seq, table, from, to, ...
            lines.append(f"  {f['from']} -> {f['table']}.{f['to']}")
    return "\n".join(lines)
