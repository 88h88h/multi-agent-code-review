"""
The eval harness: runs the multi-agent system against the labeled dataset,
scores each example with two independent methods, and escalates to a human
when they disagree instead of silently trusting either one.

Results are persisted to `eval_runs` in the same Postgres — that history is
what the eval-gated deploy mechanism (next up) will compare against.
"""

import sys
from datetime import datetime, timezone

from agents.graph import run_review
from agents.tracing import get_connection
from eval.dataset import EVAL_EXAMPLES
from eval.scorers import keyword_match, llm_judge_match


def init_eval_schema() -> None:
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS eval_runs (
                id SERIAL PRIMARY KEY,
                version_label TEXT NOT NULL,
                run_at TIMESTAMPTZ NOT NULL,
                score REAL NOT NULL,
                total_examples INTEGER NOT NULL,
                passed_examples INTEGER NOT NULL
            )
        """)


def resolve_verdict(example_name: str, keyword_verdict: bool, judge_verdict: bool) -> bool:
    if keyword_verdict == judge_verdict:
        return keyword_verdict

    print(f"\n[!] Scorers disagree on '{example_name}': keyword={keyword_verdict}, llm_judge={judge_verdict}")
    if sys.stdin.isatty():
        try:
            answer = input("Human review needed — does this example pass? (y/n): ").strip().lower()
            return answer == "y"
        except EOFError:
            # isatty() can report True even when no line is actually
            # readable — same conservative fallback as the non-interactive
            # branch below, not a crash (hit for real in review_pr.py).
            print("\nNo input available despite an apparent tty — defaulting to FAIL (conservative).")
            return False
    print("No interactive terminal available — defaulting to FAIL (conservative).")
    return False


def run_eval(version_label: str = "dev") -> float:
    init_eval_schema()
    results = []

    for example in EVAL_EXAMPLES:
        review = run_review(example["code"])
        # `or []`: security_findings is None if the supervisor decided to
        # skip the Security Reviewer entirely. Treating that as "no
        # findings" rather than crashing is also the semantically correct
        # outcome for scoring — if an eval example expects a security issue
        # to be caught and the supervisor wrongly skipped Security, that
        # SHOULD score as a miss, which "no findings" naturally produces.
        security_findings = review.security_findings or []
        kw_verdict = keyword_match(example["expected_keywords"], security_findings)
        judge_verdict = llm_judge_match(example["expected_issue"], security_findings)
        final_verdict = resolve_verdict(example["name"], kw_verdict, judge_verdict)
        results.append(final_verdict)

        status = "PASS" if final_verdict else "FAIL"
        print(f"[{status}] {example['name']}  (keyword={kw_verdict}, judge={judge_verdict})")

    passed = sum(results)
    total = len(results)
    score = passed / total

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO eval_runs (version_label, run_at, score, total_examples, passed_examples)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (version_label, datetime.now(timezone.utc), score, total, passed),
        )

    print(f"\nScore: {passed}/{total} ({score:.0%})")
    return score


if __name__ == "__main__":
    run_eval()
