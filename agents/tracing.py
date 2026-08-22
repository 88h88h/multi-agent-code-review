"""
Postgres-backed tracing for agent nodes.

Same decorator pattern as @log_calls from Day 1: the wrapper runs the
real function and adds behavior around it. Here, instead of printing,
it writes a row to Postgres recording what ran, how long it took, and
what it produced. This is the "observability" half of the eval-gate
story: before you can score whether an agent version got better or worse,
you need a record of what it actually did.

Difference from @log_calls: `traced` takes an argument (which node this
is), so it can't BE the decorator directly: it has to be a function that
RETURNS a decorator. `@traced("security_review")` runs `traced("security_review")`
first (returning the actual decorator), then applies that decorator to
the function below it. One more layer than @log_calls, same idea.
"""

import functools
import os
import time
from contextvars import ContextVar
from datetime import datetime, timezone

import psycopg
from dotenv import load_dotenv

load_dotenv()

# Set by agents/resilience.py's invoke_structured() right after a
# structured-output call that was built with include_raw=True, read here
# by traced()'s wrapper right after the wrapped node function returns. A
# ContextVar rather than a plain module-level variable because LangGraph
# runs specialist nodes concurrently -- a shared global would let one
# node's token count leak into another's trace row.
token_usage: ContextVar[dict | None] = ContextVar("token_usage", default=None)


def get_connection() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"])


def init_traces_schema() -> None:
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agent_traces (
                id SERIAL PRIMARY KEY,
                node_name TEXT NOT NULL,
                started_at TIMESTAMPTZ NOT NULL,
                latency_ms INTEGER NOT NULL,
                input_summary TEXT,
                output_summary TEXT,
                success BOOLEAN NOT NULL,
                error_message TEXT
            )
        """)
        # ALTER ... ADD COLUMN IF NOT EXISTS: idempotent migration for
        # tables that already existed before token tracking was added
        # (both local Docker Postgres and the deployed Neon database).
        conn.execute("ALTER TABLE agent_traces ADD COLUMN IF NOT EXISTS input_tokens INTEGER")
        conn.execute("ALTER TABLE agent_traces ADD COLUMN IF NOT EXISTS output_tokens INTEGER")


# CREATE TABLE IF NOT EXISTS is idempotent: safe to run every time this
# module is imported, so tracing "just works" without a separate manual
# setup step (same spirit as notes_api/main.py's lifespan create_all()).
init_traces_schema()


def _summarize(value, max_len: int = 500) -> str:
    text = str(value)
    return text if len(text) <= max_len else text[:max_len] + "...(truncated)"


def traced(node_name: str):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(state):
            started_at = datetime.now(timezone.utc)
            start = time.perf_counter()
            token_usage.set(None)  # reset: a node with no LLM call (e.g. aggregate_node) should log no tokens, not a stale value from a previous node
            try:
                result = func(state)
                latency_ms = int((time.perf_counter() - start) * 1000)
                _log_trace(node_name, started_at, latency_ms, state, result, success=True, usage=token_usage.get())
                return result
            except Exception as e:
                latency_ms = int((time.perf_counter() - start) * 1000)
                _log_trace(node_name, started_at, latency_ms, state, None, success=False, error=str(e), usage=token_usage.get())
                raise
        return wrapper
    return decorator


def _log_trace(node_name, started_at, latency_ms, input_state, output, success, error=None, usage=None) -> None:
    usage = usage or {}
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO agent_traces
                (node_name, started_at, latency_ms, input_summary, output_summary, success, error_message, input_tokens, output_tokens)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                node_name,
                started_at,
                latency_ms,
                _summarize(input_state),
                _summarize(output),
                success,
                error,
                usage.get("input_tokens"),
                usage.get("output_tokens"),
            ),
        )


# $/million tokens for gemini-3.5-flash-lite, checked against current
# pricing pages as of 2026-08 -- sources disagreed ($0.30/$2.50 vs
# $0.15/$1.25 per million), so this is a best-available point-in-time
# estimate, not a guaranteed-accurate figure. Deliberately NOT stored in
# agent_traces itself: raw token counts are the durable ground truth,
# cost is a derived interpretation computed on demand so a pricing
# correction later doesn't require touching historical data.
_INPUT_COST_PER_MILLION = 0.30
_OUTPUT_COST_PER_MILLION = 2.50


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens / 1_000_000) * _INPUT_COST_PER_MILLION + (output_tokens / 1_000_000) * _OUTPUT_COST_PER_MILLION


def cost_report() -> None:
    """Total tokens/cost per node, summed across every trace ever recorded."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT node_name, COUNT(*) AS calls,
                   COALESCE(SUM(input_tokens), 0) AS total_input,
                   COALESCE(SUM(output_tokens), 0) AS total_output
            FROM agent_traces
            WHERE input_tokens IS NOT NULL
            GROUP BY node_name
            ORDER BY node_name
        """).fetchall()

    grand_total = 0.0
    for node_name, calls, total_input, total_output in rows:
        cost = estimate_cost_usd(total_input, total_output)
        grand_total += cost
        print(f"{node_name:24s} {calls:4d} calls  {total_input:7d} in / {total_output:7d} out tokens  ~${cost:.5f}")
    print(f"\nEstimated total: ~${grand_total:.5f}")


if __name__ == "__main__":
    cost_report()
