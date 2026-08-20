"""
DSPy prompt optimization for the Security Reviewer's core instruction.

Scoped deliberately: DSPy optimizes only the LLM's own reasoning (code ->
findings text), not the full production prompt. The real SECURITY_PROMPT
(agents/prompts.py) also injects RAG-retrieved context and bandit's tool
output (agents/specialists.py) -- those are runtime data, not wording, so
DSPy has no business rewriting them. This script produces a candidate
instruction; splicing it into the real template and proving it through the
deploy gate is a separate, later step.

Run directly: python -m eval.dspy_optimize
"""

from dotenv import load_dotenv

load_dotenv()  # OUTPUT: True -- loads GOOGLE_API_KEY etc. from .env into os.environ

import dspy

from eval.dataset import EVAL_EXAMPLES
from dspy.teleprompt import MIPROv2

lm = dspy.LM("gemini/gemini-3.5-flash-lite")  # OUTPUT: an LM object wrapping the LiteLLM connection string; no network call yet
dspy.configure(lm=lm)  # OUTPUT: None -- sets this LM as the default for every dspy.Predict call below


class SecurityReview(dspy.Signature):
    """Review code for security vulnerabilities: injection attacks, unsafe
    deserialization, hardcoded secrets, missing input validation, auth/authz
    issues."""
    # OUTPUT: this docstring becomes the literal "objective" text DSPy puts
    # in the system message -- confirmed verbatim in the real run below.

    code: str = dspy.InputField()  # OUTPUT: registers "code" as an input field, no value yet
    findings: str = dspy.OutputField(
        desc="Security issues found, one per line. Write 'No issues found.' if the code is clean."
    )  # OUTPUT: registers "findings" as the output field; `desc` shows up in the system message as "1. `findings` (str): <desc>"


def security_metric(example, prediction, trace=None) -> bool:
    """
    Adapted from eval/scorers.py's keyword_match. That version checks a
    `severity` field on parsed Finding objects for the clean-code case --
    this Signature is deliberately plain text (see module docstring), so
    there's no severity to check. Heuristic instead: pass the clean case
    only if the output explicitly claims no issues were found.
    """
    text = prediction.findings.lower()
    if not example.expected_keywords:
        no_issue_phrases = ["no issue", "no vulnerabilit", "no security", "clean", "none found"]
        return any(phrase in text for phrase in no_issue_phrases)
    return any(keyword.lower() in text for keyword in example.expected_keywords)


trainset = [
    dspy.Example(code=ex["code"], expected_keywords=ex["expected_keywords"]).with_inputs("code")
    for ex in EVAL_EXAMPLES
]
# OUTPUT: a list of 6 dspy.Example objects now (sql_injection_basic,
# hardcoded_secret, missing_input_validation, clean_parameterized_query,
# ssrf_unvalidated_url, path_traversal_unsanitized_filename) -- the last
# two are new, chosen specifically because SecurityReview's instruction
# text doesn't name SSRF or path traversal, so the baseline has a real
# chance to miss them.

security_predictor = dspy.Predict(SecurityReview)  # OUTPUT: an unoptimized, callable module -- no few-shot demos attached yet

print("=== BASELINE (before optimization) ===")
for ex in trainset:
    pred = security_predictor(code=ex.code)
    passed = security_metric(ex, pred)
    print(f"{'PASS' if passed else 'FAIL'} :: {pred.findings[:90]!r}")
# ACTUAL OUTPUT: filled in after this run -- see below.

optimizer = MIPROv2(metric=security_metric, auto="light")
# OUTPUT: an optimizer instance, nothing executed yet. auto="light" caps
# the trial budget -- we have 6 examples and a free-tier quota, no need
# for a heavy search.

optimized_predictor = optimizer.compile(
    security_predictor,
    trainset=trainset,
    valset=trainset,          # dataset too small to split meaningfully; score against all 6
    minibatch=False,          # minibatch_size defaults to 35, larger than our whole dataset
    requires_permission_to_run=False,  # this session is non-interactive; don't block on a y/n prompt
)
# ACTUAL OUTPUT: filled in after this run.

print("\n=== OPTIMIZED ===")
for ex in trainset:
    pred = optimized_predictor(code=ex.code)
    passed = security_metric(ex, pred)
    print(f"{'PASS' if passed else 'FAIL'} :: {pred.findings[:90]!r}")
# ACTUAL OUTPUT: filled in after this run.

print("\n=== Actual prompt DSPy sends at inference time, post-optimization ===")
optimized_predictor(code=trainset[0].code)
dspy.inspect_history(n=1)
# ACTUAL OUTPUT: filled in after this run -- this is where we find out
# whether MIPROv2 actually rewrote the instruction text, unlike
# BootstrapFewShot which we already proved leaves it untouched.
