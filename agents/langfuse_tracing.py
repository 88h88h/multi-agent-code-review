"""
Langfuse instrumentation, layered on top of the hand-built Postgres
tracing in agents/tracing.py, not replacing it -- same "vendor tool over
hand-built" pattern as everywhere else in this project (Langfuse over
hand-built tracing was always the plan, same shape as NeMo Guardrails
eventually layering over a hand-built guardrail).

CallbackHandler() reads LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY /
LANGFUSE_HOST from the environment automatically (verified empirically
against the real langfuse 4.x API -- its constructor takes no required
args). Passing this handler into run_review()'s graph.invoke() call
(agents/graph.py) is the only integration point; nothing else in the
graph/specialists/tracing code needs to know Langfuse exists.
"""

from dotenv import load_dotenv
from langfuse.langchain import CallbackHandler

load_dotenv()

langfuse_handler = CallbackHandler()
