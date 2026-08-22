# Self-Guarding Multi-Agent Code Review System

A multi-agent code review system built to demonstrate four specific
engineering disciplines that most agent projects skip: **orchestration**,
**retrieval-grounded reasoning**, **evaluation**, and **deployment
discipline**.

The core idea: *bring CI/CD regression discipline to a multi-agent system.*
A new agent version can't ship unless it scores at or above the previous
version on a labeled evaluation set, the same discipline a test suite
enforces on a normal codebase, applied to agent behavior instead.

## See it in action

**[Try the live dashboard](https://multi-agent-code-review-dashboard.onrender.com)**:
paste any Python code and get a real multi-agent review back, no setup
required. This calls a real AWS Lambda deployment (Terraform-provisioned,
`ap-south-1`) backed by real Gemini calls and a real Neon Postgres, not a
mock.

Prefer static proof? Here's a real review the system posted on a real PR:
**[PR #1: the actual multi-agent review comment](https://github.com/88h88h/multi-agent-code-review/pull/1#issuecomment-5359526439)**.
It correctly found zero security issues, flagged a genuinely untested error
branch using real `pytest --cov` data (not a guess), and caught a real
style issue, then only posted after an explicit human-approval step, not
automatically. See "GitHub PR integration" below for how it works.

## Status: actively in progress

This is a real, incrementally-built system, not a finished showcase; commit
history reflects actual development, not a single dump.

### Done
- ✅ Multi-agent orchestration: a Security Reviewer and a Test Coverage
  Analyst run **in parallel** (LangGraph fan-out/fan-in), an aggregator
  combines their findings
- ✅ RAG-grounded security review: the Security Reviewer retrieves similar
  known vulnerability patterns from a pgvector-backed knowledge base before
  judging new code, instead of reasoning from parametric knowledge alone
- ✅ Postgres-backed tracing: every node run (which node, latency, input/output
  summary, success/failure) is logged automatically via a `@traced(...)`
  decorator: no manual logging calls scattered through the agent logic
- ✅ Dual-scorer evaluation harness: a labeled dataset (4 examples, including
  a deliberately clean one for false-positive testing) is scored by both a
  cheap keyword matcher and a separate LLM-as-judge call. When they agree,
  that's the verdict; when they disagree, it escalates to a human instead of
  silently trusting either one. Results persist to Postgres for the deploy
  gate to compare against later.
- ✅ **Eval-gated deploy mechanism** (the centerpiece): every deployment
  candidate is identified by its exact git commit hash, run through the
  eval harness, and compared against the current approved baseline stored
  in Postgres. Meets or beats the baseline → approved, becomes the new
  baseline. Regresses → blocked, non-zero exit, nothing ships. Verified
  both directions for real: a clean run approved as the first baseline at
  100%, then a deliberately regressed candidate (security prompt told to
  ignore SQL injection, committed on a throwaway branch, never merged) was
  correctly blocked at 75% against that same baseline.
- ✅ **Tool calling**: the Security Reviewer runs `bandit` (real static
  analysis) directly against the submitted code before reasoning about it:
  genuine agentic behavior, not just an LLM reasoning over pasted text.
  Bandit's code-specific findings are weighted alongside the RAG-retrieved
  general patterns, and the LLM is told explicitly to trust the concrete
  tool output more while still applying its own judgment. This was the
  first genuine (non-synthetic) run through the deploy gate: approved at
  100%, unchanged score but visibly more grounded findings, baseline moved
  to the real commit.
- ✅ **A real supervisor with dynamic routing**: a 3rd specialist (Style
  Reviewer, backed by `flake8`) was added specifically to make this
  meaningful, since routing between "always run both of 2" isn't a real
  decision. The supervisor reasons about the submitted code and decides
  which specialists actually apply, via LangGraph's conditional edges
  (dynamic fan-out, not the static `add_edge` used everywhere else in this
  project). Deliberately conservative: verified on a trivial pure function
  that the supervisor correctly skipped Security (no user input/IO
  surface) while still running Test Coverage and Style: proof the routing
  is genuinely dynamic, not just always running everything regardless.
- ✅ **LLD/HLD hardening pass**: a self-review of the codebase against
  SOLID principles and system-design fundamentals surfaced two honest,
  real gaps, both fixed. `agents/reviewer.py` had accumulated graph
  wiring + all prompts + all node functions into one file (an SRP
  violation); split into `prompts.py` (templates), `specialists.py` (a
  data-driven specialist registry + a generic node builder), `llm.py`
  (shared client), and `graph.py` (just the wiring). Adding a specialist
  used to mean editing 3 existing places (an Open/Closed violation);
  now it means adding one registry entry. The same registry refactor also
  enabled genuine **graceful degradation**: each specialist's execution is
  isolated, so one LLM call failing no longer discards results from
  specialists that succeeded, verified by deliberately forcing a real
  failure and confirming the other two specialists still completed
  normally.

### Done, continued
- ✅ **DSPy prompt optimization**: built a real optimization pipeline
  (`eval/dspy_optimize.py`) against the Security Reviewer's instruction:
  a DSPy `Signature`, a metric adapted from `eval/scorers.py`, a trainset
  built from the labeled eval set, run through both `BootstrapFewShot` and
  `MIPROv2`. The eval set was deliberately expanded with two vulnerability
  classes (SSRF, path traversal) absent from the hand-written instruction
  text, specifically to give the optimizer real room to find and fix a
  gap. Honest result: it didn't find one. `gemini-3.5-flash-lite` scored
  6/6 unoptimized, and `MIPROv2`'s own trial search (after proposing and
  testing several more elaborate instruction rewrites) converged back on
  the original hand-written instruction as the best-scoring candidate. No
  change was made to `SECURITY_PROMPT`, because there was no winning
  candidate to splice in. Kept and documented as a legitimate outcome
  rather than forcing a change: the pipeline is real, working, and proven
  end-to-end against the same deploy-gate discipline as everything else in
  this project; this run validated the existing prompt instead of
  replacing it. Also surfaced a real operational constraint along the way:
  free-tier rate limits (15 req/min) corrupted several trials mid-search,
  a genuine limitation of running search-based optimizers against a free
  API tier, not a quality signal.

- ✅ **GitHub PR integration**: `review_pr.py` + `agents/github_tools.py`
  call the real GitHub REST API directly (no wrapper SDK): fetch a real
  PR's changed files, extract each file's added lines, run them through
  the existing multi-agent pipeline, and post the findings as an actual
  PR comment, gated behind an explicit y/n confirmation, nothing posts
  automatically. Verified end-to-end against a real PR
  ([#1](https://github.com/88h88h/multi-agent-code-review/pull/1)) opened
  against this repo's own `demo/` branch via the same API.
- ✅ **Real test-coverage tooling, bundled into the same phase**: the
  Test Coverage specialist's tool-calling gap (deferred back when it was
  first built, since the eval snippets had no accompanying tests) is
  closed now that a real PR provides a real module *and* its real test
  file side by side. `agents/tools.py`'s `run_pytest_coverage` runs actual
  `pytest --cov`, and its output gets appended into what `run_review()`
  reviews for that file: genuine tool calling, wired at the PR-review
  layer rather than forced into the snippet-only `context_providers`
  abstraction the other specialists use (documented as a deliberate
  architectural note, not a hidden inconsistency). Verified on a demo
  module with a real, deliberate coverage gap (an untested
  `ValueError` branch): the specialist correctly flagged it as a HIGH
  finding using the real coverage data, not a guess.

- ✅ **AWS Lambda deployment**: `api.py` (FastAPI) deployed for real via
  Terraform (`terraform/`, chosen over AWS SAM for being the cloud-agnostic,
  industry-standard IaC tool rather than an AWS-specific one): a real
  `terraform apply` provisioned Lambda + an HTTP API Gateway + IAM role (8
  resources), and Postgres migrated to a real Neon project (pooled
  connection, since Lambda can't reach a locally-hosted database, same
  schema as local: traces, eval runs, deployments, the pgvector knowledge
  base). Verified against the live endpoint, not just locally: real Gemini
  calls from inside Lambda, real findings returned (SQL injection, missing
  tests, style issues, all correctly caught), auth enforced via the
  `X-API-Key` header. Hit and fixed a real cross-platform bug along the
  way: building the deployment package on Windows installed Windows
  binary wheels for compiled dependencies (`pydantic_core`), which Lambda's
  Linux runtime couldn't load (`No module named 'pydantic_core._pydantic_core'`
  in the real CloudWatch logs); fixed by forcing `pip install --platform
  manylinux2014_x86_64 --only-binary=:all:` regardless of host OS.
- ✅ **Streamlit dashboard, deployed to Render**: `dashboard/app.py`
  deployed via a Render Blueprint (`render.yaml`), pointed at the live
  Lambda endpoint. Verified with a real end-to-end test in the browser,
  not just a health check: pasted real code, got back correct findings
  (SQL injection, missing test coverage, a real style issue) from the
  live production pipeline. This is the project's actual public,
  zero-setup demo surface: see "See it in action" above.

- ✅ **Token/cost tracking per agent step**: every structured-output call
  now uses `include_raw=True`, exposing real token usage from the raw
  `AIMessage` (verified empirically, not assumed from docs). A
  `ContextVar` (`agents/tracing.py`) carries usage from
  `invoke_structured()` up to the `@traced` decorator, safe across
  LangGraph's concurrent node execution (a plain module-level variable
  would leak one node's count into another's). `agent_traces` gained
  `input_tokens`/`output_tokens` columns; nodes with no LLM call (the
  aggregator) correctly log `NULL`, not a stale value. `python -m
  agents.tracing` prints a real per-node cost report from actual recorded
  usage. Cost itself is computed on demand from stored token counts, not
  persisted, so a pricing correction later doesn't require touching
  historical data.

