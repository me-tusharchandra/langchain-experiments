"""Langfuse tracing wiring.

Langfuse is a third-party, open-source LLM-observability platform (NOT a LangChain
product). Its LangChain integration is a *callback handler*: you pass it in
`config={"callbacks": [handler]}` when you invoke the agent, and it records every
LLM call, tool call, token count, latency and cost as a trace you can view in the UI.

The handler reads these env vars (see .env):
  LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST
"""
from __future__ import annotations

import os


def langfuse_enabled() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def make_handler():
    """Return a Langfuse CallbackHandler, or None if Langfuse isn't configured."""
    if not langfuse_enabled():
        return None
    from langfuse.langchain import CallbackHandler

    return CallbackHandler()


def flush() -> None:
    """Flush buffered traces (call before the process exits)."""
    if not langfuse_enabled():
        return
    try:
        from langfuse import get_client

        get_client().flush()
    except Exception:
        pass
