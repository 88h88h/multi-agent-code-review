"""
Retry-with-backoff for LLM calls that hit transient errors: most commonly
the free-tier rate limit (as low as 5 requests/minute on some models),
which showed up for real while testing the eval harness: it fires several
LLM calls in quick succession (security + test-coverage + RAG embedding +
judge, per example). LangChain's own internal retry (visible as `tenacity`
frames in a raw traceback) didn't wait long enough on its own, so this adds
an outer retry with longer, growing backoff specifically for that case.
"""

import functools
import time

from google.genai.errors import ClientError

from agents.tracing import token_usage


def with_retry(max_attempts: int = 4, initial_delay: float = 10.0):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            delay = initial_delay
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except ClientError:
                    if attempt == max_attempts:
                        raise
                    print(f"  (rate limited, retrying in {delay:.0f}s, attempt {attempt}/{max_attempts})")
                    time.sleep(delay)
                    delay *= 2
        return wrapper
    return decorator


@with_retry()
def invoke_structured(model, prompt):
    """
    Call a structured-output LLM with rate-limit retry built in.

    If `model` was built with `.with_structured_output(Schema, include_raw=True)`,
    the return shape is a dict ({"raw": AIMessage, "parsed": Schema,
    "parsing_error": ...}) instead of the schema object directly -- that
    raw AIMessage carries real token usage, which gets stashed in
    agents.tracing's token_usage ContextVar for @traced to pick up.
    Callers still just get back the parsed object either way, same
    contract regardless of whether include_raw was used.
    """
    result = model.invoke(prompt)
    if isinstance(result, dict) and "parsed" in result:
        if result.get("parsing_error"):
            raise result["parsing_error"]
        usage = getattr(result["raw"], "usage_metadata", None) or {}
        token_usage.set({
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
        })
        return result["parsed"]
    return result