- ✅ **Langfuse instrumentation, layered on top of the hand-built Postgres
  tracing**: `agents/langfuse_tracing.py`'s `CallbackHandler` is passed
  into `run_review()`'s `graph.invoke()` call as the only integration
  point; nothing else in the graph/specialists/tracing code needs to know
  Langfuse exists. Purely additive, not a replacement: `@traced`'s
  Postgres rows are untouched. Verified for real, not just "no errors
  thrown": `client.auth_check()` returned `True` against the live Langfuse
  Cloud project, and a real trace was queried back via Langfuse's own API
  immediately after a review ran, confirming the data genuinely landed
  server-side.

- ✅ **Prompt-injection guardrail + PII detection**: a new `guardrail_node`
  (`agents/guardrails.py`) runs first in the graph, before the supervisor
  even sees the code. Injection detection is a real control: a match
  blocks the whole review (`blocked: true`, no specialists run at all,
  verified: `security_findings` came back `None`, not just empty) instead
  of continuing anyway. PII detection is informational and never blocks,
  but deliberately never carries the actual matched value into a
  `Finding` either, only its type and line number, since echoing the real
  value would mean it gets written into `agent_traces` and sent to
  Langfuse, defeating the point of catching it. Hand-built first,
  deliberately: NeMo Guardrails is the planned vendor layer on top later,
  same pattern Langfuse itself just followed over hand-built tracing.
  Approved through the real deploy gate at 100%, unchanged score.

