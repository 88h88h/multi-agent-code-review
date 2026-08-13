# Self-Guarding Multi-Agent Code Review System

A multi-agent code review system built to demonstrate three specific
engineering disciplines that most agent projects skip: **orchestration**,
**evaluation**, and **deployment discipline**.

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
- ⏳ Postgres-backed tracing of every agent step (in progress)
- ⏳ Labeled evaluation harness + regression scoring
- ⏳ The eval-gated deploy mechanism (the centerpiece)
- ⏳ Langfuse instrumentation, Streamlit demo dashboard, public deployment

## Architecture

```text
                    Code submitted
                           ↓
        ┌──────────────────┴──────────────────┐
        ↓                                      ↓
  Security Reviewer                   Test Coverage Analyst
     (LLM agent,                          (LLM agent,
   runs in parallel)                     runs in parallel)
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
- **Gemini** (`langchain-google-genai`) — the underlying LLM, pinned to a
  specific numbered model version (not a floating "latest" alias), so that
  future eval-score changes can be attributed to actual code changes rather
  than a silent model swap underneath the project
- **Pydantic** — structured output validation for every agent response
- PostgreSQL, Langfuse, Streamlit, Docker — planned, not yet wired in

## Running it locally

```bash
python -m venv .venv
source .venv/Scripts/activate   # or .venv\Scripts\Activate.ps1 on Windows
pip install -r requirements.txt

cp .env.example .env
# then add your own free Gemini API key from aistudio.google.com to .env

python try_reviewer.py
```

## Why this project

Most AI-agent portfolios demonstrate "an agent that does X." This one is
built to demonstrate the layer most of those skip: how do you know a change
to an agent's prompts or logic made it *better*, not worse, before it ships?
That's the question the eval-gate mechanism (in progress) answers.
