"""
Two independent scorers for the eval harness.

keyword_match(): cheap, deterministic, free (no API call). Brittle —
depends on the reviewer happening to use similar words to the label.

llm_judge_match(): a second LLM call judging semantic equivalence. More
robust to phrasing, but it's a new moving part with its own failure mode
(the judge itself can be wrong).

Running BOTH and only trusting automatic agreement is the point — see
eval/harness.py for what happens when they disagree.
"""

from typing import Optional

from langchain_google_genai import ChatGoogleGenerativeAI

from agents.resilience import invoke_structured
from agents.schemas import Finding, JudgeVerdict

_judge_llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite")  # see agents/reviewer.py for why -lite
_structured_judge = _judge_llm.with_structured_output(JudgeVerdict)

JUDGE_PROMPT = """You are evaluating whether a code reviewer correctly identified a known issue.

Expected issue: {expected_issue}

The reviewer's actual findings:
{actual_findings}

Does the reviewer's output correctly identify the expected issue, even if worded \
differently? If no issue was expected and the reviewer correctly found none (or only \
low-severity, unrelated notes), that also counts as a match.
"""


def keyword_match(expected_keywords: list[str], findings: list[Finding]) -> bool:
    """
    True if ANY expected keyword appears in ANY finding's description
    (case-insensitive). If no keywords are expected (the clean-code case),
    True only if there are no HIGH severity findings — i.e. no false alarm.
    """
    if not expected_keywords:
        return not any(f.severity.value == "high" for f in findings)

    combined_text = " ".join(f.description.lower() for f in findings)
    return any(keyword.lower() in combined_text for keyword in expected_keywords)


def llm_judge_match(expected_issue: Optional[str], findings: list[Finding]) -> bool:
    findings_text = "\n".join(f"- [{f.severity.value}] {f.description}" for f in findings) or "(no findings)"
    expected_text = expected_issue or "No issue expected — this code is clean."
    prompt = JUDGE_PROMPT.format(expected_issue=expected_text, actual_findings=findings_text)
    verdict = invoke_structured(_structured_judge, prompt)
    return verdict.matches
