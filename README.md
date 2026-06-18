# langchain-experiments

A small but **real** LangChain agent: a **read-only SQL data analyst** over a bundled
sample database, with optional **self-hosted observability** in Langfuse.

It's not a toy. The agent discovers the schema, writes SQL, runs it, reads the
results (or errors), refines, and answers in plain English — the genuine agent loop.

**Self-contained:** the sample database (Chinook — a digital music store) ships in the
repo as a SQLite file. Clone it, add an OpenAI key, and run. **No database server, and
no Docker** (Docker is only needed for the *optional* tracing UI).

👉 **Want to understand the concepts?** Read [`LEARN.md`](./LEARN.md) — what LangChain
gives you on the *agent* side and the *observability/infra* side.

---

## Run it

**Prerequisites:** [`uv`](https://docs.astral.sh/uv/) and an OpenAI API key. That's it.
(`uv run` installs the Python deps automatically the first time.)

```bash
make setup                       # creates .env from the template
#  → open .env and paste your OPENAI_API_KEY
make check                       # verify key + DB + write-guard
make chat                        # interactive agent
#  or one-shot:
uv run python chat.py "Which 5 genres earn the most revenue?"
```

As it runs you'll see the agent's tool calls stream in the terminal.

## Sharing it with someone

This repo is designed to be cloned and run by anyone:

1. They install `uv`, clone the repo.
2. `make setup`, then paste **their own** OpenAI key into `.env`.
3. `make chat`.

Your `.env` is **git-ignored**, so your OpenAI key is never committed — they supply
their own. (Don't hand-share the folder as a zip, which would include your `.env`.)

## What's here

```
analyst/            the agent (small, focused modules)
  config.py         env-driven settings
  db.py             READ-ONLY SQLite access + 3 layers of write-protection
  tools.py          list_tables / describe_table / run_sql  (the agent's tools)
  agent.py          create_agent(...) — model + tools + memory
  observability.py  Langfuse callback handler (optional)
chat.py             interactive REPL (streams the agent's thinking)
check.py            preflight checks
data/chinook.sqlite the bundled sample database (music store)
docker/langfuse/    optional self-hosted Langfuse tracing UI
```

## Questions to try

- "Which 5 genres earn the most total revenue?"
- "Who are the top 10 customers by total spend, and which country are they in?"
- "What's the average invoice total per country? Show the top 8."
- "Which artists have the most tracks? Show the top 10."
- "What are the 5 longest tracks, with their album and artist?"

## Optional: see traces in Langfuse (self-hosted)

Tracing is **off by default** so the agent runs with zero setup. To turn it on:

```bash
make langfuse-up                 # starts Langfuse in Docker (http://localhost:3060)
#  → uncomment the 3 LANGFUSE_* lines in .env
make chat
```

UI login: `admin@local.test` / `langfuse-local-admin` (project: **langchain-experiments**).
Every LLM call, tool call, token count and latency shows up as a trace.

## Safety model (why the agent can't modify data)

Three independent layers (see [`LEARN.md`](./LEARN.md#5-the-safety-model-least-privilege)):

1. **Read-only connection** — SQLite is opened with `?mode=ro`; the driver refuses writes.
2. **`PRAGMA query_only = ON`** — a second guard on every connection.
3. **App guard** — `run_sql` rejects anything that isn't a single `SELECT`/`WITH`/`EXPLAIN`.

Verified: an `UPDATE` is blocked by the guard, and a raw `CREATE` (bypassing the guard)
is rejected by the SQLite driver itself.

## Use a different database

It's just an env var. Point at any other SQLite file:

```
ANALYST_DB_PATH=/path/to/your.sqlite
```

(Want a real Postgres backend with a least-privilege role instead? `LEARN.md` describes
that pattern — it's how this project started.)

## Troubleshooting

- **`check.py` says the key is missing** → paste a real key into `.env`.
- **Langfuse UI not loading** → give it a minute after `make langfuse-up` (DB migrations);
  check `make langfuse-ps` and `make langfuse-logs`.
- **Want a stronger model** → set `OPENAI_MODEL=gpt-4o` (or a 5-series) in `.env`.
