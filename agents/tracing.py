"""
Postgres-backed tracing for agent nodes.

Same decorator pattern as @log_calls from Day 1 — the wrapper runs the
real function and adds behavior around it. Here, instead of printing,
it writes a row to Postgres recording what ran, how long it took, and
what it produced. This is the "observability" half of the eval-gate
story: before you can score whether an agent version got better or worse,
you need a record of what it actually did.

Difference from @log_calls: `traced` takes an argument (which node this
is), so it can't BE the decorator directly — it has to be a function that
RETURNS a decorator. `@traced("security_review")` runs `traced("security_review")`
first (returning the actual decorator), then applies that decorator to
the function below it. One more layer than @log_calls, same idea.
"""

import functools
import os
import time
from datetime import datetime, timezone

import psycopg
from dotenv import load_dotenv

load_dotenv()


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


# CREATE TABLE IF NOT EXISTS is idempotent — safe to run every time this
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
            try:
                result = func(state)
                latency_ms = int((time.perf_counter() - start) * 1000)
                _log_trace(node_name, started_at, latency_ms, state, result, success=True)
                return result
            except Exception as e:
                latency_ms = int((time.perf_counter() - start) * 1000)
                _log_trace(node_name, started_at, latency_ms, state, None, success=False, error=str(e))
                raise
        return wrapper
    return decorator


def _log_trace(node_name, started_at, latency_ms, input_state, output, success, error=None) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO agent_traces
                (node_name, started_at, latency_ms, input_summary, output_summary, success, error_message)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                node_name,
                started_at,
                latency_ms,
                _summarize(input_state),
                _summarize(output),
                success,
                error,
            ),
        )
