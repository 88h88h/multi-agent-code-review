"""
The graph itself: state shape, supervisor, router, aggregator, wiring.

Split out of the old reviewer.py, alongside agents/prompts.py and
agents/specialists.py, this file owns exactly one thing now: how the
pieces connect, not what any individual piece does internally.

One honest remaining coupling, worth stating directly rather than
pretending the registry erased it: ReviewState (below) and
AggregatedReview (schemas.py) still need an explicit field added when a
new specialist is added: Pydantic and TypedDict both need named fields
for type safety, and making THOSE fully dynamic would trade away real
type-checking value for a small amount of registry purity. The part that
genuinely got fixed is the LOGIC: the supervisor's prompt, the router, and
the aggregator's loop all read from SPECIALISTS automatically now, with
no code changes required there.
"""

from typing import Optional, TypedDict

from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph

from agents.guardrails import detect_injection, detect_pii
from agents.langfuse_tracing import langfuse_handler
from agents.llm import llm
from agents.prompts import SUPERVISOR_PROMPT_TEMPLATE
from agents.resilience import invoke_structured
from agents.schemas import AggregatedReview, Finding, ReviewResult, RoutingDecision, Severity
from agents.specialists import SPECIALISTS, make_specialist_node
from agents.tracing import traced

load_dotenv()

structured_router = llm.with_structured_output(RoutingDecision, include_raw=True)  # include_raw: exposes real token usage for tracing, see agents/resilience.py


class ReviewState(TypedDict):
    code: str
    blocked: Optional[bool]
    block_reason: Optional[str]
    pii_findings: Optional[list[Finding]]
    routing_decision: Optional[RoutingDecision]
    security_result: Optional[ReviewResult]
    test_coverage_result: Optional[ReviewResult]
    style_result: Optional[ReviewResult]
    final_review: Optional[AggregatedReview]


@traced("guardrail")
def guardrail_node(state: ReviewState) -> dict:
    """
    Runs first, before the supervisor even sees the code. Injection
    detection is a real control -- a match blocks the whole review, since
    letting a detected manipulation attempt reach the LLM anyway defeats
    the point. PII detection is informational and never blocks; see
    agents/guardrails.py for why it also never carries the actual matched
    value into the finding.
    """
    code = state["code"]

    injection_matches = detect_injection(code)
    if injection_matches:
        return {
            "blocked": True,
            "block_reason": f"Prompt-injection attempt detected (matched: {injection_matches[0]!r})",
        }

    pii_matches = detect_pii(code)
    pii_findings = [
        Finding(
            severity=Severity.MEDIUM,
            description=f"Possible {m['type']} found in submitted code (value not logged)",
            line_hint=f"line {m['line']}",
        )
        for m in pii_matches
    ]
    return {"blocked": False, "pii_findings": pii_findings or None}


def route_after_guardrail(state: ReviewState) -> list[str]:
    return ["aggregate"] if state["blocked"] else ["supervisor"]


@traced("supervisor")
def supervisor_node(state: ReviewState) -> dict:
    specialist_names = ", ".join(s.name for s in SPECIALISTS)
    guidance = "\n".join(f"- {s.name}: {s.routing_guidance}" for s in SPECIALISTS)
    prompt = SUPERVISOR_PROMPT_TEMPLATE.format(
        code=state["code"],
        specialist_names=specialist_names,
        specialist_guidance=guidance,
    )
    decision = invoke_structured(structured_router, prompt)
    return {"routing_decision": decision}


def route_to_specialists(state: ReviewState) -> list[str]:
    """
    Reads the supervisor's decision and returns the list of graph node
    names to run next. Filters against the registry's actual node names
    (`if name in valid_names`) rather than trusting the LLM's output
    blindly: if it ever hallucinates a specialist name that isn't real,
    this drops it instead of crashing the graph.
    """
    decision = state["routing_decision"]
    valid_names = {s.name: s.node_name for s in SPECIALISTS}
    return [valid_names[name] for name in decision.selected_specialists if name in valid_names]


@traced("aggregate")
def aggregate_node(state: ReviewState) -> dict:
    if state["blocked"]:
        final = AggregatedReview(
            blocked=True,
            block_reason=state["block_reason"],
            overall_summary=f"Review blocked by guardrail: {state['block_reason']}",
        )
        return {"final_review": final}

    # Loops over SPECIALISTS instead of naming each one: adding a 4th
    # specialist means this function needs zero changes, as long as its
    # field exists on AggregatedReview (schemas.py).
    summary_parts = []
    findings_kwargs = {}
    for specialist in SPECIALISTS:
        result = state.get(f"{specialist.name}_result")
        findings_kwargs[f"{specialist.name}_findings"] = result.findings if result else None
        if result:
            label = specialist.name.replace("_", " ").title()
            summary_parts.append(f"{label}: {result.summary}")

    final = AggregatedReview(
        **findings_kwargs,
        pii_findings=state.get("pii_findings"),
        overall_summary=" | ".join(summary_parts) if summary_parts else "No specialists were run.",
    )
    return {"final_review": final}


graph_builder = StateGraph(ReviewState)
graph_builder.add_node("guardrail", guardrail_node)
graph_builder.add_node("supervisor", supervisor_node)
for _specialist in SPECIALISTS:
    graph_builder.add_node(_specialist.node_name, make_specialist_node(_specialist))
graph_builder.add_node("aggregate", aggregate_node)

graph_builder.add_edge(START, "guardrail")
graph_builder.add_conditional_edges("guardrail", route_after_guardrail)
graph_builder.add_conditional_edges("supervisor", route_to_specialists)
for _specialist in SPECIALISTS:
    graph_builder.add_edge(_specialist.node_name, "aggregate")
graph_builder.add_edge("aggregate", END)

graph = graph_builder.compile()


def run_review(code: str) -> AggregatedReview:
    initial_state = {
        "code": code,
        "blocked": None,
        "block_reason": None,
        "pii_findings": None,
        "routing_decision": None,
        "final_review": None,
    }
    for _specialist in SPECIALISTS:
        initial_state[f"{_specialist.name}_result"] = None

    final_state = graph.invoke(initial_state, config={"callbacks": [langfuse_handler]})
    return final_state["final_review"]
