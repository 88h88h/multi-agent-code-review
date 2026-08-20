"""
Entry point for reviewing a real GitHub PR and posting findings as a
comment, gated behind human approval -- nothing gets posted without an
explicit y/n confirmation first (same "default to the safe outcome when
non-interactive" pattern as eval/harness.py's resolve_verdict()).

Two known v1 simplifications, stated plainly rather than hidden:
- Reviews each changed file's ADDED lines in isolation, not the full file
  with surrounding context (agents/github_tools.py's extract_added_lines).
- Assumes the PR's branch is already checked out locally, since real
  coverage data needs the actual module + test file on disk side by side
  (agents/tools.py's run_pytest_coverage) -- it doesn't fetch/checkout the
  branch itself. Fine for this project's own PRs; a general-purpose
  reviewer of arbitrary external PRs would need that step added.

Test-file pairing is a simple naming heuristic (same directory,
"test_<basename>.py"), not a general test-discovery system -- documented
limitation, not an oversight.
"""

import re
import subprocess
import sys

from agents.github_tools import extract_added_lines, fetch_pr_files, post_pr_comment
from agents.graph import run_review
from agents.tools import format_coverage_findings, run_pytest_coverage

_TEST_FILE_RE = re.compile(r"(^|/)test_[^/]+\.py$")


def _infer_owner_repo() -> tuple[str, str]:
    url = subprocess.run(
        ["git", "remote", "get-url", "origin"], capture_output=True, text=True, check=True
    ).stdout.strip()
    match = re.search(r"[:/]([^/:]+)/([^/]+?)(\.git)?$", url)
    return match.group(1), match.group(2)


def _find_matching_test(filename: str, all_filenames: list[str]) -> str | None:
    directory = filename.rsplit("/", 1)[0] if "/" in filename else ""
    basename = filename.rsplit("/", 1)[-1]
    candidate = f"{directory}/test_{basename}" if directory else f"test_{basename}"
    return candidate if candidate in all_filenames else None


def _module_path(filename: str) -> str:
    return filename[:-3].replace("/", ".")  # "demo/calculator.py" -> "demo.calculator"


def review_pr(owner: str, repo: str, pr_number: int) -> str:
    files = fetch_pr_files(owner, repo, pr_number)
    all_filenames = [f["filename"] for f in files]

    sections = []
    for f in files:
        filename = f["filename"]
        if not filename.endswith(".py") or _TEST_FILE_RE.search(filename):
            continue  # test files and non-Python files aren't reviewed directly

        added_code = extract_added_lines(f.get("patch", ""))
        if not added_code.strip():
            continue

        code_to_review = added_code
        test_file = _find_matching_test(filename, all_filenames)
        if test_file:
            coverage = run_pytest_coverage(_module_path(filename), test_file, cwd=".")
            coverage_text = format_coverage_findings(coverage)
            code_to_review += f"\n\n# --- pytest coverage report for this file ---\n# {coverage_text}"

        review = run_review(code_to_review)

        section = [f"### `{filename}`", "", review.overall_summary, ""]
        for label, findings in [
            ("Security", review.security_findings),
            ("Test Coverage", review.test_coverage_findings),
            ("Style", review.style_findings),
        ]:
            if findings is None:
                continue
            if not findings:
                section.append(f"**{label}:** no issues found.")
                continue
            section.append(f"**{label}:**")
            for finding in findings:
                section.append(f"- [{finding.severity.value}] {finding.line_hint}: {finding.description}")
        sections.append("\n".join(section))

    body = "## Automated multi-agent review\n\n" + "\n\n---\n\n".join(sections)
    return body


if __name__ == "__main__":
    OWNER, REPO = _infer_owner_repo()
    PR_NUMBER = int(sys.argv[1]) if len(sys.argv) > 1 else 1

    print(f"Reviewing {OWNER}/{REPO}#{PR_NUMBER} ...\n")
    comment_body = review_pr(OWNER, REPO, PR_NUMBER)
    print(comment_body)

    print("\n" + "=" * 60)
    answer = "n"
    if sys.stdin.isatty():
        try:
            answer = input("Post this as a PR comment? (y/n): ").strip().lower()
        except EOFError:
            # isatty() can report True even when no line is actually
            # readable (observed here) -- same conservative fallback as
            # the non-interactive branch below, not a crash.
            print("\nNo input available despite an apparent tty -- defaulting to NOT posting.")
    else:
        print("No interactive terminal available -- defaulting to NOT posting (conservative).")

    if answer == "y":
        result = post_pr_comment(OWNER, REPO, PR_NUMBER, comment_body)
        print(f"Posted: {result['html_url']}")
    else:
        print("Not posted.")
