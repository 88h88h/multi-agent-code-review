# Self-Guarding Multi-Agent Code Review System

A multi-agent code review system built to demonstrate four specific
engineering disciplines that most agent projects skip: **orchestration**,
**retrieval-grounded reasoning**, **evaluation**, and **deployment
discipline**.

The core idea: *bring CI/CD regression discipline to a multi-agent system.*
A new agent version can't ship unless it scores at or above the previous
version on a labeled evaluation set — the same discipline a test suite
enforces on a normal codebase, applied to agent behavior instead.

## Status: actively in progress

This is a real, incrementally-built system, not a finished showcase — commit
history reflects actual development, not a single dump. Current state:

- ✅ Multi-agent orchestration: a Security Reviewer and a Test Coverage
  Analyst run **in parallel** (LangGraph fan-out/fan-in), an aggregator
  combines their findings
- ✅ RAG-grounded security review: the Security Reviewer retrieves similar
  known vulnerability patterns from a pgvector-backed knowledge base before
  judging new code, instead of reasoning from parametric knowledge alone
- ✅ Postgres-backed tracing: every node run (which node, latency, input/output
  summary, success/failure) is logged automatically via a `@traced(...)`
  decorator — no manual logging calls scattered through the agent logic
- ✅ Dual-scorer evaluation harness: a labeled dataset (4 examples, including
  a deliberately clean one for false-positive testing) is scored by both a
  cheap keyword matcher and a separate LLM-as-judge call. When they agree,
  that's the verdict; when they disagree, it escalates to a human instead of
  silently trusting either one. Results persist to Postgres for the deploy
  gate to compare against later.
- ⏳ The eval-gated deploy mechanism (the centerpiece)
- ⏳ Prompt-injection guardrail on the Security Reviewer (queued — natural
  fit given it reviews untrusted code, deliberately sequenced after tracing/eval)
- ⏳ Langfuse instrumentation, Streamlit demo dashboard, public deployment

## Architecture

```text
                    Code submitted
                           ↓
        ┌──────────────────┴──────────────────┐
        ↓                                      ↓
  Security Reviewer                   Test Coverage Analyst
        │                                 (LLM agent,
        ├─ retrieve similar             runs in parallel)
        │  patterns (pgvector)                 │
        ↓                                      ↓
     (LLM agent, grounded                      │
      in retrieved context)                    │
        ↓                                      ↓
        └──────────────────┬──────────────────┘
                           ↓
                 Aggregator (deterministic
                  merge, no extra LLM call)
                           ↓
                  Combined review output
```

The two specialist agents have no dependency on each other — LangGraph
detects this from the graph structure (both branch from `START`, both feed
into the same downstream node) and runs them concurrently rather than
sequentially.

## Tech stack

- **LangGraph** — multi-agent orchestration
- **Gemini** (`langchain-google-genai`), specifically `gemini-3.5-flash-lite`
  — pinned to a specific numbered version (not a floating "latest" alias),
  so future eval-score changes can be attributed to actual code changes
  rather than a silent model swap. Running on the `-lite` tier deliberately:
  the full `flash` tier's free quota is a hard 20 requests/DAY (not per-
  minute), discovered mid-development when the eval harness's several
  calls-per-example exhausted it; `-lite` has independent, more generous
  quota with identical structured-output behavior
- **PostgreSQL + pgvector** — the vector store for the security knowledge
  base. Chosen deliberately over a standalone library like FAISS: this
  project already needs Postgres for trace storage, and pgvector means one
  database does both jobs instead of running two separate stateful systems
- **Pydantic** — structured output validation for every agent response
- Langfuse, Streamlit, Docker (app container) — planned, not yet wired in

## Running it locally

```bash
python -m venv .venv
source .venv/Scripts/activate   # or .venv\Scripts\Activate.ps1 on Windows
pip install -r requirements.txt

cp .env.example .env
# then add your own free Gemini API key from aistudio.google.com to .env,
# plus a DATABASE_URL if running the knowledge base — see docker-compose.yml

docker compose up -d              # starts pgvector-enabled Postgres
python agents/knowledge_base.py   # creates the knowledge-base schema and seeds it once
python try_reviewer.py            # agent_traces table auto-creates on first import
python -m eval.harness            # runs the labeled eval set, prints + persists a score
```

## Why this project

Most AI-agent portfolios demonstrate "an agent that does X." This one is
built to demonstrate the layers most of those skip: is the agent's
reasoning grounded in something concrete, or just vibes? And how do you
know a change to an agent's prompts or logic made it *better*, not worse,
before it ships? That second question is what the eval-gate mechanism (in
progress) answers.