### Core build complete: remaining items below are deliberate extensions, not blockers

### Deferred, not dropped
- Chain-of-thought prompting for the specialists (tried once, reverted:
  see the cheatsheet for why)
- NeMo Guardrails layered on top of the hand-built prompt-injection/PII
  checks above

## Architecture

```text
                    Code submitted
                           ↓
              Guardrail (hand-built, no LLM)
              injection match → BLOCK, stop here
              PII match → informational finding,
                    continue either way
                           ↓
                    Supervisor (LLM)
              decides which specialists
              actually apply, conservative
              by design, skips only when
              confident a specialist doesn't
                        fit
                           ↓
        (dynamic subset, via conditional edges)
        ┌───────────────┬───────────────────┐
        ↓                ↓                    ↓
  Security          Test Coverage          Style Reviewer
  Reviewer          Analyst (LLM)          (LLM agent +
  (LLM + RAG +       agent)                 flake8 tool)
  bandit tool)
        ↓                ↓                    ↓
        └───────────────┬───────────────────┘
                           ↓
                 Aggregator (deterministic
                  merge, no extra LLM call,
                  handles any specialist
                  having been skipped)
                           ↓
                  Combined review output
```

Whichever specialists the supervisor selects still have no dependency on
each other: LangGraph runs that subset concurrently, same fan-out
mechanism as before, just decided dynamically per-request instead of
always being the full static set.

## Tech stack

