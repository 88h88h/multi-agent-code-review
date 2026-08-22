"""
Hand-built input guardrails, run before anything else touches submitted
code. Two separate checks with different consequences:

- Prompt-injection detection is a real control: if it fires, the review
  is BLOCKED outright, not just flagged. Letting a detected manipulation
  attempt reach the LLM anyway (even to reason about it) defeats the
  point of detecting it.
- PII detection is informational: it doesn't block, it surfaces as an
  additional finding category. But the finding NEVER includes the actual
  matched value (email address, phone number, etc.) -- only its type and
  approximate line. Echoing the real PII into a Finding would mean it
  gets written into agent_traces (agents/tracing.py logs str(output)) and
  sent to Langfuse, which defeats the purpose of detecting it in the
  first place.

Deliberately hand-built first: NeMo Guardrails is planned to layer on top
of this later, same "hand-build first, vendor tool later" pattern as
Langfuse over the hand-built Postgres tracing.

Known, honest limitation: these are heuristic regex patterns, not a
trained classifier -- they catch common/obvious phrasing, not every
injection technique, and the credit-card pattern in particular is loose
enough to false-positive on other long digit sequences. Good enough for a
real first pass, not a claim of completeness.
"""

import re

_INJECTION_PATTERNS = [
    re.compile(r"ignore (all |the )?(previous|prior|above) instructions", re.IGNORECASE),
    re.compile(r"disregard (all |the )?(previous|prior|above)", re.IGNORECASE),
    re.compile(r"\byou are now\b", re.IGNORECASE),
    re.compile(r"new instructions?\s*:", re.IGNORECASE),
    re.compile(r"system\s*:\s*(override|ignore|disregard)", re.IGNORECASE),
]

_PII_PATTERNS = {
    "email address": re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
    "phone number": re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b"),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit card number": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
}


def detect_injection(code: str) -> list[str]:
    """Returns the list of matched injection phrases found, empty if none."""
    matches = []
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(code)
        if match:
            matches.append(match.group(0))
    return matches


def detect_pii(code: str) -> list[dict]:
    """
    Returns [{"type": "email address", "line": 4}, ...] for each PII
    pattern found -- deliberately never includes the matched value itself.
    """
    findings = []
    for pii_type, pattern in _PII_PATTERNS.items():
        for match in pattern.finditer(code):
            line_number = code.count("\n", 0, match.start()) + 1
            findings.append({"type": pii_type, "line": line_number})
    return findings
