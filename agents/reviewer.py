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

from agents.schemas import AggregatedReview, ReviewResult

load_dotenv()


class ReviewState(TypedDict):
    code: str
    security_result: Optional[ReviewResult]
    test_coverage_result: Optional[ReviewResult]
    final_review: Optional[AggregatedReview]


llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash")
structured_llm = llm.with_structured_output(ReviewResult)

SECURITY_PROMPT = """You are a security-focused code reviewer. Review the \
following code SPECIFICALLY for security vulnerabilities: injection attacks, \
unsafe deserialization, hardcoded secrets, missing input validation, auth/authz \
issues. Ignore style and test coverage — that is not your job. Be specific and concise.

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


def security_review_node(state: ReviewState) -> dict:
    result = structured_llm.invoke(SECURITY_PROMPT.format(code=state["code"]))
    return {"security_result": result}


def test_coverage_node(state: ReviewState) -> dict:
    result = structured_llm.invoke(TEST_COVERAGE_PROMPT.format(code=state["code"]))
    return {"test_coverage_result": result}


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
