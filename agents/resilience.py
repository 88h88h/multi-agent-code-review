"""
Retry-with-backoff for LLM calls that hit transient errors — most commonly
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
                    print(f"  (rate limited — retrying in {delay:.0f}s, attempt {attempt}/{max_attempts})")
                    time.sleep(delay)
                    delay *= 2
        return wrapper
    return decorator


@with_retry()
def invoke_structured(model, prompt):
    """Call a structured-output LLM with rate-limit retry built in."""
    return model.invoke(prompt)
