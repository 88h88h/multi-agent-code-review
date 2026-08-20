"""
Multi-agent code review graph: two specialist agents run in PARALLEL, then
an aggregator combines their findings.

Fan-out / fan-in: START has edges to BOTH specialist nodes, and both
specialist nodes have edges INTO the same aggregate node. There's no edge
directly connecting the two specialists to each other, so LangGraph runs
them concurrently — the aggregator only starts once BOTH have finished.
Same idea as asyncio.gather() from 02_async_await.py: independent work
happening at the same time, just expressed as graph shape instead of an
explicit gather() call.
"""

from typing import Optional, TypedDict

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph

from agents.knowledge_base import retrieve_similar_patterns
from agents.resilience import invoke_structured
from agents.schemas import AggregatedReview, ReviewResult
from agents.tools import format_bandit_findings, run_bandit_scan
from agents.tracing import traced

load_dotenv()


class ReviewState(TypedDict):
    code: str
    security_result: Optional[ReviewResult]
    test_coverage_result: Optional[ReviewResult]
    final_review: Optional[AggregatedReview]


llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite")
# Switched from gemini-3.5-flash after hitting its free-tier quota mid-
# development: 20 requests/DAY, not per-minute — retry-with-backoff can't
# fix a daily cap. The lite tier has independent, more generous quota and
# verified structured-output parsing works identically. Still a specific
# numbered version, not a "-latest" alias — the eval-gate reasoning still
# applies.
structured_llm = llm.with_structured_output(ReviewResult)

SECURITY_PROMPT = """You are a security-focused code reviewer. Review the \
following code SPECIFICALLY for security vulnerabilities: injection attacks, \
unsafe deserialization, hardcoded secrets, missing input validation, auth/authz \
issues. Ignore style and test coverage — that is not your job. Be specific and concise.

For reference, here are known vulnerability patterns retrieved as potentially \
relevant to this code (use them as grounding context, not as a checklist to \
force-fit — they may or may not actually apply):
{retrieved_context}

A static analysis tool (bandit) was also run directly against this code. \
Its findings are concrete and code-specific — weigh them more heavily than \
the general patterns above, but use your own judgment; bandit can have \
false positives too:
{bandit_findings}

Code:
{code}
"""

TEST_COVERAGE_PROMPT = """You are a test-coverage-focused code reviewer. Review \
the following code SPECIFICALLY for missing test coverage: untested edge cases, \
missing error-path tests, functions with no apparent tests at all. Ignore security \
and style — that is not your job. Be specific and concise.

Code:
{code}
"""


@traced("security_review")
def security_review_node(state: ReviewState) -> dict:
    # RAG step: retrieve known vulnerability patterns similar to this code
    # from the pgvector-backed knowledge base, BEFORE asking the LLM to
    # judge it. This is the actual retrieval-then-generate mechanism —
    # not just "a vector DB exists somewhere in the project."
    patterns = retrieve_similar_patterns(state["code"])
    retrieved_context = "\n".join(f"- {p['title']}: {p['description']}" for p in patterns)

    # Tool-calling step: run a REAL static analyzer against this specific
    # code, not just reasoning over it as text. Always-run for now (not an
    # agent-decided call) — same "retrieve first, reason second" shape as
    # the RAG step above, just with a tool instead of a vector search.
    bandit_findings = format_bandit_findings(run_bandit_scan(state["code"]))

    prompt = SECURITY_PROMPT.format(
        code=state["code"],
        retrieved_context=retrieved_context,
        bandit_findings=bandit_findings,
    )
    result = invoke_structured(structured_llm, prompt)
    return {"security_result": result}


@traced("test_coverage_review")
def test_coverage_node(state: ReviewState) -> dict:
    result = invoke_structured(structured_llm, TEST_COVERAGE_PROMPT.format(code=state["code"]))
    return {"test_coverage_result": result}


@traced("aggregate")
def aggregate_node(state: ReviewState) -> dict:
    # Plain Python merge, not another LLM call — fewer moving parts, fully
    # deterministic, and one fewer API call while everything else settles.
    security = state["security_result"]
    coverage = state["test_coverage_result"]
    final = AggregatedReview(
        security_findings=security.findings,
        test_coverage_findings=coverage.findings,
        overall_summary=f"Security: {security.summary} | Test coverage: {coverage.summary}",
    )
    return {"final_review": final}


graph_builder = StateGraph(ReviewState)
graph_builder.add_node("security_review", security_review_node)
graph_builder.add_node("test_coverage_review", test_coverage_node)
graph_builder.add_node("aggregate", aggregate_node)

graph_builder.add_edge(START, "security_review")
graph_builder.add_edge(START, "test_coverage_review")
graph_builder.add_edge("security_review", "aggregate")
graph_builder.add_edge("test_coverage_review", "aggregate")
graph_builder.add_edge("aggregate", END)

graph = graph_builder.compile()


def run_review(code: str) -> AggregatedReview:
    final_state = graph.invoke({
        "code": code,
        "security_result": None,
        "test_coverage_result": None,
        "final_review": None,
    })
    return final_state["final_review"]
