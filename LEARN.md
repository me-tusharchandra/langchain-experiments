# Learning LangChain by building a real agent

This repo exists to answer three questions by *doing*, not just reading:

1. What does it take to build a **real agent** (not a demo)?
2. What does **LangChain** actually give you — on the agent side?
3. What does it give you on the **observability + infrastructure** side, and what's
   free / self-hostable vs paid?

Everything below is grounded in the agent in this repo. It analyzes a bundled
**SQLite** sample DB (Chinook, a music store), so it runs anywhere with zero setup;
where useful, we also point out how each idea maps onto real production infra.

> **Versions this was written against:** `langchain 1.3.9`, `langgraph` 1.x,
> `langfuse` 3.x, `openai` 2.x, Python 3.13. LangChain's agent API changed a lot at
> 1.0 — older tutorials using `AgentExecutor`/`initialize_agent` are the *previous*
> generation. We use the current `create_agent`.

---

## Contents

- [0. The 30-second mental model](#0-the-30-second-mental-model)
- [1. The agent we built](#1-the-agent-we-built)
- [2. What LangChain gives you — the AGENT stack](#2-what-langchain-gives-you--the-agent-stack)
- [3. What LangChain gives you — OBSERVABILITY](#3-what-langchain-gives-you--observability)
- [4. The INFRA stack — running agents for real](#4-the-infra-stack--running-agents-for-real)
- [5. The safety model (least privilege)](#5-the-safety-model-least-privilege)
- [6. How to extend this](#6-how-to-extend-this)
- [7. Glossary](#7-glossary)
- [8. References](#8-references)

---

## 0. The 30-second mental model

```
                    ┌─────────────────────────── the agent loop ──────────────────────────┐
   you ──question──▶│  LLM  ──wants data──▶  TOOL  ──result──▶  LLM  ──refine──▶ … ──▶ answer │──▶ you
                    └──────────────────────────────────────────────────────────────────────┘
                              every step is recorded ──▶  Langfuse (trace UI)
```

- **LangChain (the library)** = the parts to *build* the loop: a model interface, a
  tool interface, and `create_agent` which wires them into the loop.
- **LangGraph** = the *runtime* underneath the loop (state, persistence, streaming).
  `create_agent` returns a LangGraph graph.
- **LangSmith / Langfuse** = the *observability* — a UI to see what the loop did.
  LangChain's own UI is LangSmith; **Langfuse** (what we use) is an independent
  open-source alternative you can self-host for free.

An "agent" is just: **an LLM in a loop, allowed to call tools, until it decides it's
done.** That's it. Everything else is ergonomics, safety, memory, and visibility.

---

## 1. The agent we built

A **read-only SQL data analyst** over a bundled **SQLite** sample database — Chinook,
a digital music store (artists, albums, tracks, invoices, customers…). Ask it a
question in English; it figures out the schema and answers with SQL.

**Why this is a *real* agent and not a gimmick:** it has to *loop*. It can't answer
"top 5 genres by revenue" in one shot — it must discover tables, inspect columns,
draft SQL, run it, possibly hit an error and fix it, then summarize. That multi-step,
self-correcting tool use is the thing that makes it an agent rather than a prompt.

**Three tools** (`analyst/tools.py`) — deliberately small, so the agent navigates the
schema itself instead of being handed it all:

| Tool | What it does |
|------|--------------|
| `list_tables()` | discover tables + size estimates |
| `describe_table(table)` | columns, types, primary/foreign keys |
| `run_sql(query)` | run **one read-only** query, return rows |

**The wiring** (`analyst/agent.py`) is genuinely this short:

```python
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

agent = create_agent(
    model="openai:gpt-4o-mini",                 # provider:model string
    tools=[list_tables, describe_table, run_sql],
    system_prompt=SYSTEM_PROMPT,                # the rules of engagement
    checkpointer=InMemorySaver(),               # remembers the conversation
)

agent.invoke(
    {"messages": [{"role": "user", "content": "which genres earn the most revenue?"}]},
    config={"configurable": {"thread_id": "abc"},      # which conversation
            "callbacks": [langfuse_handler]},          # trace it
)
```

A real run looks like (you'll see this stream in the terminal):

```
→ tool list_tables()
  ↳ list_tables → … Track (~3,503 rows) · Genre (~25 rows) · InvoiceLine (~2,240 rows) …
→ tool describe_table(InvoiceLine)
  ↳ describe_table → UnitPrice: NUMERIC … Quantity: INTEGER … TrackId -> Track.TrackId
→ tool run_sql(select g.Name, sum(il.UnitPrice*il.Quantity) … group by 1 order by 2 desc)
  ↳ run_sql → genre | revenue …
[final answer in plain English + the SQL it used]
```

---

## 2. What LangChain gives you — the AGENT stack

Think of LangChain as a set of **standard interfaces** so you can swap pieces without
rewriting your app. The big ones:

### 2.1 Chat models — one interface, any provider
A single `model` argument, written `provider:name`, e.g. `openai:gpt-4o-mini`,
`anthropic:claude-...`, `ollama:llama3.1`. Swap providers by changing a string (and
the API key). Under the hood each provider has a package (`langchain-openai`,
`langchain-anthropic`, `langchain-ollama`, …). **This is the single most useful thing
LangChain gives you:** your agent isn't married to OpenAI.

### 2.2 Messages
Conversations are lists of typed messages: `system`, `human`/`user`, `ai`/assistant
(which may contain **tool calls**), and `tool` (a tool's result). The agent loop is
literally appending messages to this list until the `ai` message has no more tool calls.

### 2.3 Tools — `@tool`
Any Python function becomes a tool with the `@tool` decorator. The **name, type hints,
and docstring are sent to the model** — that's how it knows the tool exists and how to
call it. (So docstrings are prompt engineering — see `analyst/tools.py`.) LangChain
parses the model's tool call, runs your function, and feeds the result back.

### 2.4 `create_agent` — the loop, batteries included
`create_agent(model, tools, system_prompt, ...)` builds the model→tools→model loop
for you (the modern replacement for the old `AgentExecutor`). It returns a **LangGraph
graph**, so you get `.invoke()`, `.stream()`, persistence and more for free.

### 2.5 Memory — short-term and long-term
- **Short-term (within a conversation):** a **checkpointer** saves the message
  state after each step, keyed by `thread_id`. Pass the same `thread_id` and the agent
  remembers earlier turns. We use `InMemorySaver` (RAM); swap to
  `langgraph.checkpoint.postgres.PostgresSaver` to persist across restarts.
- **Long-term (across conversations):** a **store** (key-value, optionally with vector
  search) for durable facts/preferences. Not used here, but it's the same idea one
  level up.

### 2.6 Structured output
Ask the model to return a **validated object** (a Pydantic model / JSON schema) instead
of free text — great when another program consumes the output. `create_agent` supports
a `response_format`; you can also do `model.with_structured_output(MySchema)`.

### 2.7 Streaming
`agent.stream(..., stream_mode="updates")` yields each step as it happens (we use this
in `chat.py` to print tool calls live). Other modes stream tokens or full state
snapshots. Essential for responsive UIs and for *watching the agent think*.

### 2.8 Middleware, guardrails, human-in-the-loop
LangChain 1.0 added **middleware** hooks around the loop (e.g. trim history, redact
PII, enforce limits) and **interrupts** so a human can approve a step before it runs
(imagine requiring approval before a *write* tool). Our safety guard in `db.py` is a
hand-rolled version of the same idea.

### 2.9 Multi-agent & RAG (the next steps up)
- **Multi-agent:** because agents are LangGraph graphs, you can compose them — a
  supervisor routing to specialists, agents as tools of other agents, etc.
- **RAG / retrieval:** LangChain has **embeddings**, **vector stores**, and
  **retrievers** as standard interfaces. A retriever over a vector store (Qdrant,
  pgvector, Chroma…) would slot in as just another tool — e.g. semantic search over
  track or album descriptions — turning this into a RAG + SQL hybrid.

### Package map (so imports stop being mysterious)
| Package | Gives you |
|---|---|
| `langchain` | `create_agent`, high-level glue |
| `langchain-core` | base interfaces: messages, tools, runnables |
| `langchain-openai` / `-anthropic` / `-ollama` | provider chat models |
| `langgraph` | the runtime: graphs, state, checkpointers, streaming |
| `langsmith` | tracing/eval client (pulled in automatically) |

---

## 3. What LangChain gives you — OBSERVABILITY

> **The question that started this repo: "doesn't LangChain have a built-in
> observability UI?"** Here's the precise answer.

### 3.1 The library has no UI. The UI is a separate product: LangSmith.
The `langchain` you `pip install` only *emits* trace data (via callbacks/OpenTelemetry).
The dashboard is **LangSmith**, a separate product. Two ways to run it:

| | Hosted? | Free? | Notes |
|---|---|---|---|
| **LangSmith Cloud** | LangChain's cloud | ✅ free tier (1 seat, ~5k traces/mo) | setup = 2 env vars; data leaves your machine |
| **LangSmith Self-Hosted** | your infra | ❌ **Enterprise license required** | the page you first linked: *"Self-hosted deployments require an Enterprise plan and the LangSmith license key delivered with that plan."* |

So: **self-hosting LangSmith is not free.** That's why this repo uses Langfuse.

### 3.2 The "full observability stack" page is a *different* thing
The LangSmith docs' *"full observability stack"* section is **not** the agent-trace UI.
It's a Helm chart of **Grafana's LGTM stack** (Loki logs + Mimir metrics + Tempo traces
+ Grafana) plus an **OpenTelemetry Collector**, used to monitor the **infrastructure of
a self-hosted LangSmith/LangGraph deployment** (CPU, platform logs). The doc itself says
*"This is not a production observability stack."* Don't confuse platform-ops monitoring
with per-run agent tracing.

### 3.3 OpenTelemetry — the open standard underneath
**OpenTelemetry (OTel)** is the vendor-neutral standard for traces/metrics/logs. Modern
LLM tracing (LangSmith, Langfuse) speaks it. The payoff: instrument **once**, point the
traces at **any** backend. An OTel-friendly trace sink like **Jaeger** (OTLP on `:4318`,
UI on `:16686`) can ingest the very same agent traces — handy if you already run one.

### 3.4 Langfuse — what we actually use
**Langfuse is an independent, open-source LLM-observability platform — NOT a LangChain
product.** (Common confusion; the answer is no.) It integrates with LangChain via a
**callback handler**, and also with LlamaIndex, the raw OpenAI SDK, etc. It is
**self-hostable for free** (the Docker stack in `docker/langfuse/`), and it's
purpose-built for LLMs — effectively the open-source counterpart to LangSmith's UI.

What a Langfuse trace shows you for one agent run:
- the **tree** of LLM calls and tool calls, in order, nested
- every **prompt and response** (so you can see *why* it called a tool)
- **token counts, latency, and cost** per step and per trace
- you can attach **scores/evals** and build **datasets** from real traces

This is the difference between "it gave a weird answer" and "on step 3 it wrote a SQL
query with the wrong column name, got an error, and recovered" — which you can see
exactly, replayable.

### 3.5 The honest landscape (free, self-hosted first)
| Option | LLM-aware UI | Self-hosted | Free | Setup |
|---|---|---|---|---|
| **Langfuse** (this repo) | ✅ best OSS | ✅ | ✅ | medium (Docker) |
| **Jaeger** via OTel | generic spans | ✅ | ✅ | low |
| **LangSmith Cloud** | ✅ best overall | ❌ cloud | ✅ 1 seat | 2 env vars |
| **LangSmith Self-Hosted** | ✅ | ✅ | ❌ Enterprise | high |

Because everything can go through OpenTelemetry, these aren't mutually exclusive —
you're never locked in.

---

## 4. The INFRA stack — running agents for real

Building the agent is one thing; *operating* it is another. LangChain's answer here:

- **LangGraph (the runtime)** — already in this repo. Gives durable state via
  **checkpointers**. Move the checkpointer from `InMemorySaver` to **Postgres** and your
  agent survives restarts, supports human-in-the-loop pauses, and can be resumed.
- **LangGraph Platform / Agent Server** — LangChain's deployment layer: an HTTP server
  that runs your agents with persistence, queuing, scheduling, and a management UI. It
  needs **Postgres + Redis** (and, like self-hosted LangSmith, the **fully self-hosted /
  hybrid** topologies are **Enterprise**; there's a lighter "standalone server" option).
- **Models gateway** — a proxy like **LiteLLM** (OpenAI-compatible) can hold keys
  centrally, route to many providers, and track cost. The agent can point at it instead
  of OpenAI directly (see §6).

### What a production LangChain stack looks like
| Component | Role |
|---|---|
| **Postgres** | the data the agent analyzes **and** a durable checkpointer/store |
| **Vector DB** (Qdrant, pgvector, …) | embeddings for RAG / long-term memory |
| **Model gateway** (LiteLLM, …) | central keys, provider routing, cost tracking |
| **Trace sink** (Langfuse, Jaeger, LangSmith) | observability |
| **Object store / queue** (S3·MinIO, Redis, NATS) | blobs, caching, eventing |

The point: a "LangChain stack" isn't exotic infra — it's Postgres + a vector DB + a
trace sink + a model gateway. (This repo stays a single SQLite file so you can learn
the agent without standing any of that up.)

---

## 5. The safety model (least privilege)

The agent has **read-only** access, enforced in **three independent layers** so a
mistake (or a jailbreak) in one can't cause a write:

1. **Read-only connection** (`db.py`) — SQLite is opened with the URI `?mode=ro`, so the
   **driver itself** refuses any write. This is the real boundary; it holds even if the
   app code is wrong.
2. **`PRAGMA query_only = ON`** — set on every connection as a second, independent guard.
3. **Application guard** (`db.py::_assert_read_only`) — rejects anything that isn't a
   single `SELECT`/`WITH`/`EXPLAIN` statement (no `;` stacking, no DDL/DML keywords)
   *before* it reaches SQLite, and returns the error to the model so it can self-correct.

Verified behavior:
- `UPDATE …` → blocked by the guard.
- raw `CREATE TABLE` (bypassing the guard) → **blocked by the driver**:
  *"attempt to write a readonly database"*.

The same pattern on **Postgres** uses a least-privilege role (`GRANT SELECT` only, plus
`ALTER ROLE … SET default_transaction_read_only = on`) — that's how this project started.
The lesson is identical: **don't rely on the prompt; constrain the tool, and constrain
the system under the tool.**

---

## 6. How to extend this

**Swap the model (provider-agnostic):** edit `OPENAI_MODEL` in `.env`, or change the
model string in `agent.py`:
```python
create_agent(model="anthropic:claude-...", ...)   # + ANTHROPIC_API_KEY
create_agent(model="ollama:llama3.1", ...)         # fully local, free (you have Ollama)
```

**Route through a LiteLLM proxy** (keys stay in the proxy, extra cost tracking) — point
the OpenAI client at it:
```python
from langchain_openai import ChatOpenAI
model = ChatOpenAI(base_url="http://localhost:4000/v1", api_key="<litellm-key>",
                   model="<a model LiteLLM serves>")
create_agent(model=model, tools=[...])
```

**Send traces to a Jaeger / OTel backend instead of / in addition to Langfuse:** set the
standard OTel env vars so the OpenTelemetry SDK exports to its OTLP endpoint:
```bash
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
export OTEL_TRACES_EXPORTER=otlp
# then view at http://localhost:16686
```

**Turn on LangSmith Cloud to compare the official UI** (2 env vars):
```bash
export LANGSMITH_TRACING=true
export LANGSMITH_API_KEY=ls-...     # from a free smith.langchain.com account
```

**Add a tool:** write a function, decorate with `@tool`, add it to the `tools=[...]`
list. e.g. a `semantic_search(query)` tool backed by **Qdrant** to turn this into a
RAG + SQL hybrid analyst.

**Add a write path safely:** add a separate tool with a human-in-the-loop interrupt that
requires your approval before executing — never by loosening the read-only mode.

---

## 7. Glossary

- **Agent** — an LLM in a loop that can call tools until it decides it's done.
- **Tool** — a function the model can call; its docstring/signature tell the model how.
- **`create_agent`** — LangChain 1.x helper that builds the agent loop (replaces
  `AgentExecutor`).
- **LangGraph** — the runtime: models the agent as a graph with state + persistence.
- **Checkpointer** — saves conversation state per `thread_id` (short-term memory).
- **Callback handler** — a hook LangChain calls on every event; how Langfuse/LangSmith
  capture traces.
- **Trace / span** — a recorded run / one step within it.
- **OpenTelemetry (OTel)** — vendor-neutral telemetry standard; OTLP is its wire protocol.
- **LangSmith** — LangChain's observability product (cloud free; self-host = Enterprise).
- **Langfuse** — independent open-source LLM-observability platform (self-host free).

## 8. References

- LangChain agents (current `create_agent`): https://docs.langchain.com/oss/python/langchain
- LangSmith observability stack (the page that prompted this): https://docs.langchain.com/langsmith/observability-stack
- LangSmith self-hosted (Enterprise): https://docs.langchain.com/langsmith/deploy-to-self-hosted-overview
- Langfuse self-hosting (Docker): https://langfuse.com/self-hosting/deployment/docker-compose
- Langfuse + LangChain integration: https://langfuse.com/integrations/frameworks/langchain
- OpenTelemetry: https://opentelemetry.io
