"""
The data contract for a code review finding.

This is what we ask the LLM to fill in via structured output — LangChain's
`.with_structured_output(ReviewResult)` uses this Pydantic model to force
the model's response into this exact shape (it's built on the same
validation mechanism from 03_pydantic_basics.py, just applied to an LLM
response instead of an HTTP request body).
"""

from enum import Enum

from pydantic import BaseModel, Field


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Finding(BaseModel):
    severity: Severity
    description: str = Field(description="What the issue is and why it matters")
    line_hint: str = Field(description="Approximate location — a line number or a short quoted snippet")


class ReviewResult(BaseModel):
    findings: list[Finding]
    summary: str = Field(description="One-sentence overall assessment of the code")


class AggregatedReview(BaseModel):
    """
    The final combined output after the security and test-coverage
    specialists both finish. Built in Python (agents/reviewer.py's
    aggregate_node), not by the LLM — so no `Field(description=...)` here,
    those only matter for fields an LLM is being asked to fill in.
    """
    security_findings: list[Finding]
    test_coverage_findings: list[Finding]
    overall_summary: str


class JudgeVerdict(BaseModel):
    """LLM-as-judge output for the eval harness — see eval/scorers.py."""
    matches: bool = Field(description="Whether the reviewer's findings correctly identify the expected issue")
    reasoning: str = Field(description="One sentence explaining the verdict")