- **LangGraph**: multi-agent orchestration
- **Gemini** (`langchain-google-genai`), specifically `gemini-3.5-flash-lite`,
  pinned to a specific numbered version (not a floating "latest" alias),
  so future eval-score changes can be attributed to actual code changes
  rather than a silent model swap. Running on the `-lite` tier deliberately:
  the full `flash` tier's free quota is a hard 20 requests/DAY (not per-
  minute), discovered mid-development when the eval harness's several
  calls-per-example exhausted it; `-lite` has independent, more generous
  quota with identical structured-output behavior
- **PostgreSQL + pgvector**: the vector store for the security knowledge
  base. Chosen deliberately over a standalone library like FAISS: this
  project already needs Postgres for trace storage, and pgvector means one
  database does both jobs instead of running two separate stateful systems
- **Pydantic**: structured output validation for every agent response
- **bandit**: real static analysis the Security Reviewer calls directly
  (genuine tool calling, not just LLM reasoning over text). Only parses the
  AST, never executes the reviewed code; no sandboxing needed
- **flake8**: real style/convention linting the Style Reviewer calls
  directly, restricted to pycodestyle checks (`--select=E,W`) since
  pyflakes' undefined-name/unused-import checks fire constantly on
  isolated snippets that reference names defined elsewhere in a real
  codebase
- **DSPy**: programmatic prompt optimization (`Signature` + `Predict` +
  `BootstrapFewShot`/`MIPROv2`) against the eval harness's own scorers,
  as an alternative to hand-editing prompt strings: see `eval/dspy_optimize.py`
- **GitHub REST API**: called directly (no wrapper SDK) to fetch a real
  PR's changed files and post review findings as a real comment, gated
  behind human approval: see `review_pr.py` + `agents/github_tools.py`
- **pytest-cov**: real coverage tool calling for the Test Coverage
  specialist once a PR provides real tests to run, not simulated data
- **FastAPI + Mangum + AWS Lambda + API Gateway**: `api.py` deployed for
  real via Terraform; Mangum adapts API Gateway's event/context shape to
  the same ASGI app used for local dev, no code fork between the two
- **Terraform**: cloud-agnostic, industry-standard IaC over the
  AWS-specific SAM; provisions Lambda + HTTP API Gateway + IAM role
- **Neon**: serverless Postgres for the deployed environment (pooled
  connection), migrated from local Docker Postgres for local dev only
- **Streamlit**: `dashboard/app.py`, a thin client for `api.py`'s
  `/review` endpoint, deployed to Render via a Blueprint (`render.yaml`)
- **Langfuse**: `agents/langfuse_tracing.py`, layered on top of the
  hand-built Postgres tracing via a single `CallbackHandler` passed into
  `graph.invoke()`

## Running it locally

```bash
python -m venv .venv
source .venv/Scripts/activate   # or .venv\Scripts\Activate.ps1 on Windows
pip install -r requirements.txt

cp .env.example .env
# then add your own free Gemini API key from aistudio.google.com to .env,
# plus a DATABASE_URL if running the knowledge base: see docker-compose.yml.
# For review_pr.py, also add GITHUB_TOKEN: a fine-grained personal access
# token scoped to just this repo, with Pull requests (read/write) and
# Contents (read/write) permissions. For Langfuse tracing, add
# LANGFUSE_PUBLIC_KEY/LANGFUSE_SECRET_KEY/LANGFUSE_HOST from a free
# project at cloud.langfuse.com.

docker compose up -d              # starts pgvector-enabled Postgres
python agents/knowledge_base.py   # creates the knowledge-base schema and seeds it once
python try_reviewer.py            # agent_traces table auto-creates on first import
python -m eval.harness            # runs the labeled eval set, prints + persists a score
python -m eval.deploy_gate        # runs the eval-gate: approve or block vs. the current baseline
python review_pr.py <pr_number>   # reviews a real PR's diff, asks before posting a comment
```

## Why this project

Most AI-agent portfolios demonstrate "an agent that does X." This one is
built to demonstrate the layers most of those skip: is the agent's
reasoning grounded in something concrete, or just vibes? And how do you
know a change to an agent's prompts or logic made it *better*, not worse,
before it ships? That second question is what the eval-gate mechanism
answers: verified against both a clean deployment and a deliberately
broken one.
