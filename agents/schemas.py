"""
The data contract for a code review finding.

This is what we ask the LLM to fill in via structured output: LangChain's
`.with_structured_output(ReviewResult)` uses this Pydantic model to force
the model's response into this exact shape (it's built on the same
validation mechanism from 03_pydantic_basics.py, just applied to an LLM
response instead of an HTTP request body).
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Finding(BaseModel):
    severity: Severity
    description: str = Field(description="What the issue is and why it matters")
    line_hint: str = Field(description="Approximate location, a line number or a short quoted snippet")


class ReviewResult(BaseModel):
    findings: list[Finding]
    summary: str = Field(description="One-sentence overall assessment of the code")


class AggregatedReview(BaseModel):
    """
    The final combined output after whichever specialists the supervisor
    decided to run have finished. Built in Python (agents/graph.py's
    aggregate_node), not by the LLM, so no `Field(description=...)` here,
    those only matter for fields an LLM is being asked to fill in.

    Each *_findings field is Optional, not just an empty list: None means
    "the supervisor didn't run this specialist," which is meaningfully
    different from "it ran and found nothing." Collapsing that distinction
    into an empty list either way would make a skipped review look
    identical to a clean one.
    """
    security_findings: Optional[list[Finding]] = None
    test_coverage_findings: Optional[list[Finding]] = None
    style_findings: Optional[list[Finding]] = None
    pii_findings: Optional[list[Finding]] = None
    blocked: bool = False
    block_reason: Optional[str] = None
    overall_summary: str


class JudgeVerdict(BaseModel):
    """LLM-as-judge output for the eval harness (see eval/scorers.py)."""
    matches: bool = Field(description="Whether the reviewer's findings correctly identify the expected issue")
    reasoning: str = Field(description="One sentence explaining the verdict")


class RoutingDecision(BaseModel):
    """
    The supervisor's output: which specialists should actually review this
    code. A list of names (matching agents/specialists.py's SPECIALISTS
    registry), not one bool field per specialist: that's what makes
    adding a new specialist NOT require a schema change here. Conservative
    by design (see SUPERVISOR_PROMPT_TEMPLATE in agents/prompts.py).
    """
    selected_specialists: list[str] = Field(
        description="Names of the specialists that should review this code, from the available list"
    )
    reasoning: str = Field(description="Brief explanation of the routing decision")
