"""The agent's tools.

These are thin, well-documented wrappers around db.py. The docstrings matter:
the model reads them to decide when and how to call each tool, so they double as
instructions. Errors are returned as strings (not raised) so the agent can read
the message and try again — that self-correction loop is the whole point.
"""
from __future__ import annotations

from langchain_core.tools import tool

from . import db


@tool
def list_tables() -> str:
    """List the tables and views you can read, with approximate row counts.

    ALWAYS call this first to discover what data exists before writing any SQL.
    """
    try:
        return db.list_tables()
    except Exception as e:  # surface as text so the agent can react
        return f"ERROR: {e}"


@tool
def describe_table(table: str) -> str:
    """Show a table's columns (name, type, nullability, keys) and its foreign keys.

    Pass the table name (case-insensitive), e.g. 'Track'. Call this before querying a
    table so you use real column names and understand how to join it.
    """
    try:
        return db.describe_table(table)
    except Exception as e:
        return f"ERROR: {e}"


@tool
def run_sql(query: str) -> str:
    """Run ONE read-only SQL query (SELECT / WITH / EXPLAIN) and return the rows.

    SQLite syntax. Read-only: INSERT/UPDATE/DELETE/DDL are rejected. A LIMIT is added
    automatically if you omit one. If the query errors, read the message and fix it.
    """
    try:
        return db.run_sql(query)
    except Exception as e:
        return f"ERROR: {e}"
