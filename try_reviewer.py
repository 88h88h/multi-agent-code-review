"""
Entry point for debugging the multi-agent review graph.

Set a breakpoint inside supervisor_node() to see the routing decision get
made first, then in any of security_review_node() / test_coverage_node() /
style_review_node() to watch only the SCHEDULED ones actually execute —
whichever the supervisor didn't select for this code never runs at all.
Then step through aggregate_node() and watch it handle a None result for
any specialist that got skipped.
"""

from agents.reviewer import run_review


def print_findings(label: str, findings) -> None:
    print(f"\n--- {label} ---")
    if findings is None:
        print("(supervisor did not run this specialist)")
        return
    if not findings:
        print("(ran, found nothing)")
        return
    for finding in findings:
        print(f"[{finding.severity.value}] {finding.line_hint}: {finding.description}")


BUGGY_CODE = """
def get_user(user_id):
    query = "SELECT * FROM users WHERE id = " + user_id
    return db.execute(query)
"""

if __name__ == "__main__":
    review = run_review(BUGGY_CODE)

    print("Overall:", review.overall_summary)
    print_findings("Security findings", review.security_findings)
    print_findings("Test coverage findings", review.test_coverage_findings)
    print_findings("Style findings", review.style_findings)
