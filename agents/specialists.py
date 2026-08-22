"""
The specialist registry: the Open/Closed fix.

Before this, adding a specialist meant editing three existing places:
RoutingDecision (new bool field), route_to_specialists (new conditional),
aggregate_node (new field access). Now it means adding ONE entry to
SPECIALISTS below, plus one field on AggregatedReview (schemas.py) since
Pydantic needs explicit fields for type safety: that second edit is a
deliberate, honest boundary, not something this refactor tries to erase.
Everything else (the supervisor's prompt, the router, the generic node
builder) picks up a new specialist automatically.

Graceful degradation lives here too, not as a separate mechanism: each
specialist's execution is wrapped in try/except inside the generic node
builder, so one specialist's LLM call failing doesn't crash the whole
review: it returns None for that specialist instead, and whatever
specialists DID succeed still make it to the aggregator.

Known, accepted tradeoff: catching the exception INSIDE the node body
means @traced (which wraps the node from outside) sees a normal return,
not a failure, so a gracefully-degraded specialist currently logs as
success=True with a None result, not success=False. The failure is still
visible (printed, and the None result itself is a signal), just not
reflected in the trace's success flag. Noted as a known simplification,
not silently swept under.
"""

from dataclasses import dataclass, field
from typing import Callable

from agents.knowledge_base import retrieve_similar_patterns
from agents.llm import llm
from agents.prompts import SECURITY_PROMPT, STYLE_PROMPT, TEST_COVERAGE_PROMPT
from agents.resilience import invoke_structured
from agents.schemas import ReviewResult
from agents.tools import (
    format_bandit_findings,
    format_flake8_findings,
    run_bandit_scan,
    run_flake8_scan,
)
from agents.tracing import traced

structured_llm = llm.with_structured_output(ReviewResult, include_raw=True)  # include_raw: exposes real token usage for tracing, see agents/resilience.py


def rag_context_provider(code: str) -> tuple[str, str]:
    patterns = retrieve_similar_patterns(code)
    text = "\n".join(f"- {p['title']}: {p['description']}" for p in patterns)
    return ("retrieved_context", text)


def bandit_context_provider(code: str) -> tuple[str, str]:
    return ("bandit_findings", format_bandit_findings(run_bandit_scan(code)))


def flake8_context_provider(code: str) -> tuple[str, str]:
    return ("flake8_findings", format_flake8_findings(run_flake8_scan(code)))


@dataclass
class Specialist:
    name: str                              # "security", used for state/schema field names
    node_name: str                         # "security_review", the graph node's registered name
    prompt_template: str
    routing_guidance: str                  # injected into the supervisor's prompt
    context_providers: list[Callable[[str], tuple[str, str]]] = field(default_factory=list)


SPECIALISTS = [
    Specialist(
        name="security",
        node_name="security_review",
        prompt_template=SECURITY_PROMPT,
        routing_guidance="Skip only if the code has clearly no user input, I/O, external data, or credentials involved.",
        context_providers=[rag_context_provider, bandit_context_provider],
    ),
    Specialist(
        name="test_coverage",
        node_name="test_coverage_review",
        prompt_template=TEST_COVERAGE_PROMPT,
        routing_guidance="Skip only for trivial code with no meaningful testable logic.",
        context_providers=[],
    ),
    Specialist(
        name="style",
        node_name="style_review",
        prompt_template=STYLE_PROMPT,
        routing_guidance="Applies to virtually all code; skip only if there is no code at all to review.",
        context_providers=[flake8_context_provider],
    ),
]


def make_specialist_node(specialist: Specialist) -> Callable[[dict], dict]:
    """
    Builds a node function for one specialist. Every specialist's node does
    the same shape of work (gather context, format a prompt, invoke the
    LLM, return a partial state update): this is what makes a single
    generic builder possible instead of three near-identical functions.
    """
    result_key = f"{specialist.name}_result"

    @traced(specialist.node_name)
    def node(state: dict) -> dict:
        try:
            format_kwargs = {"code": state["code"]}
            for provider in specialist.context_providers:
                key, text = provider(state["code"])
                format_kwargs[key] = text

            prompt = specialist.prompt_template.format(**format_kwargs)
            result = invoke_structured(structured_llm, prompt)
            return {result_key: result}
        except Exception as e:
            print(f"[!] {specialist.node_name} failed, degrading gracefully: {e}")
            return {result_key: None}

    return node
