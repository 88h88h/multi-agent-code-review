"""
Real tools the agents can call — genuine agentic behavior, not just LLM
reasoning over pasted text.

bandit exits with a non-zero status whenever it finds issues (verified
empirically before writing this — that's normal bandit behavior, not an
error). It also logs INFO lines to stderr alongside the JSON on stdout, so
only stdout gets parsed.

bandit only parses the AST — it never executes the code being scanned, so
running it against untrusted/pasted code carries no code-execution risk.
"""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def run_bandit_scan(code: str) -> list[dict]:
    """
    Write `code` to a temp .py file, run bandit's static analysis on it,
    and return its findings as a list of dicts (empty list if clean).
    """
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(code)
        temp_path = f.name

    try:
        # sys.executable, not a bare "bandit" — the venv's Scripts folder
        # isn't necessarily on PATH for a subprocess spawned this way, but
        # invoking bandit as a module through the current interpreter always
        # resolves to the right one, venv or not.
        result = subprocess.run(
            [sys.executable, "-m", "bandit", "-f", "json", temp_path],
            capture_output=True, text=True,
        )
        # bandit exits 1 when it finds issues — that's not a real failure,
        # only treat a genuinely empty/unparseable stdout as an error.
        if not result.stdout.strip():
            return []
        report = json.loads(result.stdout)
        return report.get("results", [])
    finally:
        Path(temp_path).unlink(missing_ok=True)


def format_bandit_findings(findings: list[dict]) -> str:
    if not findings:
        return "(bandit found no issues)"
    lines = []
    for f in findings:
        lines.append(
            f"- [{f['issue_severity']}] line {f['line_number']} "
            f"({f['test_name']}): {f['issue_text']}"
        )
    return "\n".join(lines)


# path:line:col: CODE message — flake8's plain-text output. There's no
# built-in JSON formatter (verified empirically — `--format=json` just
# echoes the literal word "json", it's not a real option), so this parses
# the default text format directly. Windows paths contain a drive-letter
# colon ("C:/..."), so a naive split(":") breaks — a regex anchored on the
# LINE:COL: CODE pattern near the end of the line is more robust than
# trying to split from the front.
_FLAKE8_LINE_RE = re.compile(r":(\d+):(\d+): (\w\d+) (.+)$")


def run_flake8_scan(code: str) -> list[dict]:
    """
    Write `code` to a temp .py file, run flake8 restricted to style checks
    (E/W codes — pycodestyle) and return findings as a list of dicts.

    Deliberately excludes flake8's F-codes (pyflakes: undefined names,
    unused imports) — those fire constantly on isolated snippets that
    reference names defined elsewhere in a real codebase (verified: a
    perfectly normal snippet referencing an external `db` object triggered
    F821 "undefined name" here). That's noise for a snippet-reviewing style
    checker, not a real finding.
    """
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(code)
        temp_path = f.name

    try:
        result = subprocess.run(
            [sys.executable, "-m", "flake8", "--select=E,W", temp_path],
            capture_output=True, text=True,
        )
        findings = []
        for line in result.stdout.splitlines():
            match = _FLAKE8_LINE_RE.search(line)
            if match:
                line_num, col, code_id, message = match.groups()
                findings.append({
                    "line_number": int(line_num),
                    "code": code_id,
                    "message": message,
                })
        return findings
    finally:
        Path(temp_path).unlink(missing_ok=True)


def format_flake8_findings(findings: list[dict]) -> str:
    if not findings:
        return "(flake8 found no style issues)"
    return "\n".join(
        f"- line {f['line_number']} ({f['code']}): {f['message']}"
        for f in findings
    )


# Name                 Stmts   Miss  Cover   Missing
# demo\calculator.py       6      1    83%   12
# pytest-cov's term-missing table row for one file. Anchored on a ".py"
# suffix so the TOTAL row (no extension) never matches -- no separate
# exclusion check needed.
_COVERAGE_LINE_RE = re.compile(r"^(\S+\.py)\s+(\d+)\s+(\d+)\s+(\d+)%\s*(.*)$")


def run_pytest_coverage(cov_target: str, test_path: str, cwd: str) -> dict | None:
    """
    Unlike bandit/flake8 above, this can't run on a pasted snippet in a
    temp file -- coverage needs the real module and its real test file
    living side by side in an actual repo, so it takes a working directory
    instead. `cov_target` is a dotted module path (e.g. "demo.calculator"),
    `test_path` the test file to run, both relative to `cwd`.
    """
    result = subprocess.run(
        [sys.executable, "-m", "pytest", f"--cov={cov_target}", "--cov-report=term-missing", test_path],
        capture_output=True, text=True, cwd=cwd,
    )
    for line in result.stdout.splitlines():
        match = _COVERAGE_LINE_RE.match(line.strip())
        if match:
            _, stmts, missed, covered_pct, missing_lines = match.groups()
            return {
                "stmts": int(stmts),
                "missed": int(missed),
                "covered_pct": int(covered_pct),
                "missing_lines": missing_lines.strip(),
            }
    return None


def format_coverage_findings(coverage: dict | None) -> str:
    if coverage is None:
        return "(no coverage data available for this file)"
    if coverage["missed"] == 0:
        return f"100% line coverage ({coverage['stmts']} statements, all covered)."
    return (
        f"{coverage['covered_pct']}% line coverage ({coverage['missed']} of "
        f"{coverage['stmts']} statements uncovered). Uncovered line(s): "
        f"{coverage['missing_lines']}"
    )
