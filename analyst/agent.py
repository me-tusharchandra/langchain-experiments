"""Builds the agent with LangChain 1.x `create_agent`.

`create_agent` returns a LangGraph graph that runs the classic agent loop:
  model -> (optional tool calls) -> tools -> model -> ... -> final answer.
We give it three tools, a system prompt, and an in-memory checkpointer so a
conversation keeps context across turns (keyed by thread_id).
"""
from __future__ import annotations

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from .config import settings
from .tools import describe_table, list_tables, run_sql

SYSTEM_PROMPT = """\
You are a meticulous data analyst with READ-ONLY access to a SQLite database.
It is the Chinook sample database — a digital music store — with tables for
artists, albums, tracks, genres, media types, playlists, customers, employees,
invoices and invoice lines.

You have three tools:
  - list_tables: discover tables and row counts
  - describe_table: inspect a table's columns and foreign keys
  - run_sql: run a single read-only SQL query

Rules of engagement:
  1. NEVER guess table or column names. Discover with list_tables, then call
     describe_table on each table you plan to use BEFORE writing run_sql.
  2. Build queries incrementally: start small, inspect the result, then refine.
  3. Use SQLite SQL syntax (e.g. strftime for dates; tables have no schema prefix).
  4. You cannot modify data — only SELECT-style queries work. Do not attempt writes.
  5. Keep result sets small: aggregate and filter; rely on the automatic LIMIT.
  6. When you have the answer, reply in clear plain English, include the final SQL
     you used in a ```sql code block, and note any assumptions or caveats.
  7. If a query errors, read the error and correct it yourself.
"""


def build_agent():
    """Construct the analyst agent. Requires OPENAI_API_KEY in the environment."""
    return create_agent(
        model=f"openai:{settings.openai_model}",
        tools=[list_tables, describe_table, run_sql],
        system_prompt=SYSTEM_PROMPT,
        checkpointer=InMemorySaver(),
    )
