"""
Entry point for debugging the multi-agent review graph.

Set a breakpoint inside security_review_node() AND test_coverage_node() in
agents/reviewer.py (click left of the line number for each), then run this
file with the debugger (F5, "Debug: Reviewer Agent" config). Notice which
breakpoint gets hit first — it's not deterministic which specialist "wins
the race" to run first, because they're genuinely running independently.
Then step through aggregate_node() and watch `state` already contain BOTH
specialist results before that node's code even runs.
"""

from agents.reviewer import run_review

BUGGY_CODE = """
def get_user(user_id):
    query = "SELECT * FROM users WHERE id = " + user_id
    return db.execute(query)
"""

if __name__ == "__main__":
    review = run_review(BUGGY_CODE)

    print("Overall:", review.overall_summary)

    print("\n--- Security findings ---")
    for finding in review.security_findings:
        print(f"[{finding.severity.value}] {finding.line_hint}: {finding.description}")

    print("\n--- Test coverage findings ---")
    for finding in review.test_coverage_findings:
        print(f"[{finding.severity.value}] {finding.line_hint}: {finding.description}")
