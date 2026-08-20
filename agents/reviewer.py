"""
Multi-agent code review graph: a supervisor decides which specialists are
relevant, the chosen ones run in PARALLEL, then an aggregator combines
whatever findings came back.

Fan-out / fan-in, dynamic version: `add_conditional_edges` replaces the
static `add_edge(START, ...)` calls this graph used to have. The supervisor
node runs first, and its ROUTING DECISION (not a hardcoded graph shape)
determines which subset of {security_review, test_coverage_review,
style_review} actually run this time — could be all three, could be one.
Whichever subset gets scheduled still runs concurrently and still funnels
into the same aggregate node, same underlying mechanism as before.
"""

from typing import Optional, TypedDict

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph

from agents.knowledge_base import retrieve_similar_patterns
from agents.resilience import invoke_structured
from agents.schemas import AggregatedReview, ReviewResult, RoutingDecision
from agents.tools import (
    format_bandit_findings,
    format_flake8_findings,
    run_bandit_scan,
    run_flake8_scan,
)
from agents.tracing import traced

load_dotenv()


class ReviewState(TypedDict):
    code: str
    routing_decision: Optional[RoutingDecision]
    security_result: Optional[ReviewResult]
    test_coverage_result: Optional[ReviewResult]
    style_result: Optional[ReviewResult]
    final_review: Optional[AggregatedReview]


llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite")
# Switched from gemini-3.5-flash after hitting its free-tier quota mid-
# development: 20 requests/DAY, not per-minute — retry-with-backoff can't
# fix a daily cap. The lite tier has independent, more generous quota and
# verified structured-output parsing works identically. Still a specific
# numbered version, not a "-latest" alias — the eval-gate reasoning still
# applies.
structured_llm = llm.with_structured_output(ReviewResult)
structured_router = llm.with_structured_output(RoutingDecision)

SUPERVISOR_PROMPT = """You are a routing supervisor for a code review system \
with three specialists available: Security, Test Coverage, and Style.

Decide which specialists should review the following code. Be CONSERVATIVE:
if you are not confident a specialist is irrelevant, INCLUDE it anyway —
skipping a relevant reviewer is a worse failure than running an unnecessary
one. In practice this means:
- Skip Security only if the code has clearly no user input, I/O, external
  data, or credentials involved.
- Skip Test Coverage only for trivial code with no meaningful testable logic.
- Style applies to virtually all code — skip it only if there is no code at
  all to review.

Code:
{code}
"""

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

STYLE_PROMPT = """You are a style-and-convention-focused code reviewer. Review \
the following code SPECIFICALLY for style and convention issues: formatting, \
naming, readability. Ignore security and test coverage — that is not your job. \
Be specific and concise.

A style linter (flake8) was also run directly against this code. Its findings \
are concrete and code-specific — weigh them more heavily than your own general \
impressions, but use your own judgment; some flagged issues may be reasonable \
in context:
{flake8_findings}

Code:
{code}
"""


@traced("supervisor")
def supervisor_node(state: ReviewState) -> dict:
    prompt = SUPERVISOR_PROMPT.format(code=state["code"])
    decision = invoke_structured(structured_router, prompt)
    return {"routing_decision": decision}


def route_to_specialists(state: ReviewState) -> list[str]:
    """
    The conditional-edge routing function: reads the supervisor's decision
    from state and returns the list of node names to run next. LangGraph
    schedules exactly this subset — anything not in the returned list
    simply never runs this time, and the aggregate node only waits on
    whichever specialists actually got scheduled.
    """
    decision = state["routing_decision"]
    nodes = []
    if decision.run_security:
        nodes.append("security_review")
    if decision.run_test_coverage:
        nodes.append("test_coverage_review")
    if decision.run_style:
        nodes.append("style_review")
    return nodes


@traced("security_review")
def security_review_node(state: ReviewState) -> dict:
    # RAG step: retrieve known vulnerability patterns similar to this code
    # from the pgvector-backed knowledge base, BEFORE asking the LLM to
    # judge it. This is the actual retrieval-then-generate mechanism —
    # not just "a vector DB exists somewhere in the project."
    patterns = retrieve_similar_patterns(state["code"])
    retrieved_context = "\n".join(f"- {p['title']}: {p['description']}" for p in patterns)

    # Tool-calling step: run a REAL static analyzer against this specific
    # code, not just reasoning over it as text. Always-run once this node
    # is scheduled (not a further agent-decided call) — same "retrieve
    # first, reason second" shape as the RAG step above, just with a tool
    # instead of a vector search.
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


@traced("style_review")
def style_review_node(state: ReviewState) -> dict:
    flake8_findings = format_flake8_findings(run_flake8_scan(state["code"]))
    prompt = STYLE_PROMPT.format(code=state["code"], flake8_findings=flake8_findings)
    result = invoke_structured(structured_llm, prompt)
    return {"style_result": result}


@traced("aggregate")
def aggregate_node(state: ReviewState) -> dict:
    # Plain Python merge, not another LLM call — fewer moving parts, fully
    # deterministic, and one fewer API call while everything else settles.
    # Any of these three can now be None (the supervisor chose not to run
    # that specialist), so every access has to handle absence explicitly —
    # this is exactly why AggregatedReview's fields became Optional.
    security = state.get("security_result")
    coverage = state.get("test_coverage_result")
    style = state.get("style_result")

    summary_parts = []
    if security:
        summary_parts.append(f"Security: {security.summary}")
    if coverage:
        summary_parts.append(f"Test coverage: {coverage.summary}")
    if style:
        summary_parts.append(f"Style: {style.summary}")

    final = AggregatedReview(
        security_findings=security.findings if security else None,
        test_coverage_findings=coverage.findings if coverage else None,
        style_findings=style.findings if style else None,
        overall_summary=" | ".join(summary_parts) if summary_parts else "No specialists were run.",
    )
    return {"final_review": final}


graph_builder = StateGraph(ReviewState)
graph_builder.add_node("supervisor", supervisor_node)
graph_builder.add_node("security_review", security_review_node)
graph_builder.add_node("test_coverage_review", test_coverage_node)
graph_builder.add_node("style_review", style_review_node)
graph_builder.add_node("aggregate", aggregate_node)

graph_builder.add_edge(START, "supervisor")
graph_builder.add_conditional_edges("supervisor", route_to_specialists)
graph_builder.add_edge("security_review", "aggregate")
graph_builder.add_edge("test_coverage_review", "aggregate")
graph_builder.add_edge("style_review", "aggregate")
graph_builder.add_edge("aggregate", END)

graph = graph_builder.compile()


def run_review(code: str) -> AggregatedReview:
    final_state = graph.invoke({
        "code": code,
        "routing_decision": None,
        "security_result": None,
        "test_coverage_result": None,
        "style_result": None,
        "final_review": None,
    })
    return final_state["final_review"]
